"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  User,
  Sparkles,
  Volume2,
  Calendar,
  Video,
  TrendingUp,
  Wrench,
  ExternalLink,
  Play,
  AppWindow,
  Download,
  ShieldAlert,
  FileSpreadsheet,
  CheckSquare,
  Bookmark,
  Cpu,
  Image as ImageIcon,
  Film,
  Mail,
} from "lucide-react";
import { ChatActionItem, MessageRecord, executeClientAction } from "@/lib/api";
import { UltronCore, CoreState } from "@/components/UltronCore";

interface ChatWindowProps {
  messages: MessageRecord[];
  isLoading: boolean;
  activeProvider: string;
  coreState: CoreState;
  displayName: string;
  interimTranscript: string;
  ttsMode: "idle" | "elevenlabs" | "browser";
  onCoreClick: () => void;
  onStopSpeaking: () => void;
  onQuickPrompt: (prompt: string) => void;
}

const QUICK_ACTIONS = [
  {
    label: "Daily Briefing",
    prompt: "Give me my daily briefing right now using your briefing tool.",
    icon: Sparkles,
  },
  {
    label: "Stocks (Live)",
    prompt: "Check the latest stock quote for NVDA and RELIANCE.NS (info only).",
    icon: TrendingUp,
  },
  {
    label: "Calendar",
    prompt: "Check my upcoming calendar events for the next 7 days.",
    icon: Calendar,
  },
  {
    label: "YouTube",
    prompt: "Check my YouTube channel stats and latest videos.",
    icon: Video,
  },
];

