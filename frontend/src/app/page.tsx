"use client";

import React, { useState, useEffect, useCallback } from "react";
import { Header } from "@/components/Header";
import { ChatWindow } from "@/components/ChatWindow";
import { ChatInput } from "@/components/ChatInput";
import { HardwareModal } from "@/components/HardwareModal";
import { SettingsModal } from "@/components/SettingsModal";
import { CoreState } from "@/components/UltronCore";
import { useUltronVoice } from "@/hooks/useUltronVoice";
import {
  DEFAULT_ULTRON_SETTINGS,
  UltronSettings,
  loadUltronSettings,
  saveUltronSettings,
} from "@/lib/storage";
import {
  fetchHealth,
  fetchConversations,
  fetchConversationMessages,
  deleteConversation,
  executeClientAction,
  getActiveBackendUrl,
  postChatMessage,
  HealthResponse,
  ConversationSummary,
  MessageRecord,
  ProviderName,
} from "@/lib/api";
import { MessageSquarePlus, Trash2, RefreshCw, X, Cpu } from "lucide-react";

export default function UltronDashboard() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [currentConversationId, setCurrentConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageRecord[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isHardwareModalOpen, setIsHardwareModalOpen] = useState<boolean>(false);
  const [isSettingsModalOpen, setIsSettingsModalOpen] = useState<boolean>(false);
  const [isSidebarOpen, setIsSidebarOpen] = useState<boolean>(false);
  const [activeProvider, setActiveProvider] = useState<string>("ollama");
  const [settings, setSettings] = useState<UltronSettings>(DEFAULT_ULTRON_SETTINGS);
  const [inputText, setInputText] = useState<string>("");

  const loadHealth = useCallback(async () => {
    try {
      const data = await fetchHealth();
      setHealth(data);
      if (data.default_provider) {
        setActiveProvider(data.default_provider);
      }
    } catch {
      setHealth(null);
    }
  }, []);

  const loadConversations = useCallback(async () => {
    try {
      const list = await fetchConversations();
      setConversations(list);
    } catch {
      setConversations([]);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const rafId = window.requestAnimationFrame(() => {
      if (active) setSettings(loadUltronSettings());
    });
    fetchHealth()
      .then((data) => {
        if (!active) return;
        setHealth(data);
        if (data.default_provider) {
          setActiveProvider(data.default_provider);
        }
      })
      .catch(() => {
        if (active) setHealth(null);
      });
    fetchConversations()
      .then((list) => {
        if (active) setConversations(list);
      })
      .catch(() => {
        if (active) setConversations([]);
      });
    return () => {
      active = false;
      window.cancelAnimationFrame(rafId);
    };
  }, []);

  const sendMessageCore = useCallback(
    async (
      message: string,
      provider: ProviderName,
      allowCloudFallback: boolean,
      onAssistantReply?: (reply: string) => void
    ) => {
      setActiveProvider(provider);
      setIsLoading(true);

      const tempUserMsg: MessageRecord = {
        id: `temp-${Date.now()}`,
        conversation_id: currentConversationId || "",
        sender: "user",
        content: message,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, tempUserMsg]);

      try {
        const res = await postChatMessage({
          message,
          conversation_id: currentConversationId || undefined,
          provider,
          allow_cloud_fallback: allowCloudFallback,
          memory_enabled: settings.memoryEnabled,
          user_name: settings.displayName.trim() || undefined,
        });

        if (!currentConversationId) {
          setCurrentConversationId(res.conversation_id);
        }
        if (!health) {
          void loadHealth();
        }

        const msgId = `ultron-${Date.now()}`;
        const assistantMsg: MessageRecord = {
          id: msgId,
          conversation_id: res.conversation_id,
          sender: "assistant",
          content: res.message,
          provider_used: res.provider_used,
          model_used: res.model_used,
          tools_used: res.tools_used || [],
          actions: res.actions || [],
          created_at: res.timestamp,
        };

        setMessages((prev) => [...prev, assistantMsg]);
        loadConversations();
        onAssistantReply?.(res.message);
        if (res.actions && res.actions.length > 0) {
          res.actions.forEach((act, idx) => {
            // Never auto-run confirmation-gated installs/downloads without explicit click
            if (!act.requires_confirmation) {
              void executeClientAction(act).then((execRes) => {
                const feedback =
                  execRes.detail || (execRes.ok ? "Executed" : "Action could not run");
                setMessages((prev) =>
                  prev.map((m) =>
                    m.id === msgId && m.actions
                      ? {
                          ...m,
                          actions: m.actions.map((a, aIdx) =>
                            aIdx === idx
                              ? {
                                  ...a,
                                  status_text: feedback,
                                  ...(execRes.videoUrl ? { video_url: execRes.videoUrl } : {}),
                                  ...(execRes.imageBlobUrl
                                    ? {
                                        image_blob_url: execRes.imageBlobUrl,
                                        image_mime: execRes.imageMime,
                                      }
                                    : {}),
                                }
                              : a
                          ),
                        }
                      : m
                  )
                );
              });
            }
          });
        }
      } catch (err: unknown) {
        const owner = settings.displayName.trim() || "Sir";
        const errMsg = err instanceof Error ? err.message : "Backend offline";
        const isAuthError = /access passcode|X-Access-Key|401/i.test(errMsg);
        const fallbackText = isAuthError
          ? `Access locked, ${owner}. Open Settings (gear icon) → Cloud Sync Connection → paste your APP_ACCESS_KEY from backend/.env into "Personal Access Passcode" → Save Settings.`
          : `Backend unreachable, ${owner} (${errMsg}). Make sure FastAPI is running on ${
              settings.backendUrl.trim() || "http://127.0.0.1:8000"
            }.`;
        const errorMsg: MessageRecord = {
          id: `err-${Date.now()}`,
          conversation_id: currentConversationId || "",
          sender: "assistant",
          content: fallbackText,
          provider_used: isAuthError ? "auth_guard" : "connection_error",
          model_used: isAuthError ? "passcode_required" : "offline",
          created_at: new Date().toISOString(),
        };
        setMessages((prev) => [...prev, errorMsg]);
        onAssistantReply?.(fallbackText);
      } finally {
        setIsLoading(false);
      }
    },
    [currentConversationId, health, loadConversations, loadHealth, settings.backendUrl, settings.displayName, settings.memoryEnabled]
  );

  const voice = useUltronVoice({
    wakeWordEnabled: settings.wakeWordEnabled,
    voiceReplyEnabled: settings.voiceReplyEnabled,
    voiceEngine: settings.voiceEngine,
    speechLang: settings.speechLang,
    autoSendVoice: settings.autoSendVoice,
    ownerVoiceOnly: settings.ownerVoiceOnly,
    voiceSensitivity: settings.voiceSensitivity,
    ownerVoiceProfile: settings.ownerVoiceProfile,
    isBusy: isLoading,
    onFinalTranscript: (text, shouldAutoSend) => {
      if (shouldAutoSend) {
        void sendMessageCore(text, "gemini", false, (reply) => {
          void voice.speak(reply);
        });
      } else {
        setInputText((prev) => (prev ? `${prev} ${text}` : text));
      }
    },
  });

  const handleSendMessage = (
    message: string,
    provider: ProviderName,
    allowCloudFallback: boolean
  ) => {
    void sendMessageCore(message, provider, allowCloudFallback, (reply) => {
      void voice.speak(reply);
    });
  };

  const handleSaveSettings = (next: UltronSettings) => {
    setSettings(next);
    saveUltronSettings(next);
    if (next.backendUrl !== settings.backendUrl || next.accessKey !== settings.accessKey) {
      void loadHealth();
      void loadConversations();
    }
  };

  const selectConversation = async (id: string) => {
    try {
      setIsLoading(true);
      setCurrentConversationId(id);
      setIsSidebarOpen(false);
      const data = await fetchConversationMessages(id);
      setMessages(data.messages);
    } catch {
      // Keep UI clean if backend is offline
    } finally {
      setIsLoading(false);
    }
  };

  const handleNewConversation = () => {
    setCurrentConversationId(null);
    setMessages([]);
    setIsSidebarOpen(false);
    voice.stopSpeaking();
  };

  const handleDeleteConversation = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (currentConversationId === id) {
        handleNewConversation();
      }
    } catch {
      // Ignore if backend unavailable
    }
  };

  const coreState: CoreState = voice.isSpeaking
    ? "speaking"
    : voice.isListening
    ? "listening"
    : isLoading
    ? "thinking"
    : voice.isWakeArmed
    ? "wake_armed"
    : "idle";

  const sidebarContent = (
    <>
      <div className="p-3 border-b border-red-950/70 flex items-center gap-2">
        <button
          type="button"
          onClick={handleNewConversation}
          className="flex-1 flex items-center justify-center space-x-2 px-3 py-2 rounded-xl bg-red-950/45 border border-red-500/35 hover:bg-red-900/45 text-red-200 transition text-xs font-mono"
        >
          <MessageSquarePlus className="w-4 h-4 text-red-400" />
          <span>New Session</span>
        </button>
        <button
          type="button"
          onClick={() => setIsSidebarOpen(false)}
          aria-label="Close sidebar"
          className="md:hidden p-2 rounded-lg text-slate-400 hover:text-white hover:bg-red-950/40"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Session List */}
      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        <div className="px-2 py-1 text-[10px] uppercase tracking-wider text-red-400/60 font-bold">
          Memory Sessions
        </div>
        {conversations.length === 0 ? (
          <div className="px-3 py-4 text-center text-slate-600 text-[11px] italic">
            No synced sessions yet
          </div>
        ) : (
          conversations.map((conv) => (
            <div
              key={conv.id}
              onClick={() => void selectConversation(conv.id)}
              className={`group flex items-center justify-between px-3 py-2 rounded-lg cursor-pointer transition ${
                currentConversationId === conv.id
                  ? "bg-red-950/65 border border-red-500/35 text-red-100"
                  : "text-slate-400 hover:bg-red-950/25 hover:text-slate-200"
              }`}
            >
              <span className="truncate pr-2 font-sans text-xs">
                {conv.title || "Session"}
              </span>
              <button
                type="button"
                onClick={(e) => void handleDeleteConversation(conv.id, e)}
                className="opacity-0 group-hover:opacity-100 p-1 hover:text-red-400 transition"
                title="Delete session"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))
        )}
      </div>

      {/* Sidebar Footer */}
      <div className="p-3 border-t border-red-950/70 bg-black/35 space-y-1.5">
        <div className="flex items-center justify-between text-[11px] text-slate-400">
          <span className="flex items-center space-x-1.5">
            <Cpu className="w-3.5 h-3.5 text-red-400" />
            <span>{settings.memoryEnabled ? "Memory: ON" : "Memory: OFF"}</span>
          </span>
          <button
            type="button"
            onClick={() => {
              void loadHealth();
              void loadConversations();
            }}
            className="p-1 hover:text-red-300 transition"
            title="Refresh backend state"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
        <div className="text-[10px] text-slate-500 truncate">
          {getActiveBackendUrl()}
        </div>
      </div>
    </>
  );

  return (
    <div className="flex flex-col h-[100dvh] ultron-backdrop text-slate-100 overflow-hidden font-sans">
      <Header
        health={health}
        onOpenHardwareModal={() => setIsHardwareModalOpen(true)}
        onOpenSettingsModal={() => setIsSettingsModalOpen(true)}
        onToggleSidebar={() => setIsSidebarOpen((prev) => !prev)}
        wakeWordActive={voice.isWakeArmed}
      />

      <div className="flex flex-1 overflow-hidden relative">
        {/* Desktop Sidebar */}
        <aside className="w-64 border-r border-red-950/70 bg-[#090305]/85 backdrop-blur-md hidden md:flex flex-col justify-between font-mono text-xs">
          {sidebarContent}
        </aside>

        {/* Mobile Drawer Sidebar */}
        {isSidebarOpen && (
          <div className="fixed inset-0 z-50 md:hidden flex">
            <div
              className="absolute inset-0 bg-black/75 backdrop-blur-sm"
              onClick={() => setIsSidebarOpen(false)}
            />
            <aside className="relative z-10 w-72 max-w-[82vw] h-full border-r border-red-900/60 bg-[#0a0305] flex flex-col justify-between font-mono text-xs shadow-[0_0_40px_rgba(0,0,0,0.85)]">
              {sidebarContent}
            </aside>
          </div>
        )}

        {/* Central ULTRON HUD */}
        <main className="flex-1 flex flex-col min-w-0 relative">
          <ChatWindow
            messages={messages}
            isLoading={isLoading}
            activeProvider={activeProvider}
            coreState={coreState}
            displayName={settings.displayName}
            interimTranscript={voice.interimTranscript}
            ttsMode={voice.ttsMode}
            onCoreClick={voice.togglePushToTalk}
            onStopSpeaking={voice.stopSpeaking}
            onQuickPrompt={(prompt) => handleSendMessage(prompt, "gemini", false)}
          />

          <ChatInput
            input={inputText}
            onInputChange={setInputText}
            onSendMessage={handleSendMessage}
            isLoading={isLoading}
            defaultProvider="gemini"
            isListening={voice.isListening}
            speechSupported={voice.speechSupported}
            voiceError={voice.voiceError}
            onToggleMic={voice.togglePushToTalk}
            onDismissVoiceError={voice.clearVoiceError}
          />
        </main>
      </div>

      <HardwareModal
        isOpen={isHardwareModalOpen}
        onClose={() => setIsHardwareModalOpen(false)}
        hardware={health?.hardware || null}
      />

      {isSettingsModalOpen && (
        <SettingsModal
          isOpen
          onClose={() => setIsSettingsModalOpen(false)}
          settings={settings}
          onSave={handleSaveSettings}
          speechSupported={voice.speechSupported}
        />
      )}
    </div>
  );
}
