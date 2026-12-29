"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { requestSttTranscript, requestTtsAudio } from "@/lib/api";
import { VoiceEngine } from "@/lib/storage";

/** Minimal typed declarations for browser Web Speech API (avoids `any`). */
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
    // WebView2 exposes SpeechRecognition but fails with 'network' offline/cloud errors;
    // prefer MediaRecorder + /api/voice/stt on desktop!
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

/** Short subtle futuristic cue when wake phrase or recording triggers. */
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

const WAKE_REGEX = /\b(?:hey|hi|ok|okay)?\s*ultron\b[\s,.!?-]*(.*)/i;

interface UseUltronVoiceOptions {
  wakeWordEnabled: boolean;
  voiceReplyEnabled: boolean;
  voiceEngine?: VoiceEngine;
  autoSendVoice: boolean;
  isBusy: boolean;
  onFinalTranscript: (text: string, shouldAutoSend: boolean) => void;
}

const noopSubscribe = () => () => {};
const getVoiceSupportedSnapshot = () =>
  Boolean(getSpeechRecognitionCtor()) || hasMediaRecorderSupport();
const getWakeWordSupportedSnapshot = () => Boolean(getSpeechRecognitionCtor());
const getServerSnapshot = () => false;

export function useUltronVoice({
  wakeWordEnabled,
  voiceReplyEnabled,
  voiceEngine = "system",
  autoSendVoice,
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
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const recordStopTimerRef = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const manualActiveRef = useRef(false);
  const wakeActiveRef = useRef(false);
  const onFinalRef = useRef(onFinalTranscript);
  const autoSendRef = useRef(autoSendVoice);
  const wakeEnabledRef = useRef(wakeWordEnabled);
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
    setIsSpeaking(false);
    setTtsMode("idle");
  }, []);

  const stopMediaRecorder = useCallback(() => {
    if (recordStopTimerRef.current !== null) {
      window.clearTimeout(recordStopTimerRef.current);
      recordStopTimerRef.current = null;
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
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;

      const preferredMime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
        ? "audio/webm"
        : "";
      const recorder = preferredMime
        ? new MediaRecorder(stream, { mimeType: preferredMime })
        : new MediaRecorder(stream);

      audioChunksRef.current = [];
      recorder.ondataavailable = (ev: BlobEvent) => {
        if (ev.data && ev.data.size > 0) {
          audioChunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = () => {
        const chunks = audioChunksRef.current;
        audioChunksRef.current = [];
        mediaRecorderRef.current = null;
        stream.getTracks().forEach((track) => track.stop());
        mediaStreamRef.current = null;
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

        setInterimTranscript("Transcribing speech...");
        void requestSttTranscript(blob)
          .then((transcript) => {
            setInterimTranscript("");
            if (transcript) {
              onFinalRef.current(transcript, autoSendRef.current);
            } else {
              setVoiceError("No clear speech detected. Tap core and speak clearly.");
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
      setInterimTranscript("Recording... tap core/mic again to send");
      playActivationChime();
      recorder.start();

      // Safety auto-stop at 15 seconds so mic never stays stuck open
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

      // 1. Optional Backend ElevenLabs TTS proxy (only when explicitly selected)
      if (voiceEngine === "elevenlabs") {
        const blob = await requestTtsAudio(cleaned);
        if (blob) {
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audioRef.current = audio;
          setIsSpeaking(true);
          setTtsMode("elevenlabs");
          const finish = () => {
            URL.revokeObjectURL(url);
            if (audioRef.current === audio) {
              audioRef.current = null;
            }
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

      // 2. Original ULTRON System Default voice (browser/OS speechSynthesis)
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        const utterance = new SpeechSynthesisUtterance(cleaned.slice(0, 600));
        utterance.rate = 0.96;
        utterance.pitch = 0.78;
        utterance.volume = 1.0;

        const voices = window.speechSynthesis.getVoices();
        const preferred = voices.find((v) =>
          /daniel|george|mark|david|ravi|english.*uk|english.*in/i.test(v.name)
        );
        if (preferred) {
          utterance.voice = preferred;
        }

        setIsSpeaking(true);
        setTtsMode("browser");
        utterance.onend = () => setIsSpeaking(false);
        utterance.onerror = () => setIsSpeaking(false);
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
      rec.lang = "en-IN";

      rec.onresult = (event: SpeechRecognitionEventLike) => {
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
          }
        }
      };

      rec.onerror = (event: SpeechRecognitionErrorEventLike) => {
        if (event.error === "no-speech" || event.error === "aborted") {
          return;
        }
        // Seamless fallback to MediaRecorder + backend STT if Web Speech hits 'network'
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

  useEffect(() => {
    if (!wakeWordEnabled || !wakeSupported) {
      wakeActiveRef.current = false;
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
    if (!manualActiveRef.current) {
      startRecognition(true);
    }

    return () => {
      wakeActiveRef.current = false;
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // Ignore
        }
        recognitionRef.current = null;
      }
    };
  }, [wakeWordEnabled, wakeSupported, startRecognition]);

  useEffect(() => {
    return () => {
      stopSpeaking();
      stopMediaRecorder();
      if (mediaStreamRef.current) {
        mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      }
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
