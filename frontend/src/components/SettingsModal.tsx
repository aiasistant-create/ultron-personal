"use client";

import React, { useEffect, useState } from "react";
import {
  X,
  Brain,
  Mic,
  Volume2,
  ShieldCheck,
  KeyRound,
  Save,
  AlertTriangle,
  Globe,
  Plus,
  Trash2,
  ListTodo,
  Check,
  UserCheck,
} from "lucide-react";
import { SpeechLanguageMode, UltronSettings, VoiceSensitivity } from "@/lib/storage";
import { enrollOwnerVoiceProfile } from "@/lib/voiceFilter";
import {
  MemoryFact,
  TaskItem,
  fetchMemories,
  saveMemoryFact,
  deleteMemoryFact,
  fetchTasks,
  createTaskItem,
  toggleTaskItem,
  deleteTaskItem,
} from "@/lib/api";

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  settings: UltronSettings;
  onSave: (next: UltronSettings) => void;
  speechSupported: boolean;
}

const KEY_CHECKLIST = [
  { name: "GEMINI_KEY", desc: "gemini-3.5-flash-lite + tool calling", status: "Connected" },
  { name: "ELEVENLABS_KEY + VOICE_ID", desc: "Daniel deep voice (free premade tier)", status: "Connected" },
  { name: "YOUTUBE_API_KEY + CHANNEL_ID", desc: "Optional easy mode — no OAuth needed", status: "Optional" },
  { name: "GOOGLE_CALENDAR_ICAL_URL", desc: "Optional secret iCal URL — no OAuth needed", status: "Optional" },
  { name: "APP_ACCESS_KEY", desc: "Generated & saved in backend/.env", status: "Ready" },
];

