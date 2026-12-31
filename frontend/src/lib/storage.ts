/**
 * Client-side ULTRON preferences & local long-term memory draft.
 * NOTE: Never store API keys, OAuth secrets, or passwords here.
 * In Step 2, long-term facts sync to the cloud backend database.
 */

export type VoiceEngine = "system" | "elevenlabs";
export type VoiceSensitivity = "normal" | "strict";
export type SpeechLanguageMode = "auto" | "en-IN" | "hi-IN" | "mr-IN";

export interface OwnerVoiceProfile {
  pitchHz: number;
  centroidHz: number;
  meanRms: number;
  enrolledAt: string;
}

export interface UltronSettings {
  displayName: string;
  niche: string;
  preferences: string;
  memoryEnabled: boolean;
  voiceReplyEnabled: boolean;
  voiceEngine: VoiceEngine;
  speechLang: SpeechLanguageMode;
  wakeWordEnabled: boolean;
  autoSendVoice: boolean;
  ownerVoiceOnly: boolean;
  voiceSensitivity: VoiceSensitivity;
  ownerVoiceProfile: OwnerVoiceProfile | null;
  backendUrl: string;
  accessKey: string;
}

export const DEFAULT_ULTRON_SETTINGS: UltronSettings = {
  displayName: "Sir",
  niche: "",
  preferences: "",
  memoryEnabled: true,
  voiceReplyEnabled: true,
  voiceEngine: "system",
  speechLang: "auto",
  wakeWordEnabled: false,
  autoSendVoice: true,
  ownerVoiceOnly: false,
  voiceSensitivity: "normal",
  ownerVoiceProfile: null,
  backendUrl: "",
  accessKey: "",
};

const STORAGE_KEY = "ultron.personal.settings.v1";

export function loadUltronSettings(): UltronSettings {
  if (typeof window === "undefined") {
    return { ...DEFAULT_ULTRON_SETTINGS };
  }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_ULTRON_SETTINGS };
    const parsed = JSON.parse(raw) as Partial<UltronSettings>;
    return {
      ...DEFAULT_ULTRON_SETTINGS,
      ...parsed,
    };
  } catch {
    return { ...DEFAULT_ULTRON_SETTINGS };
  }
}

export function saveUltronSettings(settings: UltronSettings): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // Ignore storage quota/privacy-mode errors gracefully
  }
}