export const ChatWindow: React.FC<ChatWindowProps> = ({
  messages,
  isLoading,
  activeProvider,
  coreState,
  displayName,
  interimTranscript,
  ttsMode,
  onCoreClick,
  onStopSpeaking,
  onQuickPrompt,
}) => {
  const bottomRef = useRef<HTMLDivElement>(null);
  const [actionStatus, setActionStatus] = useState<Record<string, string>>({});
  const [generatedVideos, setGeneratedVideos] = useState<Record<string, string>>({});
  const [generatedImages, setGeneratedImages] = useState<Record<string, { url: string; mime?: string }>>({});

  const handleRunAction = async (key: string, act: ChatActionItem) => {
    setActionStatus((prev) => ({
      ...prev,
      [key]:
        act.type === "install_app"
          ? "Installing via WinGet..."
          : act.type === "generate_video" || act.type === "video_studio"
          ? "Rendering AI video..."
          : act.type === "send_email"
          ? "Sending email..."
          : "Running...",
    }));
    const res = await executeClientAction(act);
    if (res.videoUrl) {
      setGeneratedVideos((prev) => ({ ...prev, [key]: res.videoUrl! }));
    }
    if (res.imageBlobUrl) {
      setGeneratedImages((prev) => ({
        ...prev,
        [key]: { url: res.imageBlobUrl!, mime: res.imageMime },
      }));
    }
    setActionStatus((prev) => ({
      ...prev,
      [key]: res.detail || (res.ok ? "Done" : "Desktop .exe required"),
    }));
  };

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading, interimTranscript]);

  const ownerLabel = displayName.trim() || "Sir";

  return (
    <div className="flex-1 overflow-y-auto px-3 sm:px-6 py-4 sm:py-6 space-y-5 font-sans">
      {/* Hero Core HUD (Empty State) */}
      {messages.length === 0 && (
        <div className="flex flex-col items-center justify-center min-h-full text-center space-y-3 sm:space-y-3.5 max-w-2xl mx-auto py-1">
          <UltronCore state={coreState} size="hero" onClick={onCoreClick} />

          {interimTranscript && (
            <div className="px-4 py-1.5 rounded-full border border-red-500/40 bg-red-950/35 text-red-200 text-xs font-mono max-w-md truncate">
              &ldquo;{interimTranscript}&rdquo;
            </div>
          )}

          <div className="space-y-1">
            <h2 className="text-xl sm:text-2xl font-mono font-bold text-slate-100 tracking-[0.2em]">
              ULTRON <span className="text-red-500">AI</span>
            </h2>
            <p className="text-[10px] sm:text-[11px] font-mono text-red-300/75 uppercase tracking-[0.25em]">
              Voice • Brain • Memory • Tools
            </p>
          </div>

          <div className="px-4 py-2.5 rounded-2xl border border-red-900/45 bg-[#120608]/80 text-slate-200 text-xs sm:text-sm leading-relaxed shadow-[0_0_25px_rgba(127,29,29,0.25)] max-w-lg">
            &ldquo;Online and standing by, {ownerLabel}. Tap the core to speak, toggle{" "}
            <span className="text-red-400 font-mono">Hey Ultron</span> in Settings, or type below.&rdquo;
          </div>

          {/* Quick Action Pills */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 w-full max-w-xl">
            {QUICK_ACTIONS.map((action) => {
              const Icon = action.icon;
              return (
                <button
                  key={action.label}
                  type="button"
                  onClick={() => onQuickPrompt(action.prompt)}
                  className="flex flex-col items-center justify-center gap-1 px-3 py-2 rounded-xl border border-red-950/80 bg-[#120608]/70 hover:border-red-500/45 hover:bg-red-950/35 text-slate-300 hover:text-red-100 transition text-[11px] font-mono"
                >
                  <Icon className="w-4 h-4 text-red-400" />
                  <span className="truncate w-full text-center">{action.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Compact Sticky Mini-Core When Chat Is Active */}
      {messages.length > 0 && (
        <div className="sticky top-0 z-20 flex items-center justify-between gap-3 px-3 py-2 rounded-2xl border border-red-950/70 bg-[#0b0305]/90 backdrop-blur-md shadow-[0_8px_24px_rgba(0,0,0,0.45)]">
          <div className="flex items-center gap-3 min-w-0">
            <UltronCore state={coreState} size="compact" onClick={onCoreClick} />
            <div className="min-w-0">
              <div className="text-[11px] font-mono font-semibold text-red-300 tracking-wider uppercase truncate">
                {coreState === "listening"
                  ? "Listening..."
                  : coreState === "speaking"
                  ? `Speaking (${ttsMode === "elevenlabs" ? "ElevenLabs" : "Browser Voice"})`
                  : coreState === "thinking"
                  ? `Thinking (${activeProvider})...`
                  : coreState === "wake_armed"
                  ? 'Wake Word Armed: "Hey Ultron"'
                  : "Tap Core to Speak"}
              </div>
              {interimTranscript && (
                <div className="text-xs text-slate-300 truncate">
                  &ldquo;{interimTranscript}&rdquo;
                </div>
              )}
            </div>
          </div>

          {coreState === "speaking" && (
            <button
              type="button"
              onClick={onStopSpeaking}
              className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-red-500/40 bg-red-950/50 hover:bg-red-900/60 text-red-200 text-[10px] font-mono flex-shrink-0 transition"
            >
              <Volume2 className="w-3.5 h-3.5" />
              <span>Mute</span>
            </button>
          )}
        </div>
      )}

      {/* Messages Thread */}
      {messages.map((msg) => {
        const isUser = msg.sender === "user";
        return (
          <div
            key={msg.id}
            className={`flex items-start space-x-2.5 sm:space-x-3.5 ${
              isUser ? "flex-row-reverse space-x-reverse" : "flex-row"
            }`}
          >
            {/* Avatar */}
            <div
              className={`flex-shrink-0 w-8 h-8 rounded-xl flex items-center justify-center border shadow-sm ${
                isUser
                  ? "bg-zinc-900 border-zinc-700 text-slate-200"
                  : "bg-red-950/70 border-red-500/45 text-red-300 shadow-[0_0_14px_rgba(220,38,38,0.22)]"
              }`}
            >
              {isUser ? (
                <User className="w-4 h-4" />
              ) : (
                <span className="w-3 h-3 rounded-full bg-gradient-to-br from-red-100 via-red-400 to-red-700 shadow-[0_0_8px_rgba(248,113,113,0.9)]" />
              )}
            </div>

            {/* Bubble Container */}
            <div
              className={`max-w-[85%] sm:max-w-[78%] rounded-2xl px-3.5 sm:px-4 py-2.5 sm:py-3 border text-sm ${
                isUser
                  ? "bg-zinc-900/85 border-zinc-700/80 text-slate-100"
                  : "bg-[#120608]/90 border-red-900/50 text-slate-100 shadow-[0_4px_20px_rgba(0,0,0,0.4)] backdrop-blur-sm"
              }`}
            >
              <div className="flex flex-wrap items-center gap-1.5 mb-1.5 text-[10px] font-mono">
                <span className={`font-semibold ${isUser ? "text-slate-300" : "text-red-400"}`}>
                  {isUser ? ownerLabel : "ULTRON"}
                </span>

                {!isUser && msg.provider_used && (
                  <span className="px-1.5 py-0.5 rounded bg-red-950/70 border border-red-500/25 text-red-300 uppercase">
                    {msg.provider_used}
                  </span>
                )}

                {!isUser && msg.model_used && (
                  <span className="px-1.5 py-0.5 rounded bg-black/50 text-slate-400">
                    {msg.model_used}
                  </span>
                )}

                {!isUser &&
                  msg.tools_used &&
                  msg.tools_used.length > 0 &&
                  msg.tools_used.map((toolName, i) => (
                    <span
                      key={`${toolName}-${i}`}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-950/50 border border-amber-500/30 text-amber-300"
                    >
                      <Wrench className="w-2.5 h-2.5" />
                      {toolName}
                    </span>
                  ))}
              </div>

              <div className="whitespace-pre-wrap leading-relaxed text-[13px] sm:text-sm">
                {msg.content}
              </div>

              {!isUser && msg.actions && msg.actions.length > 0 && (
                <div className="flex flex-col gap-2 mt-2.5 pt-2 border-t border-red-950/50">
                  {msg.actions.map((act, idx) => {
                    if (act.type === "show_image" && (act.image_blob_url || act.url)) {
                      const localImg = generatedImages[`${msg.id}-${idx}`];
                      const isPollinationsPending =
                        Boolean(act.url?.includes("image.pollinations.ai")) &&
                        !act.image_blob_url &&
                        !localImg &&
                        !act.status_text;
                      if (isPollinationsPending) {
                        return (
                          <div
                            key={`${msg.id}-img-${idx}`}
                            className="rounded-xl border border-red-900/40 bg-black/50 px-4 py-8 text-center text-xs font-mono text-red-300/80 animate-pulse"
                          >
                            Rendering AI visual...
                          </div>
                        );
                      }
                      const displaySrc = localImg?.url || act.image_blob_url || act.url!;
                      const mime = localImg?.mime || act.image_mime || "";
                      const dlName = mime.includes("svg")
                        ? "ultron-visual.svg"
                        : mime.includes("png")
                        ? "ultron-visual.png"
                        : "ultron-image.jpg";
                      return (
                        <div key={`${msg.id}-img-${idx}`} className="space-y-1.5">
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={displaySrc}
                            alt={act.prompt || act.label}
                            className="rounded-xl max-h-72 w-auto border border-red-900/50 bg-black/50 object-contain"
                          />
                          <a
                            href={displaySrc}
                            download={localImg?.url || act.image_blob_url ? dlName : undefined}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-red-500/40 bg-red-950/60 hover:bg-red-900/70 text-red-100 text-[11px] font-mono transition"
                          >
                            <ImageIcon className="w-3.5 h-3.5 text-red-400" />
                            <span>{localImg?.url || act.image_blob_url ? "Save Image" : act.label || "Open Full Image"}</span>
                          </a>
                        </div>
                      );
                    }
                    const vidUrl = act.video_url || generatedVideos[`${msg.id}-${idx}`];
                    if ((act.type === "generate_video" || act.type === "video_studio") && vidUrl) {
                      return (
                        <div key={`${msg.id}-vid-${idx}`} className="space-y-1.5">
                          <video
                            src={vidUrl}
                            controls
                            className="rounded-xl max-h-72 w-auto border border-red-900/50 bg-black"
                          />
                          <a
                            href={vidUrl}
                            download={act.type === "video_studio" ? "ultron-video.webm" : "ultron-video.mp4"}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-red-500/40 bg-red-950/60 hover:bg-red-900/70 text-red-100 text-[11px] font-mono transition"
                          >
                            <Download className="w-3.5 h-3.5 text-red-400" />
                            <span>Download Video</span>
                          </a>
                        </div>
                      );
                    }
                    return null;
                  })}
                  <div className="flex flex-wrap gap-2">
                    {msg.actions.map((act, idx) => {
                      if (act.type === "show_image") return null;
                      const actionKey = `${msg.id}-${idx}`;
                      const isConfirm = Boolean(act.requires_confirmation);
                      return (
                        <button
                          key={actionKey}
                          type="button"
                          onClick={() => void handleRunAction(actionKey, act)}
                          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-mono transition ${
                            isConfirm
                              ? "border-amber-500/50 bg-amber-950/60 hover:bg-amber-900/70 text-amber-100"
                              : "border-red-500/40 bg-red-950/60 hover:bg-red-900/70 text-red-100"
                          }`}
                        >
                          {act.type === "open_url" ? (
                            <ExternalLink className="w-3.5 h-3.5 text-red-400" />
                          ) : act.type === "media_control" ? (
                            <Play className="w-3.5 h-3.5 text-red-400" />
                          ) : act.type === "install_app" ||
                            act.type === "send_email" ||
                            (act.type === "system_action" && isConfirm) ? (
                            act.type === "send_email" ? (
                              <Mail className="w-3.5 h-3.5 text-amber-400" />
                            ) : (
                              <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
                            )
                          ) : act.type === "store_search" ? (
                            <Download className="w-3.5 h-3.5 text-amber-400" />
                          ) : act.type === "create_file" ? (
                            <FileSpreadsheet className="w-3.5 h-3.5 text-red-400" />
                          ) : act.type === "save_memory" ? (
                            <Bookmark className="w-3.5 h-3.5 text-red-400" />
                          ) : act.type === "add_task" || act.type === "complete_task" ? (
                            <CheckSquare className="w-3.5 h-3.5 text-red-400" />
                          ) : act.type === "system_action" ? (
                            <Cpu className="w-3.5 h-3.5 text-red-400" />
                          ) : act.type === "generate_video" || act.type === "video_studio" ? (
                            <Film className="w-3.5 h-3.5 text-red-400" />
                          ) : (
                            <AppWindow className="w-3.5 h-3.5 text-red-400" />
                          )}
                          <span>{act.label}</span>
                        </button>
                      );
                    })}
                  </div>
                  {(msg.actions.some((a) => Boolean(a.status_text)) ||
                    msg.actions.some((_, idx) => Boolean(actionStatus[`${msg.id}-${idx}`]))) && (
                    <div className="text-[11px] font-mono text-slate-300">
                      {msg.actions
                        .map((a, idx) => actionStatus[`${msg.id}-${idx}`] || a.status_text)
                        .filter(Boolean)
                        .join(" • ")}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        );
      })}

      {/* Loading Indicator */}
      {isLoading && (
        <div className="flex items-start space-x-3">
          <div className="w-8 h-8 rounded-xl bg-red-950/70 border border-red-500/45 flex items-center justify-center">
            <span className="w-3 h-3 rounded-full bg-red-400 animate-ping" />
          </div>
          <div className="p-3 rounded-2xl border border-red-900/50 bg-[#120608]/80 text-xs font-mono text-red-300/90 flex items-center space-x-2">
            <span className="w-2 h-2 rounded-full bg-red-500 animate-ping" />
            <span>Processing through {activeProvider}...</span>
          </div>
        </div>
      )}

      <div ref={bottomRef} />
    </div>
  );
};
