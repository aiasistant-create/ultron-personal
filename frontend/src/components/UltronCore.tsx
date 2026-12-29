"use client";

import React from "react";
import { Mic, MicOff, Volume2, Loader2 } from "lucide-react";

export type CoreState = "idle" | "listening" | "wake_armed" | "thinking" | "speaking";

interface UltronCoreProps {
  state: CoreState;
  size?: "hero" | "compact";
  onClick?: () => void;
  disabled?: boolean;
  label?: string;
}

const STATE_LABEL: Record<CoreState, string> = {
  idle: "TAP CORE TO SPEAK",
  wake_armed: 'LISTENING FOR "HEY ULTRON"',
  listening: "LISTENING...",
  thinking: "PROCESSING...",
  speaking: "ULTRON SPEAKING",
};

const BAR_DELAYS = [0, 0.14, 0.28, 0.08, 0.22, 0.12, 0.3];

export const UltronCore: React.FC<UltronCoreProps> = ({
  state,
  size = "hero",
  onClick,
  disabled = false,
  label,
}) => {
  const isHero = size === "hero";
  const isListening = state === "listening";
  const isSpeaking = state === "speaking";
  const isThinking = state === "thinking";
  const isWakeArmed = state === "wake_armed";

  const orbAnimation = isSpeaking
    ? "animate-ultron-speak"
    : isListening
    ? "animate-ultron-listen"
    : "animate-ultron-breathe";

  const ringSpin = isThinking || isListening ? "animate-ultron-spin-fast" : "animate-ultron-spin";

  return (
    <div className="flex flex-col items-center select-none">
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        aria-label={label || STATE_LABEL[state]}
        className={`group relative flex items-center justify-center rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-red-400/70 transition-transform active:scale-95 ${
          disabled ? "cursor-not-allowed opacity-70" : "cursor-pointer"
        } ${isHero ? "w-44 h-44 sm:w-48 sm:h-48" : "w-12 h-12"}`}
      >
        {/* Outer Ripple Waves (active when listening / speaking) */}
        {(isListening || isSpeaking) && (
          <>
            <span
              className={`absolute inset-0 rounded-full border border-red-500/60 animate-ultron-ripple ${
                isHero ? "" : "border"
              }`}
            />
            <span
              className="absolute inset-0 rounded-full border border-red-400/40 animate-ultron-ripple"
              style={{ animationDelay: "0.7s" }}
            />
          </>
        )}

        {/* Ambient Radial Halo */}
        <span
          className={`absolute rounded-full pointer-events-none transition-all duration-500 ${
            isHero ? "inset-2" : "-inset-1"
          } ${
            isListening || isSpeaking
              ? "bg-red-600/30 blur-2xl"
              : isWakeArmed
              ? "bg-red-700/22 blur-xl"
              : "bg-red-900/20 blur-xl group-hover:bg-red-600/25"
          }`}
        />

        {/* Outer Dashed Rotating Ring */}
        {isHero && (
          <svg
            viewBox="0 0 240 240"
            className={`absolute inset-0 w-full h-full pointer-events-none ${ringSpin}`}
          >
            <circle
              cx="120"
              cy="120"
              r="112"
              fill="none"
              stroke="rgba(220, 38, 38, 0.35)"
              strokeWidth="1.5"
              strokeDasharray="10 8"
            />
            <circle
              cx="120"
              cy="120"
              r="102"
              fill="none"
              stroke="rgba(248, 113, 113, 0.55)"
              strokeWidth="2"
              strokeDasharray="48 34 12 34"
            />
          </svg>
        )}

        {/* Counter-Rotating Inner Reticle */}
        {isHero && (
          <svg
            viewBox="0 0 240 240"
            className="absolute inset-0 w-full h-full pointer-events-none animate-ultron-spin-reverse"
          >
            <circle
              cx="120"
              cy="120"
              r="84"
              fill="none"
              stroke="rgba(252, 165, 165, 0.35)"
              strokeWidth="1.2"
              strokeDasharray="24 18"
            />
            <line x1="120" y1="24" x2="120" y2="38" stroke="#f87171" strokeWidth="2" />
            <line x1="120" y1="202" x2="120" y2="216" stroke="#f87171" strokeWidth="2" />
            <line x1="24" y1="120" x2="38" y2="120" stroke="#f87171" strokeWidth="2" />
            <line x1="202" y1="120" x2="216" y2="120" stroke="#f87171" strokeWidth="2" />
          </svg>
        )}

        {/* Primary Pulsing Plasma Core */}
        <span
          className={`relative flex items-center justify-center rounded-full border transition-colors ${orbAnimation} ${
            isHero ? "w-24 h-24 sm:w-28 sm:h-28 border-red-200/50" : "w-9 h-9 border-red-300/60"
          }`}
          style={{
            background: isThinking
              ? "radial-gradient(circle at 38% 35%, #fef2f2 0%, #fca5a5 20%, #dc2626 56%, #450a0a 100%)"
              : isListening
              ? "radial-gradient(circle at 38% 35%, #ffffff 0%, #fecaca 22%, #ef4444 55%, #7f1d1d 100%)"
              : isSpeaking
              ? "radial-gradient(circle at 38% 35%, #ffffff 0%, #fca5a5 25%, #ef4444 58%, #7f1d1d 100%)"
              : "radial-gradient(circle at 38% 35%, #fee2e2 0%, #f87171 22%, #b91c1c 62%, #2b0608 100%)",
          }}
        >
          {/* Center Icon or Equalizer */}
          {isSpeaking && isHero ? (
            <span className="flex items-center gap-1 h-9">
              {BAR_DELAYS.map((delay, idx) => (
                <span
                  key={idx}
                  className="w-1 h-8 rounded-full bg-red-50/95 animate-ultron-bar"
                  style={{ animationDelay: `${delay}s` }}
                />
              ))}
            </span>
          ) : isThinking ? (
            <Loader2 className={`${isHero ? "w-8 h-8" : "w-4 h-4"} text-red-50 animate-spin`} />
          ) : isSpeaking ? (
            <Volume2 className="w-4 h-4 text-red-50" />
          ) : isListening || isWakeArmed ? (
            <Mic className={`${isHero ? "w-8 h-8" : "w-4 h-4"} text-red-50 drop-shadow`} />
          ) : (
            <MicOff
              className={`${
                isHero ? "w-7 h-7" : "w-4 h-4"
              } text-red-100/85 group-hover:text-white transition`}
            />
          )}
        </span>
      </button>

      {isHero && (
        <div className="mt-2.5 flex flex-col items-center space-y-0.5">
          <span
            className={`text-[11px] font-mono tracking-[0.22em] uppercase transition-colors ${
              isListening || isSpeaking
                ? "text-red-300"
                : isWakeArmed
                ? "text-red-400"
                : "text-red-400/75"
            }`}
          >
            {label || STATE_LABEL[state]}
          </span>
        </div>
      )}
    </div>
  );
};
