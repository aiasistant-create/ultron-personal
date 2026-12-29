"use client";

import React from "react";
import { Cpu, Activity, Cloud, Lock, Settings, Menu, Radio } from "lucide-react";
import { HealthResponse } from "@/lib/api";

interface HeaderProps {
  health: HealthResponse | null;
  onOpenHardwareModal: () => void;
  onOpenSettingsModal: () => void;
  onToggleSidebar: () => void;
  wakeWordActive: boolean;
}

export const Header: React.FC<HeaderProps> = ({
  health,
  onOpenHardwareModal,
  onOpenSettingsModal,
  onToggleSidebar,
  wakeWordActive,
}) => {
  const isOnline = health?.status === "operational";
  const ollamaOnline = health?.providers?.ollama?.is_available;
  const geminiOnline = health?.providers?.gemini?.is_available;
  const gpuName = health?.hardware?.gpu_name || "Cloud / Local";

  return (
    <header className="border-b border-red-950/70 bg-[#090305]/85 backdrop-blur-md sticky top-0 z-40 px-3 sm:px-6 py-2.5 sm:py-3 flex items-center justify-between gap-2">
      {/* Left: Mobile Menu + Brand Identity */}
      <div className="flex items-center space-x-2.5 sm:space-x-3 min-w-0">
        <button
          type="button"
          onClick={onToggleSidebar}
          aria-label="Toggle sessions sidebar"
          className="md:hidden p-2 rounded-lg border border-red-950/70 bg-red-950/20 text-red-300 hover:bg-red-900/30 transition"
        >
          <Menu className="w-4 h-4" />
        </button>

        <div className="relative flex items-center justify-center w-9 h-9 sm:w-10 sm:h-10 rounded-xl bg-red-950/50 border border-red-500/40 shadow-[0_0_18px_rgba(220,38,38,0.28)] flex-shrink-0">
          <span className="w-3.5 h-3.5 rounded-full bg-gradient-to-br from-red-100 via-red-400 to-red-700 shadow-[0_0_12px_rgba(248,113,113,0.9)]" />
          <span className="absolute -top-0.5 -right-0.5 flex h-2.5 w-2.5">
            <span
              className={`animate-ping absolute inline-flex h-full w-full rounded-full opacity-75 ${
                isOnline ? "bg-emerald-400" : "bg-red-500"
              }`}
            />
            <span
              className={`relative inline-flex rounded-full h-2.5 w-2.5 ${
                isOnline ? "bg-emerald-500" : "bg-red-500"
              }`}
            />
          </span>
        </div>

        <div className="min-w-0">
          <div className="flex items-center space-x-2">
            <h1 className="text-base sm:text-lg font-bold tracking-[0.22em] text-slate-100 font-mono">
              ULTRON
            </h1>
            <span className="hidden sm:inline-block text-[10px] font-mono px-2 py-0.5 rounded border border-red-500/30 bg-red-950/40 text-red-300">
              AMBROSE CORE
            </span>
          </div>
          <p className="text-[10px] sm:text-xs text-red-300/70 tracking-wide truncate">
            {isOnline ? "Backend Connected" : "UI Preview • Awaiting Backend"}
          </p>
        </div>
      </div>

      {/* Right: Status Badges & Actions */}
      <div className="flex items-center space-x-1.5 sm:space-x-2.5 flex-shrink-0">
        {wakeWordActive && (
          <div
            className="hidden sm:flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg border border-red-500/40 bg-red-950/35 text-red-300 text-[11px] font-mono"
            title='Wake phrase "Hey Ultron" armed'
          >
            <Radio className="w-3.5 h-3.5 text-red-400 animate-pulse" />
            <span>HEY ULTRON</span>
          </div>
        )}

        {/* Local AI Engine Status */}
        <div
          className={`hidden lg:flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg border text-[11px] font-mono transition-colors ${
            ollamaOnline
              ? "border-emerald-500/30 bg-emerald-950/20 text-emerald-300"
              : "border-red-950/80 bg-black/40 text-slate-400"
          }`}
          title="Ollama Local Engine"
        >
          <Activity className="w-3.5 h-3.5" />
          <span>Ollama:</span>
          <span className="font-semibold uppercase text-[10px]">
            {ollamaOnline ? "On" : "Off"}
          </span>
        </div>

        {/* Gemini Cloud Brain Status */}
        <div
          className={`hidden xl:flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg border text-[11px] font-mono ${
            geminiOnline
              ? "border-red-500/40 bg-red-950/30 text-red-200"
              : "border-red-950/60 bg-black/40 text-slate-500"
          }`}
          title="Google Gemini Brain (Backend Only)"
        >
          <Cloud className="w-3.5 h-3.5 text-red-400" />
          <span>Gemini:</span>
          <span className="font-semibold uppercase text-[10px]">
            {geminiOnline ? "Online" : "Offline"}
          </span>
        </div>

        {/* Privacy Lock Indicator */}
        <div
          className="hidden md:flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg border border-red-950/60 bg-black/40 text-slate-400 text-[11px] font-mono"
          title="Keys kept strictly server-side; sensitive data filtered"
        >
          <Lock className="w-3.5 h-3.5 text-red-400" />
          <span>Guard</span>
        </div>

        {/* Hardware Button */}
        <button
          type="button"
          onClick={onOpenHardwareModal}
          className="hidden sm:flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg border border-red-900/60 bg-red-950/25 hover:bg-red-900/35 text-red-200 text-[11px] font-mono transition"
          title="Hardware & Model Diagnostics"
        >
          <Cpu className="w-3.5 h-3.5 text-red-400" />
          <span className="max-w-[110px] truncate">{gpuName}</span>
        </button>

        {/* Settings Button */}
        <button
          type="button"
          onClick={onOpenSettingsModal}
          className="flex items-center space-x-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg border border-red-500/40 bg-red-950/40 hover:bg-red-900/50 text-red-200 text-xs font-mono transition shadow-[0_0_12px_rgba(220,38,38,0.2)]"
          title="ULTRON Settings, Voice & Memory"
        >
          <Settings className="w-3.5 h-3.5 text-red-400" />
          <span className="hidden sm:inline">Settings</span>
        </button>
      </div>
    </header>
  );
};
