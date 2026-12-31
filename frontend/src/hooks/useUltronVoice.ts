"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { requestSttTranscript, requestTtsAudio } from "@/lib/api";
import {
  OwnerVoiceProfile,
  SpeechLanguageMode,
  VoiceEngine,
  VoiceSensitivity,
} from "@/lib/storage";
import {
  VoiceAnalysisPipeline,
  createVoiceAnalysisPipeline,
  evaluateOwnerVoiceMatch,
  getFilteredMicStream,
} from "@/lib/voiceFilter";

interface SpeechRecognitionResultItem {
  transcript: string;
  confidence: number;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionResultItem;
}

interface SpeechRecognitionResultListLike {
  length: number;
  [index: number]: SpeechRecognitionResultLike;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: SpeechRecognitionResultListLike;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface BrowserSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionConstructor = new () => BrowserSpeechRecognition;

function isTauriDesktopRuntime(): boolean {
  if (typeof window === "undefined") return false;
  const win = window as unknown as { __TAURI_INTERNALS__?: unknown };
  return (
    Boolean(win.__TAURI_INTERNALS__) ||
    window.location.protocol === "tauri:" ||
    window.location.hostname === "tauri.localhost"
  );
}

function getSpeechRecognitionCtor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  if (isTauriDesktopRuntime()) {
    return null;
  }
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };
  return win.SpeechRecognition || win.webkitSpeechRecognition || null;
}

function hasMediaRecorderSupport(): boolean {
  if (typeof window === "undefined" || typeof navigator === "undefined") return false;
  return (
    typeof navigator.mediaDevices?.getUserMedia === "function" &&
    typeof MediaRecorder !== "undefined"
  );
}

function playActivationChime(): void {
  if (typeof window === "undefined") return;
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(520, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(840, ctx.currentTime + 0.09);
    gain.gain.setValueAtTime(0.06, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.14);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.15);
    osc.onended = () => {
      ctx.close().catch(() => {});
    };
  } catch {
    // Ignore autoplay restriction errors
  }
}

function pickRecorderMime(): string {
  if (MediaRecorder.isTypeSupported("audio/webm;codecs=opus")) {
    return "audio/webm;codecs=opus";
  }
  if (MediaRecorder.isTypeSupported("audio/webm")) {
    return "audio/webm";
  }
  return "";
}

const WAKE_REGEX = /\b(?:hey|hi|ok|okay)?\s*ultron\b[\s,.!?-]*(.*)/i;

function detectReplySpeechLang(
  text: string,
  preferred: SpeechLanguageMode
): "en-IN" | "hi-IN" | "mr-IN" {
  const isMarathi =
    /(?:आहे|नाही|माझं|माझा|तुम्ही|तुमचं|उघडा|कसं|आहेस|करा|काय|बघ|उद्या|होय|\baahe\b|\btumhi\b|\bmajha\b|\bkasa\b|\bahes\b|\budya\b)/i.test(
      text
    );
  if (isMarathi) return "mr-IN";

  const hasDevanagari = /[\u0900-\u097F]/.test(text);
  const isHindiRoman =
    /\b(?:hain|hai|kaise|karo|banao|chahiye|nahi|kya|subah|aap|theek|shukriya|dhanyawad)\b/i.test(
      text
    );
  if (hasDevanagari || isHindiRoman) return "hi-IN";

  if (preferred !== "auto") return preferred;
  return "en-IN";
}

interface UseUltronVoiceOptions {
  wakeWordEnabled: boolean;
  voiceReplyEnabled: boolean;
  voiceEngine?: VoiceEngine;
  speechLang?: SpeechLanguageMode;
  autoSendVoice: boolean;
  ownerVoiceOnly?: boolean;
  voiceSensitivity?: VoiceSensitivity;
  ownerVoiceProfile?: OwnerVoiceProfile | null;
  isBusy: boolean;
  onFinalTranscript: (text: string, shouldAutoSend: boolean) => void;
}

const noopSubscribe = () => () => {};
const getVoiceSupportedSnapshot = () =>
  Boolean(getSpeechRecognitionCtor()) || hasMediaRecorderSupport();
const getWakeWordSupportedSnapshot = () =>
  Boolean(getSpeechRecognitionCtor()) || hasMediaRecorderSupport();
