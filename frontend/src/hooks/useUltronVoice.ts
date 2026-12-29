"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { requestTtsAudio } from "@/lib/api";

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

function getSpeechRecognitionCtor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };
  return win.SpeechRecognition || win.webkitSpeechRecognition || null;
}

/** Short subtle futuristic cue when wake phrase triggers. */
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
  autoSendVoice: boolean;
  isBusy: boolean;
  onFinalTranscript: (text: string, shouldAutoSend: boolean) => void;
}

const noopSubscribe = () => () => {};
const getSpeechSupportedSnapshot = () => Boolean(getSpeechRecognitionCtor());
const getServerSnapshot = () => false;

export function useUltronVoice({
  wakeWordEnabled,
  voiceReplyEnabled,
  autoSendVoice,
  isBusy,
  onFinalTranscript,
}: UseUltronVoiceOptions) {
  const speechSupported = useSyncExternalStore(
    noopSubscribe,
    getSpeechSupportedSnapshot,
    getServerSnapshot
  );
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [interimTranscript, setInterimTranscript] = useState("");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [ttsMode, setTtsMode] = useState<"idle" | "elevenlabs" | "browser">("idle");

  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const startRecognitionRef = useRef<((isWakeMode: boolean) => void) | null>(null);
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

  const speak = useCallback(
    async (text: string) => {
      if (!voiceReplyEnabled || !text.trim()) return;
      stopSpeaking();

      const cleaned = text.replace(/```[\s\S]*?```/g, "code block").replace(/[*_`#]+/g, "").trim();
      if (!cleaned) return;

      // 1. Prefer backend ElevenLabs TTS proxy when configured (Step 2)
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

      // 2. Graceful browser speechSynthesis fallback (works immediately with zero keys!)
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        const utterance = new SpeechSynthesisUtterance(cleaned.slice(0, 600));
        utterance.rate = 0.96;
        utterance.pitch = 0.78; // Deeper commanding tone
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
    [stopSpeaking, voiceReplyEnabled]
  );

  const startRecognition = useCallback((isWakeMode: boolean) => {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceError("Voice input requires Chrome or Edge (HTTPS / localhost).");
      return;
    }

    if (recognitionRef.current) {
      try {
        recognitionRef.current.abort();
      } catch {
        // Ignore already-stopped instance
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

      // Wake-word mode: trigger on "Hey Ultron <command>"
      if (isWakeMode && finalChunk.trim() && !busyRef.current) {
        const match = finalChunk.match(WAKE_REGEX);
        if (match) {
          playActivationChime();
          const command = (match[1] || "").trim();
          if (command) {
            setInterimTranscript("");
            onFinalRef.current(command, true);
          } else {
            // User said only "Hey Ultron" — switch into active command capture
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
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        setVoiceError("Mic permission blocked. Allow microphone in browser settings.");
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
      // Keep wake-word mode alive while enabled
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
      // Ignore InvalidStateError if already started
    }
  }, []);

  useEffect(() => {
    startRecognitionRef.current = startRecognition;
  }, [startRecognition]);

  const stopListening = useCallback(() => {
    manualActiveRef.current = false;
    setIsListening(false);
    setInterimTranscript("");
    if (recognitionRef.current && !wakeEnabledRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore
      }
    }
  }, []);

  const togglePushToTalk = useCallback(() => {
    stopSpeaking();
    if (isListening) {
      stopListening();
      return;
    }
    manualActiveRef.current = true;
    setIsListening(true);
    setInterimTranscript("");
    startRecognition(false);
  }, [isListening, startRecognition, stopListening, stopSpeaking]);

  // Manage background wake-word listener lifecycle (active while app is open)
  useEffect(() => {
    if (!wakeWordEnabled || !speechSupported) {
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
  }, [wakeWordEnabled, speechSupported, startRecognition]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      stopSpeaking();
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // Ignore
        }
      }
    };
  }, [stopSpeaking]);

  return {
    speechSupported,
    isListening,
    isSpeaking,
    isWakeArmed: wakeWordEnabled && speechSupported && !isListening && !isSpeaking,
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