export const SettingsModal: React.FC<SettingsModalProps> = ({
  isOpen,
  onClose,
  settings,
  onSave,
  speechSupported,
}) => {
  const [draft, setDraft] = useState<UltronSettings>(settings);
  const [memories, setMemories] = useState<MemoryFact[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [newMemKey, setNewMemKey] = useState("");
  const [newMemVal, setNewMemVal] = useState("");
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [syncError, setSyncError] = useState<string | null>(null);
  const [isEnrollingVoice, setIsEnrollingVoice] = useState(false);
  const [voiceEnrollMsg, setVoiceEnrollMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchMemories()
      .then((rows) => {
        if (active) setMemories(rows);
      })
      .catch(() => {
        // Ignore when backend offline or passcode not saved yet
      });
    fetchTasks()
      .then((rows) => {
        if (active) setTasks(rows);
      })
      .catch(() => {
        // Ignore when backend offline or passcode not saved yet
      });
    return () => {
      active = false;
    };
  }, []);

  if (!isOpen) return null;

  const handleAddMemory = async () => {
    if (!newMemKey.trim() || !newMemVal.trim()) return;
    setSyncError(null);
    try {
      const saved = await saveMemoryFact(newMemKey.trim(), newMemVal.trim());
      setMemories((prev) => [
        ...prev.filter((m) => m.key !== saved.key),
        saved,
      ]);
      setNewMemKey("");
      setNewMemVal("");
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : "Failed to save memory.");
    }
  };

  const handleDeleteMemory = async (key: string) => {
    setSyncError(null);
    try {
      await deleteMemoryFact(key);
      setMemories((prev) => prev.filter((m) => m.key !== key));
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : "Failed to delete memory.");
    }
  };

  const handleAddTask = async () => {
    if (!newTaskTitle.trim()) return;
    setSyncError(null);
    try {
      const created = await createTaskItem(newTaskTitle.trim());
      setTasks((prev) => [created, ...prev]);
      setNewTaskTitle("");
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : "Failed to create task.");
    }
  };

  const handleToggleTask = async (task: TaskItem) => {
    setSyncError(null);
    try {
      const updated = await toggleTaskItem(task.id, !task.done);
      setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : "Failed to update task.");
    }
  };

  const handleDeleteTask = async (taskId: string) => {
    setSyncError(null);
    try {
      await deleteTaskItem(taskId);
      setTasks((prev) => prev.filter((t) => t.id !== taskId));
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : "Failed to delete task.");
    }
  };

  const handleEnrollVoice = async () => {
    setIsEnrollingVoice(true);
    setVoiceEnrollMsg("Speak clearly for 3s: 'Hey Ultron, verify my voice'...");
    try {
      const profile = await enrollOwnerVoiceProfile(3200);
      setDraft((prev) => ({
        ...prev,
        ownerVoiceProfile: profile,
        ownerVoiceOnly: true,
      }));
      setVoiceEnrollMsg(`Voice enrolled (~${profile.pitchHz} Hz). Owner Voice Lock enabled.`);
    } catch (err) {
      setVoiceEnrollMsg(err instanceof Error ? err.message : "Voice enrollment failed.");
    } finally {
      setIsEnrollingVoice(false);
    }
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    onSave(draft);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-3 sm:p-4">
      <form
        onSubmit={handleSave}
        className="relative w-full max-w-xl bg-[#0d0406] border border-red-600/40 rounded-2xl shadow-[0_0_40px_rgba(220,38,38,0.22)] overflow-hidden"
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-red-950/70 bg-red-950/20">
          <div className="flex items-center space-x-2.5">
            <ShieldCheck className="w-5 h-5 text-red-400" />
            <h2 className="text-sm sm:text-base font-bold text-slate-100 font-mono tracking-wide">
              ULTRON Settings & Memory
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

        {/* Body */}
        <div className="p-5 space-y-5 max-h-[75vh] overflow-y-auto text-xs font-mono">
          {/* Voice Controls */}
          <section className="space-y-3">
            <h3 className="text-[11px] uppercase tracking-widest text-red-400 font-bold flex items-center gap-2">
              <Mic className="w-3.5 h-3.5" />
              <span>Voice & Wake Phrase</span>
            </h3>

            <div className="space-y-2.5 rounded-xl border border-red-950/60 bg-black/35 p-3.5">
              <label className="flex items-center justify-between cursor-pointer gap-3">
                <div>
                  <span className="text-slate-100 block">Voice Reply (TTS)</span>
                  <span className="text-[10px] text-slate-500">
                    Choose original System Default voice or ElevenLabs cloud voice.
                  </span>
                </div>
                <input
                  type="checkbox"
                  checked={draft.voiceReplyEnabled}
                  onChange={(e) =>
                    setDraft({ ...draft, voiceReplyEnabled: e.target.checked })
                  }
                  className="w-4 h-4 accent-red-600 cursor-pointer"
                />
              </label>

              {draft.voiceReplyEnabled && (
                <div className="flex items-center justify-between gap-3 pt-2 border-t border-red-950/40">
                  <div>
                    <span className="text-slate-100 block">Voice Engine</span>
                    <span className="text-[10px] text-slate-500">
                      System Default = original deep voice (free &amp; instant).
                    </span>
                  </div>
                  <select
                    value={draft.voiceEngine}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        voiceEngine: e.target.value as "system" | "elevenlabs",
                      })
                    }
                    className="rounded-lg border border-red-900/60 bg-black/70 px-2.5 py-1.5 text-[11px] text-slate-100 focus:outline-none focus:border-red-500"
                  >
                    <option value="system">System Default (Original)</option>
                    <option value="elevenlabs">ElevenLabs Cloud</option>
                  </select>
                </div>
              )}

              <div className="flex items-center justify-between gap-3 pt-2 border-t border-red-950/40">
                <div>
                  <span className="text-slate-100 block">Speech Language (English / Hindi / Marathi)</span>
                  <span className="text-[10px] text-slate-500">
                    Auto understands English, Hindi &amp; Marathi on Desktop; pick Marathi/Hindi explicitly in Browser.
                  </span>
                </div>
                <select
                  value={draft.speechLang}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      speechLang: e.target.value as SpeechLanguageMode,
                    })
                  }
                  className="rounded-lg border border-red-900/60 bg-black/70 px-2.5 py-1.5 text-[11px] text-slate-100 focus:outline-none focus:border-red-500"
                >
                  <option value="auto">Auto (EN / HI / MR)</option>
                  <option value="mr-IN">Marathi (मराठी)</option>
                  <option value="hi-IN">Hindi (हिन्दी)</option>
                  <option value="en-IN">English (India)</option>
                </select>
              </div>

              <label className="flex items-center justify-between cursor-pointer gap-3 pt-2 border-t border-red-950/40">
                <div>
                  <span className="text-slate-100 block">
                    Wake Phrase (&ldquo;Hey Ultron&rdquo;)
                  </span>
                  <span className="text-[10px] text-slate-500">
                    {speechSupported
                      ? "Say 'Hey Ultron' hands-free on Desktop or Browser (pauses while ULTRON speaks)."
                      : "Microphone capture not available on this device."}
                  </span>
                </div>
                <input
                  type="checkbox"
                  disabled={!speechSupported}
                  checked={draft.wakeWordEnabled && speechSupported}
                  onChange={(e) =>
                    setDraft({ ...draft, wakeWordEnabled: e.target.checked })
                  }
                  className="w-4 h-4 accent-red-600 cursor-pointer disabled:opacity-40"
                />
              </label>

              <label className="flex items-center justify-between cursor-pointer gap-3 pt-2 border-t border-red-950/40">
                <div>
                  <span className="text-slate-100 block flex items-center gap-1.5">
                    <Volume2 className="w-3.5 h-3.5 text-red-400" />
                    Auto-send after speaking
                  </span>
                  <span className="text-[10px] text-slate-500">
                    Send voice command immediately when you pause speaking.
                  </span>
                </div>
                <input
                  type="checkbox"
                  checked={draft.autoSendVoice}
                  onChange={(e) =>
                    setDraft({ ...draft, autoSendVoice: e.target.checked })
                  }
                  className="w-4 h-4 accent-red-600 cursor-pointer"
                />
              </label>

              {/* Owner Voice Lock & Background Noise Gate */}
              <div className="pt-2.5 border-t border-red-950/40 space-y-2.5">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <span className="text-slate-100 block flex items-center gap-1.5">
                      <UserCheck className="w-3.5 h-3.5 text-red-400" />
                      Owner Voice Lock (Sirf Meri Aawaz)
                    </span>
                    <span className="text-[10px] text-slate-500">
                      Filters background noise/TV and rejects voices outside your vocal range.
                    </span>
                  </div>
                  <input
                    type="checkbox"
                    checked={draft.ownerVoiceOnly}
                    onChange={(e) =>
                      setDraft({ ...draft, ownerVoiceOnly: e.target.checked })
                    }
                    className="w-4 h-4 accent-red-600 cursor-pointer"
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={isEnrollingVoice}
                      onClick={() => void handleEnrollVoice()}
                      className="px-2.5 py-1.5 rounded-lg bg-red-900/60 hover:bg-red-700/70 border border-red-500/40 text-red-100 text-[11px] disabled:opacity-50 transition"
                    >
                      {isEnrollingVoice
                        ? "Recording 3s..."
                        : draft.ownerVoiceProfile
                        ? `Re-Enroll Voice (${draft.ownerVoiceProfile.pitchHz} Hz)`
                        : "Enroll My Voice (3s)"}
                    </button>
                    {draft.ownerVoiceProfile && (
                      <button
                        type="button"
                        onClick={() => {
                          setDraft({ ...draft, ownerVoiceProfile: null, ownerVoiceOnly: false });
                          setVoiceEnrollMsg("Voice profile cleared.");
                        }}
                        className="px-2 py-1.5 rounded-lg border border-red-950 text-slate-400 hover:text-red-300 text-[10px]"
                      >
                        Clear
                      </button>
                    )}
                  </div>

                  <select
                    value={draft.voiceSensitivity}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        voiceSensitivity: e.target.value as VoiceSensitivity,
                      })
                    }
                    className="rounded-lg border border-red-900/60 bg-black/70 px-2.5 py-1 text-[11px] text-slate-100 focus:outline-none focus:border-red-500"
                    title="Background Noise Suppression Level"
                  >
                    <option value="normal">Noise Gate: Normal</option>
                    <option value="strict">Noise Gate: Strict (Close-Mic)</option>
                  </select>
                </div>

                {voiceEnrollMsg && (
                  <div className="text-[10px] text-amber-300 bg-amber-950/25 border border-amber-500/30 rounded-lg px-2.5 py-1.5">
                    {voiceEnrollMsg}
                  </div>
                )}
              </div>
            </div>
          </section>

          {/* Long-Term Memory */}
          <section className="space-y-3">
            <h3 className="text-[11px] uppercase tracking-widest text-red-400 font-bold flex items-center gap-2">
              <Brain className="w-3.5 h-3.5" />
              <span>Long-Term Memory</span>
            </h3>

            <div className="space-y-3 rounded-xl border border-red-950/60 bg-black/35 p-3.5">
              <label className="flex items-center justify-between cursor-pointer gap-3">
                <div>
                  <span className="text-slate-100 block">Memory ON</span>
                  <span className="text-[10px] text-slate-500">
                    Saved locally now; syncs to Cloud DB in Step 2.
                  </span>
                </div>
                <input
                  type="checkbox"
                  checked={draft.memoryEnabled}
                  onChange={(e) =>
                    setDraft({ ...draft, memoryEnabled: e.target.checked })
                  }
                  className="w-4 h-4 accent-red-600 cursor-pointer"
                />
              </label>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">
                    Your Name / Title
                  </label>
                  <input
                    type="text"
                    value={draft.displayName}
                    onChange={(e) =>
                      setDraft({ ...draft, displayName: e.target.value })
                    }
                    placeholder="Akshay / Sir"
                    className="w-full rounded-lg bg-[#14070a] border border-red-950 px-3 py-2 text-slate-100 placeholder-slate-600 focus:outline-none focus:border-red-500/60 font-sans text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">
                    Niche / Focus
                  </label>
                  <input
                    type="text"
                    value={draft.niche}
                    onChange={(e) =>
                      setDraft({ ...draft, niche: e.target.value })
                    }
                    placeholder="Tech, AI, YouTube..."
                    className="w-full rounded-lg bg-[#14070a] border border-red-950 px-3 py-2 text-slate-100 placeholder-slate-600 focus:outline-none focus:border-red-500/60 font-sans text-xs"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[10px] text-slate-400 mb-1">
                  Preferences / Facts (no passwords or keys)
                </label>
                <textarea
                  rows={2}
                  value={draft.preferences}
                  onChange={(e) =>
                    setDraft({ ...draft, preferences: e.target.value })
                  }
                  placeholder="Example: Short answers in Hinglish, remind me about meetings..."
                  className="w-full rounded-lg bg-[#14070a] border border-red-950 px-3 py-2 text-slate-100 placeholder-slate-600 focus:outline-none focus:border-red-500/60 font-sans text-xs resize-none"
                />
              </div>

              <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-950/20 px-3 py-2 text-[10px] text-amber-300">
                <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0 mt-0.5" />
                <span>
                  Sensitive data (API keys, passwords, OAuth secrets) memory mein kabhi mat rakho.
                </span>
              </div>

              {syncError && (
                <div className="rounded-lg border border-red-500/40 bg-red-950/40 px-3 py-1.5 text-[10px] text-red-200">
                  {syncError}
                </div>
              )}

              {/* Synced Memory Facts CRUD */}
              <div className="pt-2 border-t border-red-950/50 space-y-2">
                <span className="text-[10px] text-slate-400 uppercase tracking-wider block">
                  Synced DB Memory Facts ({memories.length})
                </span>
                <div className="grid grid-cols-1 sm:grid-cols-[1fr_1.4fr_auto] gap-1.5">
                  <input
                    type="text"
                    value={newMemKey}
                    onChange={(e) => setNewMemKey(e.target.value)}
                    placeholder="Key (e.g. language)"
                    className="rounded-lg bg-[#14070a] border border-red-950 px-2.5 py-1.5 text-slate-100 placeholder-slate-600 focus:outline-none focus:border-red-500/60 font-sans text-xs"
                  />
                  <input
                    type="text"
                    value={newMemVal}
                    onChange={(e) => setNewMemVal(e.target.value)}
                    placeholder="Value (e.g. Hinglish)"
                    className="rounded-lg bg-[#14070a] border border-red-950 px-2.5 py-1.5 text-slate-100 placeholder-slate-600 focus:outline-none focus:border-red-500/60 font-sans text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => void handleAddMemory()}
                    className="px-2.5 py-1.5 rounded-lg bg-red-900/60 hover:bg-red-700/70 border border-red-500/35 text-red-100 flex items-center justify-center"
                    title="Add memory fact"
                  >
                    <Plus className="w-3.5 h-3.5" />
                  </button>
                </div>
                {memories.length > 0 && (
                  <div className="space-y-1 max-h-28 overflow-y-auto">
                    {memories.map((mem) => (
                      <div
                        key={mem.key}
                        className="flex items-center justify-between gap-2 px-2.5 py-1 rounded-lg bg-black/45 border border-red-950/40 text-[11px]"
                      >
                        <span className="truncate font-sans">
                          <strong className="text-red-300 font-mono">{mem.key}:</strong>{" "}
                          <span className="text-slate-200">{mem.value}</span>
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleDeleteMemory(mem.key)}
                          className="text-slate-500 hover:text-red-400 flex-shrink-0"
                          title="Delete fact"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </section>

          {/* Personal Tasks (used by Daily Briefing Tool) */}
          <section className="space-y-3">
            <h3 className="text-[11px] uppercase tracking-widest text-red-400 font-bold flex items-center gap-2">
              <ListTodo className="w-3.5 h-3.5" />
              <span>Personal Tasks (Daily Briefing)</span>
            </h3>
            <div className="space-y-2.5 rounded-xl border border-red-950/60 bg-black/35 p-3.5">
              <div className="flex gap-1.5">
                <input
                  type="text"
                  value={newTaskTitle}
                  onChange={(e) => setNewTaskTitle(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      void handleAddTask();
                    }
                  }}
                  placeholder="Add task (e.g. Record YouTube video)..."
                  className="flex-1 rounded-lg bg-[#14070a] border border-red-950 px-2.5 py-1.5 text-slate-100 placeholder-slate-600 focus:outline-none focus:border-red-500/60 font-sans text-xs"
                />
                <button
                  type="button"
                  onClick={() => void handleAddTask()}
                  className="px-2.5 py-1.5 rounded-lg bg-red-900/60 hover:bg-red-700/70 border border-red-500/35 text-red-100 flex items-center justify-center"
                  title="Add task"
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
              </div>
              {tasks.length === 0 ? (
                <div className="text-[10px] text-slate-500 italic">
                  No tasks saved yet. ULTRON reads these in Daily Briefing.
                </div>
              ) : (
                <div className="space-y-1 max-h-32 overflow-y-auto">
                  {tasks.map((task) => (
                    <div
                      key={task.id}
                      className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-black/45 border border-red-950/40 text-[11px]"
                    >
                      <button
                        type="button"
                        onClick={() => void handleToggleTask(task)}
                        className="flex items-center gap-2 min-w-0 text-left flex-1"
                      >
                        <span
                          className={`w-4 h-4 rounded border flex items-center justify-center flex-shrink-0 ${
                            task.done
                              ? "bg-emerald-600 border-emerald-400 text-white"
                              : "border-red-800 bg-black/50"
                          }`}
                        >
                          {task.done && <Check className="w-2.5 h-2.5" />}
                        </span>
                        <span
                          className={`truncate font-sans ${
                            task.done ? "line-through text-slate-500" : "text-slate-200"
                          }`}
                        >
                          {task.title}
                        </span>
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDeleteTask(task.id)}
                        className="text-slate-500 hover:text-red-400 flex-shrink-0"
                        title="Delete task"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          {/* Cloud Backend Connection */}
          <section className="space-y-3">
            <h3 className="text-[11px] uppercase tracking-widest text-red-400 font-bold flex items-center gap-2">
              <Globe className="w-3.5 h-3.5" />
              <span>Cloud Sync Connection (Option B)</span>
            </h3>

            <div className="space-y-3 rounded-xl border border-red-950/60 bg-black/35 p-3.5">
              <div>
                <label className="block text-[10px] text-slate-400 mb-1">
                  Backend URL (leave blank for local 127.0.0.1:8000)
                </label>
                <input
                  type="url"
                  name="ultron-backend-url"
                  autoComplete="off"
                  value={draft.backendUrl}
                  onChange={(e) =>
                    setDraft({ ...draft, backendUrl: e.target.value })
                  }
                  placeholder="https://your-ultron-api.onrender.com"
                  className="w-full rounded-lg bg-[#14070a] border border-red-950 px-3 py-2 text-slate-100 placeholder-slate-600 focus:outline-none focus:border-red-500/60 font-mono text-xs"
                />
              </div>
              <div>
                <label className="block text-[10px] text-slate-400 mb-1">
                  Personal Access Passcode (for Step 2 cloud lock)
                </label>
                <input
                  type="password"
                  name="ultron-access-key"
                  autoComplete="new-password"
                  value={draft.accessKey}
                  onChange={(e) =>
                    setDraft({ ...draft, accessKey: e.target.value })
                  }
                  placeholder="Optional until cloud deploy"
                  className="w-full rounded-lg bg-[#14070a] border border-red-950 px-3 py-2 text-slate-100 placeholder-slate-600 focus:outline-none focus:border-red-500/60 font-mono text-xs"
                />
              </div>
            </div>
          </section>

          {/* Backend API Keys Readiness Checklist */}
          <section className="space-y-2.5">
            <h3 className="text-[11px] uppercase tracking-widest text-red-400 font-bold flex items-center gap-2">
              <KeyRound className="w-3.5 h-3.5" />
              <span>Server-Side Keys Checklist (Never stored in browser)</span>
            </h3>
            <div className="space-y-1.5 rounded-xl border border-red-950/60 bg-black/35 p-3">
              {KEY_CHECKLIST.map((item) => (
                <div
                  key={item.name}
                  className="flex items-center justify-between gap-2 py-1 border-b last:border-b-0 border-red-950/30"
                >
                  <div>
                    <span className="text-slate-200 font-semibold block text-[11px]">
                      {item.name}
                    </span>
                    <span className="text-[10px] text-slate-500">{item.desc}</span>
                  </div>
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full border flex-shrink-0 ${
                      item.status === "Connected" || item.status === "Ready"
                        ? "border-emerald-500/40 bg-emerald-950/35 text-emerald-300"
                        : item.status === "Permission Needed"
                        ? "border-amber-500/40 bg-amber-950/35 text-amber-300"
                        : "border-red-500/30 bg-red-950/40 text-red-300"
                    }`}
                  >
                    {item.status}
                  </span>
                </div>
              ))}
            </div>
          </section>
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-red-950/70 bg-red-950/15 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg border border-red-950 text-slate-300 hover:bg-red-950/40 text-xs font-mono transition"
          >
            Cancel
          </button>
          <button
            type="submit"
            className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-red-600 hover:bg-red-500 text-white font-mono font-semibold text-xs transition shadow-[0_0_16px_rgba(220,38,38,0.35)]"
          >
            <Save className="w-3.5 h-3.5" />
            <span>Save Settings</span>
          </button>
        </div>
      </form>
    </div>
  );
};