const getServerSnapshot = () => false;

export function useUltronVoice({
  wakeWordEnabled,
  voiceReplyEnabled,
  voiceEngine = "system",
  speechLang = "auto",
  autoSendVoice,
  ownerVoiceOnly = false,
  voiceSensitivity = "normal",
  ownerVoiceProfile = null,
  isBusy,
  onFinalTranscript,
}: UseUltronVoiceOptions) {
  const speechSupported = useSyncExternalStore(
    noopSubscribe,
    getVoiceSupportedSnapshot,
    getServerSnapshot
  );
  const wakeSupported = useSyncExternalStore(
    noopSubscribe,
    getWakeWordSupportedSnapshot,
    getServerSnapshot
  );

  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [interimTranscript, setInterimTranscript] = useState("");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [ttsMode, setTtsMode] = useState<"idle" | "elevenlabs" | "browser">("idle");

  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const startRecognitionRef = useRef<((isWakeMode: boolean) => void) | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const pipelineRef = useRef<VoiceAnalysisPipeline | null>(null);
  const silenceTimerRef = useRef<number | null>(null);
  const recordStopTimerRef = useRef<number | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const desktopWakeCleanupRef = useRef<(() => void) | null>(null);
  const browserWakeMonitorRef = useRef<VoiceAnalysisPipeline | null>(null);

  const manualActiveRef = useRef(false);
  const wakeActiveRef = useRef(false);
  const speakingRef = useRef(false);
  const ttsCooldownUntilRef = useRef(0);

  const onFinalRef = useRef(onFinalTranscript);
  const autoSendRef = useRef(autoSendVoice);
  const wakeEnabledRef = useRef(wakeWordEnabled);
  const ownerOnlyRef = useRef(ownerVoiceOnly);
  const sensitivityRef = useRef(voiceSensitivity);
  const profileRef = useRef(ownerVoiceProfile);
  const speechLangRef = useRef(speechLang);
  const busyRef = useRef(isBusy);

  useEffect(() => {
    onFinalRef.current = onFinalTranscript;
  }, [onFinalTranscript]);

  useEffect(() => {
    autoSendRef.current = autoSendVoice;
  }, [autoSendVoice]);

  useEffect(() => {
    wakeEnabledRef.current = wakeWordEnabled;
  }, [wakeWordEnabled]);

  useEffect(() => {
    ownerOnlyRef.current = ownerVoiceOnly;
  }, [ownerVoiceOnly]);

  useEffect(() => {
    sensitivityRef.current = voiceSensitivity;
  }, [voiceSensitivity]);

  useEffect(() => {
    profileRef.current = ownerVoiceProfile;
  }, [ownerVoiceProfile]);

  useEffect(() => {
    speechLangRef.current = speechLang;
  }, [speechLang]);

  useEffect(() => {
    busyRef.current = isBusy;
  }, [isBusy]);

  const stopSpeaking = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.src = "";
      audioRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    speakingRef.current = false;
    ttsCooldownUntilRef.current = performance.now() + 400;
    setIsSpeaking(false);
    setTtsMode("idle");
  }, []);

  const stopMediaRecorder = useCallback(() => {
    if (recordStopTimerRef.current !== null) {
      window.clearTimeout(recordStopTimerRef.current);
      recordStopTimerRef.current = null;
    }
    if (silenceTimerRef.current !== null) {
      window.clearInterval(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
    const mr = mediaRecorderRef.current;
    if (mr && mr.state !== "inactive") {
      try {
        mr.stop();
      } catch {
        // Ignore stop errors
      }
    }
  }, []);

  const startMediaRecording = useCallback(async () => {
    if (!hasMediaRecorderSupport()) {
      setVoiceError("Microphone recording is not supported in this environment.");
      return;
    }
    setVoiceError(null);
    try {
      const rawStream = await getFilteredMicStream();
      const pipeline = createVoiceAnalysisPipeline(rawStream, sensitivityRef.current);
      pipelineRef.current = pipeline;

      const mime = pickRecorderMime();
      const recorder = mime
        ? new MediaRecorder(pipeline.filteredStream, { mimeType: mime })
        : new MediaRecorder(pipeline.filteredStream);

      audioChunksRef.current = [];
      recorder.ondataavailable = (ev: BlobEvent) => {
        if (ev.data && ev.data.size > 0) {
          audioChunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = () => {
        const chunks = audioChunksRef.current;
        const summary = pipeline.getSummary();
        audioChunksRef.current = [];
        mediaRecorderRef.current = null;
        pipeline.cleanup();
        if (pipelineRef.current === pipeline) {
          pipelineRef.current = null;
        }
        setIsListening(false);
        manualActiveRef.current = false;

        if (!chunks.length) {
          setInterimTranscript("");
          return;
        }
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        if (blob.size < 400) {
          setInterimTranscript("");
          return;
        }

        const verdict = evaluateOwnerVoiceMatch(
          summary,
          profileRef.current,
          ownerOnlyRef.current,
          sensitivityRef.current
        );
        if (!verdict.accepted) {
          setInterimTranscript("");
          setVoiceError(verdict.reason || "Background audio ignored.");
          return;
        }

        setInterimTranscript("Transcribing speech...");
        void requestSttTranscript(blob)
          .then((transcript) => {
            setInterimTranscript("");
            if (transcript) {
              onFinalRef.current(transcript, autoSendRef.current);
            } else {
              setVoiceError("Background noise ignored or no clear speech detected.");
            }
          })
          .catch((err: unknown) => {
            setInterimTranscript("");
            const msg = err instanceof Error ? err.message : "Voice transcription failed.";
            setVoiceError(msg);
          });
      };

      mediaRecorderRef.current = recorder;
      manualActiveRef.current = true;
      setIsListening(true);
      setInterimTranscript("Listening... speak now");
      playActivationChime();
      recorder.start(250);

      // Auto-stop shortly after user finishes speaking (only after foreground voice began)
      silenceTimerRef.current = window.setInterval(() => {
        if (pipeline.hasSpoken() && pipeline.isSilentFor(1350)) {
          stopMediaRecorder();
        }
      }, 220);

      recordStopTimerRef.current = window.setTimeout(() => {
        stopMediaRecorder();
      }, 15000);
    } catch {
      manualActiveRef.current = false;
      setIsListening(false);
      setInterimTranscript("");
      setVoiceError("Microphone access denied or unavailable.");
    }
  }, [stopMediaRecorder]);

  const speak = useCallback(
    async (text: string) => {
      if (!voiceReplyEnabled || !text.trim()) return;
      stopSpeaking();

      const cleaned = text.replace(/```[\s\S]*?```/g, "code block").replace(/[*_`#]+/g, "").trim();
      if (!cleaned) return;

      if (voiceEngine === "elevenlabs") {
        const blob = await requestTtsAudio(cleaned);
        if (blob) {
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audioRef.current = audio;
          speakingRef.current = true;
          setIsSpeaking(true);
          setTtsMode("elevenlabs");
          const finish = () => {
            URL.revokeObjectURL(url);
            if (audioRef.current === audio) {
              audioRef.current = null;
            }
            speakingRef.current = false;
            ttsCooldownUntilRef.current = performance.now() + 450;
            setIsSpeaking(false);
          };
          audio.onended = finish;
          audio.onerror = finish;
          try {
            await audio.play();
            return;
          } catch {
            finish();
          }
        }
      }

      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        const targetLang = detectReplySpeechLang(cleaned, speechLangRef.current);
        const utterance = new SpeechSynthesisUtterance(cleaned.slice(0, 600));
        utterance.lang = targetLang;
        utterance.volume = 1.0;

        const voices = window.speechSynthesis.getVoices();
        let preferred: SpeechSynthesisVoice | undefined;
        if (targetLang === "mr-IN") {
          preferred =
            voices.find((v) => /marathi|mr[-_]in|aarohi|manohar/i.test(`${v.name} ${v.lang}`)) ||
            voices.find((v) => /hindi|hi[-_]in|hemant|kalpana|swara|madhur/i.test(`${v.name} ${v.lang}`)) ||
            voices.find((v) => /en[-_]in|ravi|heera|neerja|prabhat|india/i.test(`${v.name} ${v.lang}`));
          utterance.rate = 0.98;
          utterance.pitch = 0.96;
        } else if (targetLang === "hi-IN") {
          preferred =
            voices.find((v) => /hindi|hi[-_]in|hemant|kalpana|swara|madhur/i.test(`${v.name} ${v.lang}`)) ||
            voices.find((v) => /en[-_]in|ravi|heera|neerja|prabhat|india/i.test(`${v.name} ${v.lang}`));
          utterance.rate = 0.98;
          utterance.pitch = 0.95;
        } else {
          preferred = voices.find((v) =>
            /daniel|george|mark|david|ravi|english.*uk|english.*in/i.test(v.name)
          );
          utterance.rate = 0.96;
          utterance.pitch = 0.80;
        }
        if (preferred) {
          utterance.voice = preferred;
        }

        speakingRef.current = true;
        setIsSpeaking(true);
        setTtsMode("browser");
        const finishTts = () => {
          speakingRef.current = false;
          ttsCooldownUntilRef.current = performance.now() + 450;
          setIsSpeaking(false);
        };
        utterance.onend = finishTts;
        utterance.onerror = finishTts;
        window.speechSynthesis.speak(utterance);
      }
    },
    [stopSpeaking, voiceEngine, voiceReplyEnabled]
  );

  const startRecognition = useCallback(
    (isWakeMode: boolean) => {
      const Ctor = getSpeechRecognitionCtor();
      if (!Ctor) {
        if (!isWakeMode) {
          void startMediaRecording();
        }
        return;
      }

      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // Ignore
        }
        recognitionRef.current = null;
      }

      setVoiceError(null);
      const rec = new Ctor();
      rec.continuous = isWakeMode;
      rec.interimResults = true;
      rec.lang = speechLangRef.current === "auto" ? "hi-IN" : speechLangRef.current;

      rec.onresult = (event: SpeechRecognitionEventLike) => {
        if (speakingRef.current || performance.now() < ttsCooldownUntilRef.current) {
          return;
        }

        let interim = "";
        let finalChunk = "";

        for (let i = event.resultIndex; i < event.results.length; i++) {
          const res = event.results[i];
          const piece = res[0]?.transcript || "";
          if (res.isFinal) {
            finalChunk += piece;
          } else {
            interim += piece;
          }
        }

        if (manualActiveRef.current) {
          setInterimTranscript(interim || finalChunk);
          if (finalChunk.trim()) {
            const monitor = browserWakeMonitorRef.current;
            if (monitor) {
              const verdict = evaluateOwnerVoiceMatch(
                monitor.getSummary(),
                profileRef.current,
                ownerOnlyRef.current,
                sensitivityRef.current
              );
              monitor.resetStats();
              if (!verdict.accepted) {
                manualActiveRef.current = false;
                setIsListening(false);
                setInterimTranscript("");
                setVoiceError(verdict.reason || "Background voice ignored.");
                return;
              }
            }
            manualActiveRef.current = false;
            setIsListening(false);
            setInterimTranscript("");
            onFinalRef.current(finalChunk.trim(), autoSendRef.current);
            try {
              rec.stop();
            } catch {
              // Ignore
            }
          }
          return;
        }

        if (isWakeMode && finalChunk.trim() && !busyRef.current) {
          const match = finalChunk.match(WAKE_REGEX);
          if (match) {
            const monitor = browserWakeMonitorRef.current;
            if (monitor) {
              const verdict = evaluateOwnerVoiceMatch(
                monitor.getSummary(),
                profileRef.current,
                ownerOnlyRef.current,
                sensitivityRef.current
              );
              monitor.resetStats();
              if (!verdict.accepted) {
                setVoiceError(verdict.reason || "Background voice ignored.");
                return;
              }
            }
            playActivationChime();
            const command = (match[1] || "").trim();
            if (command) {
              setInterimTranscript("");
              onFinalRef.current(command, true);
            } else {
              manualActiveRef.current = true;
              setIsListening(true);
              setInterimTranscript("Listening for your command...");
            }
          } else if (browserWakeMonitorRef.current) {
            browserWakeMonitorRef.current.resetStats();
          }
        }
      };

      rec.onerror = (event: SpeechRecognitionErrorEventLike) => {
        if (event.error === "no-speech" || event.error === "aborted") {
          return;
        }
        if (event.error === "network" && !isWakeMode && hasMediaRecorderSupport()) {
          manualActiveRef.current = false;
          setIsListening(false);
          try {
            rec.abort();
          } catch {
            // Ignore
          }
          void startMediaRecording();
          return;
        }
        if (event.error === "not-allowed" || event.error === "service-not-allowed") {
          setVoiceError("Mic permission blocked. Allow microphone in settings.");
          manualActiveRef.current = false;
          wakeActiveRef.current = false;
          setIsListening(false);
          return;
        }
        setVoiceError(`Voice error: ${event.error}`);
      };

      rec.onend = () => {
        if (manualActiveRef.current) {
          manualActiveRef.current = false;
          setIsListening(false);
          setInterimTranscript("");
        }
        if (wakeEnabledRef.current && wakeActiveRef.current && !manualActiveRef.current) {
          setTimeout(() => {
            if (wakeEnabledRef.current && wakeActiveRef.current && !manualActiveRef.current) {
              startRecognitionRef.current?.(true);
            }
          }, 350);
        }
      };

      recognitionRef.current = rec;
      try {
        rec.start();
      } catch {
        // Ignore InvalidStateError
      }
    },
    [startMediaRecording]
  );

  useEffect(() => {
    startRecognitionRef.current = startRecognition;
  }, [startRecognition]);

  const stopListening = useCallback(() => {
    manualActiveRef.current = false;
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      stopMediaRecorder();
      return;
    }
    setIsListening(false);
    setInterimTranscript("");
    if (recognitionRef.current && !wakeEnabledRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore
      }
    }
  }, [stopMediaRecorder]);

  const togglePushToTalk = useCallback(() => {
    stopSpeaking();
    if (isListening || (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive")) {
      stopListening();
      return;
    }
    if (!getSpeechRecognitionCtor()) {
      void startMediaRecording();
      return;
    }
    manualActiveRef.current = true;
    setIsListening(true);
    setInterimTranscript("");
    startRecognition(false);
  }, [isListening, startMediaRecording, startRecognition, stopListening, stopSpeaking]);

  // Wake Listener (supports BOTH Browser Web Speech + Desktop VAD Wake Loop)
  useEffect(() => {
    if (!wakeWordEnabled || !wakeSupported) {
      wakeActiveRef.current = false;
      desktopWakeCleanupRef.current?.();
      desktopWakeCleanupRef.current = null;
      browserWakeMonitorRef.current?.cleanup();
      browserWakeMonitorRef.current = null;
      if (!manualActiveRef.current && recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // Ignore
        }
        recognitionRef.current = null;
      }
      return;
    }

    wakeActiveRef.current = true;
    const Ctor = getSpeechRecognitionCtor();

    if (Ctor) {
      // Browser SpeechRecognition + optional Web Audio voice gate monitor
      if (hasMediaRecorderSupport()) {
        void getFilteredMicStream()
          .then((stream) => {
            if (!wakeActiveRef.current) {
              stream.getTracks().forEach((t) => t.stop());
              return;
            }
            browserWakeMonitorRef.current?.cleanup();
            browserWakeMonitorRef.current = createVoiceAnalysisPipeline(
              stream,
              sensitivityRef.current
            );
          })
          .catch(() => {
            // Optional monitor; keep speech recognition running cleanly
          });
      }
      if (!manualActiveRef.current) {
        startRecognition(true);
      }
      return () => {
        wakeActiveRef.current = false;
        browserWakeMonitorRef.current?.cleanup();
        browserWakeMonitorRef.current = null;
        if (recognitionRef.current) {
          try {
            recognitionRef.current.abort();
          } catch {
            // Ignore
          }
          recognitionRef.current = null;
        }
      };
    }

    // Desktop / WebView2 VAD Wake Loop (0 network calls until speech exceeds threshold)
    let cancelled = false;
    let wakePipeline: VoiceAnalysisPipeline | null = null;
    let wakeRecorder: MediaRecorder | null = null;
    let pollId: number | null = null;
    let recordingWakeBurst = false;
    let burstTimerId: number | null = null;

    const cleanupDesktopWake = () => {
      cancelled = true;
      if (pollId !== null) window.clearInterval(pollId);
      if (burstTimerId !== null) window.clearTimeout(burstTimerId);
      if (wakeRecorder && wakeRecorder.state !== "inactive") {
        try {
          wakeRecorder.stop();
        } catch {
          // Ignore
        }
      }
      wakePipeline?.cleanup();
      wakePipeline = null;
    };
    desktopWakeCleanupRef.current = cleanupDesktopWake;

    void getFilteredMicStream()
      .then((rawStream) => {
        if (cancelled) {
          rawStream.getTracks().forEach((t) => t.stop());
          return;
        }
        const pipe = createVoiceAnalysisPipeline(rawStream, sensitivityRef.current);
        wakePipeline = pipe;
        const mime = pickRecorderMime();

        pollId = window.setInterval(() => {
          if (
            cancelled ||
            recordingWakeBurst ||
            manualActiveRef.current ||
            busyRef.current ||
            speakingRef.current ||
            performance.now() < ttsCooldownUntilRef.current
          ) {
            return;
          }
          const triggerThreshold = sensitivityRef.current === "strict" ? 0.025 : 0.015;
          if (pipe.getCurrentRms() < triggerThreshold) {
            return;
          }

          recordingWakeBurst = true;
          pipe.resetStats();
          const chunks: Blob[] = [];
          const rec = mime
            ? new MediaRecorder(pipe.filteredStream, { mimeType: mime })
            : new MediaRecorder(pipe.filteredStream);
          wakeRecorder = rec;
          rec.ondataavailable = (ev) => {
            if (ev.data && ev.data.size > 0) chunks.push(ev.data);
          };
          rec.onstop = () => {
            recordingWakeBurst = false;
            if (cancelled) return;
            const summary = pipe.getSummary();
            const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
            if (blob.size < 600) return;

            const verdict = evaluateOwnerVoiceMatch(
              summary,
              profileRef.current,
              ownerOnlyRef.current,
              sensitivityRef.current
            );
            if (!verdict.accepted) return;

            void requestSttTranscript(blob)
              .then((transcript) => {
                if (cancelled || !transcript) return;
                const match = transcript.match(WAKE_REGEX);
                if (!match) return;
                playActivationChime();
                const cmd = (match[1] || "").trim();
                if (cmd) {
                  onFinalRef.current(cmd, true);
                } else {
                  void startMediaRecording();
                }
              })
              .catch(() => {
                // Ignore transient wake STT failures cleanly
              });
          };

          rec.start(200);
          const stopBurst = () => {
            if (burstTimerId !== null) {
              window.clearTimeout(burstTimerId);
              burstTimerId = null;
            }
            if (rec.state !== "inactive") {
              try {
                rec.stop();
              } catch {
                recordingWakeBurst = false;
              }
            }
          };
          const silenceWatch = window.setInterval(() => {
            if (cancelled || !recordingWakeBurst) {
              window.clearInterval(silenceWatch);
              return;
            }
            if (pipe.isSilentFor(950)) {
              window.clearInterval(silenceWatch);
              stopBurst();
            }
          }, 180);
          burstTimerId = window.setTimeout(() => {
            window.clearInterval(silenceWatch);
            stopBurst();
          }, 4200);
        }, 120);
      })
      .catch(() => {
        if (!cancelled) {
          setVoiceError("Mic unavailable for Wake Word listening.");
        }
      });

    return cleanupDesktopWake;
  }, [wakeWordEnabled, wakeSupported, startRecognition, startMediaRecording]);

  useEffect(() => {
    return () => {
      stopSpeaking();
      stopMediaRecorder();
      pipelineRef.current?.cleanup();
      desktopWakeCleanupRef.current?.();
      browserWakeMonitorRef.current?.cleanup();
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // Ignore
        }
      }
    };
  }, [stopMediaRecorder, stopSpeaking]);

  return {
    speechSupported,
    isListening,
    isSpeaking,
    isWakeArmed: wakeWordEnabled && wakeSupported && !isListening && !isSpeaking,
    interimTranscript,
    voiceError,
    ttsMode,
    togglePushToTalk,
    stopListening,
    speak,
    stopSpeaking,
    clearVoiceError: () => setVoiceError(null),
  };
}
