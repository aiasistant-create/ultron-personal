"use client";

import React from "react";
import { Cpu, X, CheckCircle2, AlertTriangle, Terminal } from "lucide-react";
import { HardwareInfo } from "@/lib/api";

interface HardwareModalProps {
  isOpen: boolean;
  onClose: () => void;
  hardware: HardwareInfo | null;
}

export const HardwareModal: React.FC<HardwareModalProps> = ({
  isOpen,
  onClose,
  hardware,
}) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-3 sm:p-4">
      <div className="relative w-full max-w-2xl bg-[#0d0406] border border-red-600/40 rounded-2xl shadow-[0_0_36px_rgba(220,38,38,0.22)] overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-red-950/70 bg-red-950/20">
          <div className="flex items-center space-x-2">
            <Cpu className="w-5 h-5 text-red-400" />
            <h2 className="text-sm sm:text-base font-semibold text-slate-100 font-mono">
              Hardware Diagnostics & Local Models
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-red-950/50 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-5 space-y-5 max-h-[75vh] overflow-y-auto font-mono text-xs">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="p-3 rounded-xl border border-red-950/60 bg-black/40">
              <span className="text-slate-400 block text-[10px]">GPU</span>
              <span className="text-red-300 font-bold text-xs truncate block mt-0.5">
                {hardware?.gpu_name || "Pending backend"}
              </span>
            </div>
            <div className="p-3 rounded-xl border border-red-950/60 bg-black/40">
              <span className="text-slate-400 block text-[10px]">Total VRAM</span>
              <span className="text-emerald-400 font-bold text-xs block mt-0.5">
                {hardware?.vram_total_mb ? `${hardware.vram_total_mb} MiB` : "—"}
              </span>
            </div>
            <div className="p-3 rounded-xl border border-red-950/60 bg-black/40">
              <span className="text-slate-400 block text-[10px]">Free VRAM</span>
              <span className="text-emerald-400 font-bold text-xs block mt-0.5">
                {hardware?.vram_free_mb ? `${hardware.vram_free_mb} MiB` : "—"}
              </span>
            </div>
            <div className="p-3 rounded-xl border border-red-950/60 bg-black/40">
              <span className="text-slate-400 block text-[10px]">Driver</span>
              <span className="text-slate-300 font-bold text-xs block mt-0.5">
                {hardware?.driver_version || "—"}
              </span>
            </div>
          </div>

          <div className="space-y-3">
            <h3 className="text-[11px] uppercase tracking-wider text-red-400 font-bold">
              Recommended Local Ollama Models
            </h3>
            {!hardware?.recommended_models?.length ? (
              <div className="p-4 rounded-xl border border-red-950/50 bg-black/30 text-slate-400 text-[11px]">
                Connect the FastAPI backend to load live GPU telemetry and local model options.
                Cloud Gemini mode (Step 2) requires no local GPU.
              </div>
            ) : (
              <div className="space-y-2.5">
                {hardware.recommended_models.map((model) => (
                  <div
                    key={model.name}
                    className={`p-3.5 rounded-xl border transition ${
                      model.fits_vram
                        ? "border-red-900/50 bg-black/40 hover:border-red-500/40"
                        : "border-zinc-800 bg-black/25 opacity-60"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center space-x-2 min-w-0">
                        {model.fits_vram ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />
                        ) : (
                          <AlertTriangle className="w-4 h-4 text-amber-500 flex-shrink-0" />
                        )}
                        <span className="text-slate-100 font-bold text-xs truncate">
                          {model.name}
                        </span>
                        <span className="text-slate-400 text-[10px] px-1.5 py-0.5 rounded bg-zinc-900">
                          {model.parameters}
                        </span>
                      </div>
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded font-semibold flex-shrink-0 ${
                          model.fits_vram
                            ? "bg-emerald-950/60 text-emerald-300 border border-emerald-500/30"
                            : "bg-red-950/60 text-red-300 border border-red-500/30"
                        }`}
                      >
                        {model.fits_vram ? `~${model.vram_required_mb} MB` : "Exceeds VRAM"}
                      </span>
                    </div>
                    <p className="mt-1.5 text-slate-300 text-[11px] leading-relaxed">
                      {model.description}
                    </p>
                    {model.fits_vram && (
                      <div className="mt-2 flex items-center justify-between bg-black/70 px-3 py-1.5 rounded-lg border border-red-950/60 text-[11px] text-red-300">
                        <div className="flex items-center space-x-2">
                          <Terminal className="w-3.5 h-3.5 text-slate-500" />
                          <code>ollama run {model.name}</code>
                        </div>
                        <span className="text-[10px] text-slate-500">PowerShell</span>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-red-950/70 bg-red-950/15 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 bg-red-600 hover:bg-red-500 text-white font-mono font-semibold rounded-lg text-xs transition"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
