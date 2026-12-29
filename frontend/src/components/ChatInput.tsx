"use client";

import React, { useState } from "react";
import { Send, Mic, MicOff, Lock, Cloud, HardDrive, Sparkles, AlertCircle } from "lucide-react";
import { ProviderName } from "@/lib/api";

interface ChatInputProps {
  input: string;
  onInputChange: (value: string) => void;
  onSendMessage: (
    message: string,
    provider: ProviderName,
    allowCloudFallback: boolean
  ) => void;
  isLoading: boolean;
  defaultProvider: ProviderName;
  isListening: boolean;
  speechSupported: boolean;
  voiceError: string | null;
  onToggleMic: () => void;
  onDismissVoiceError: () => void;
}

const SENSITIVE_REGEX =
  /(?:sk-[a-zA-Z0-9_-]{20,}|(?:api[_-]?key|secret[_-]?key|password|passwd|pwd)\s*[:=]\s*\S+|bearer\s+[a-zA-Z0-9_\-\.]{20,})/i;

export const ChatInput: React.FC<ChatInputProps> = ({
  input,
  onInputChange,
  onSendMessage,
  isLoading,
  defaultProvider,
  isListening,
  speechSupported,
  voiceError,
  onToggleMic,
  onDismissVoiceError,
}) => {
  const [provider, setProvider] = useState<ProviderName>(defaultProvider);
  const [allowCloudFallback, setAllowCloudFallback] = useState(false);

  const isSensitive = SENSITIVE_REGEX.test(input);
  const effectiveProvider: ProviderName = isSensitive ? "ollama" : provider;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isLoading) return;
    onSendMessage(input.trim(), effectiveProvider, isSensitive ? false : allowCloudFallback);
    onInputChange("");
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e);
    }
  };

  return (
    <div className="border-t border-red-950/70 bg-[#090305]/90 backdrop-blur-md px-3 sm:px-4 pt-2.5 pb-[max(0.75rem,env(safe-area-inset-bottom))] space-y-2.5 font-mono text-xs">
      {/* Voice Error Banner */}
      {voiceError && (
        <div className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg bg-red-950/45 border border-red-500/40 text-red-200 text-[11px]">
          <div className="flex items-center gap-2 min-w-0">
            <AlertCircle className="w-3.5 h-3.5 flex-shrink-0 text-red-400" />
            <span className="truncate">{voiceError}</span>
          </div>
          <button
            type="button"
            onClick={onDismissVoiceError}
            className="text-red-300 hover:text-white text-[10px] underline flex-shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Privacy Warning Banner */}
      {isSensitive && (
        <div className="flex items-center space-x-2 px-3 py-1.5 rounded-lg bg-amber-950/40 border border-amber-500/40 text-amber-300 text-[11px]">
          <AlertCircle className="w-4 h-4 flex-shrink-0" />
          <span>
            Sensitive pattern detected. Locked to <strong>Local Ollama</strong> (zero cloud exposure).
          </span>
        </div>
      )}

      {/* Control Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center space-x-1 bg-black/50 border border-red-950/80 rounded-lg p-0.5">
            <button
              type="button"
              disabled={isSensitive}
              onClick={() => setProvider("gemini")}
              className={`flex items-center space-x-1 px-2 py-1 rounded-md text-[10px] sm:text-[11px] transition ${
                isSensitive ? "opacity-40 cursor-not-allowed text-slate-600" : ""
              } ${
                effectiveProvider === "gemini"
                  ? "bg-red-950/80 text-red-200 border border-red-500/40 shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Sparkles className="w-3 h-3" />
              <span>Gemini</span>
            </button>

            <button
              type="button"
              onClick={() => setProvider("ollama")}
              className={`flex items-center space-x-1 px-2 py-1 rounded-md text-[10px] sm:text-[11px] transition ${
                effectiveProvider === "ollama"
                  ? "bg-red-950/80 text-red-200 border border-red-500/35 shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <HardDrive className="w-3 h-3" />
              <span>Ollama</span>
            </button>

            <button
              type="button"
              disabled={isSensitive}
              onClick={() => setProvider("openai")}
              className={`flex items-center space-x-1 px-2 py-1 rounded-md text-[10px] sm:text-[11px] transition ${
                isSensitive ? "opacity-40 cursor-not-allowed text-slate-600" : ""
              } ${
                effectiveProvider === "openai"
                  ? "bg-red-950/80 text-red-200 border border-red-500/35 shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Cloud className="w-3 h-3" />
              <span>OpenAI</span>
            </button>
          </div>

          <label className="hidden sm:flex items-center space-x-1.5 text-slate-400 text-[11px] cursor-pointer select-none">
            <input
              type="checkbox"
              checked={allowCloudFallback}
              onChange={(e) => setAllowCloudFallback(e.target.checked)}
              disabled={isSensitive}
              className="rounded bg-black border-red-950 accent-red-600 w-3.5 h-3.5"
            />
            <span>Cloud fallback</span>
          </label>
        </div>

        <div className="hidden sm:flex items-center space-x-1 text-slate-500 text-[10px]">
          <Lock className="w-3 h-3 text-red-500/80" />
          <span>Backend-only keys</span>
        </div>
      </div>

      {/* Input + Voice + Send */}
      <form onSubmit={handleSubmit} className="relative flex items-end gap-2">
        <button
          type="button"
          onClick={onToggleMic}
          disabled={!speechSupported || isLoading}
          title={
            !speechSupported
              ? "Web Speech API unsupported in this browser"
              : isListening
              ? "Stop listening"
              : "Push-to-talk"
          }
          className={`flex-shrink-0 w-11 h-11 rounded-xl border flex items-center justify-center transition ${
            isListening
              ? "bg-red-600 border-red-400 text-white shadow-[0_0_18px_rgba(239,68,68,0.65)] animate-pulse"
              : "bg-red-950/40 border-red-800/60 text-red-300 hover:bg-red-900/50 hover:text-white disabled:opacity-35"
          }`}
        >
          {isListening ? <Mic className="w-5 h-5" /> : <MicOff className="w-5 h-5" />}
        </button>

        <div className="relative flex-1">
          <textarea
            rows={1}
            value={input}
            onChange={(e) => onInputChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              isListening
                ? "Listening... speak now"
                : 'Message ULTRON or say "Hey Ultron"...'
            }
            disabled={isLoading}
            className="w-full min-h-[44px] max-h-32 rounded-xl bg-[#14070a]/95 border border-red-900/50 px-3.5 py-2.5 pr-12 text-slate-100 placeholder-slate-500 focus:outline-none focus:border-red-500/70 focus:ring-1 focus:ring-red-500/35 transition resize-none font-sans text-sm"
          />
          <button
            type="submit"
            disabled={!input.trim() || isLoading}
            aria-label="Send message"
            className="absolute right-2 bottom-2 p-2 rounded-lg bg-red-600 text-white hover:bg-red-500 disabled:opacity-30 disabled:hover:bg-red-600 transition shadow-[0_0_14px_rgba(220,38,38,0.35)]"
          >
            <Send className="w-4 h-4" />
          </button>
        </div>
      </form>
    </div>
  );
};
