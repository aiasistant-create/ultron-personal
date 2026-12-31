/**
 * ULTRON / AMBROSE Frontend API Client.
 * Supports local FastAPI (127.0.0.1:8000) and future Cloud Backend URL
 * via NEXT_PUBLIC_API_URL or Settings override.
 * Never stores or transmits third-party AI API keys from the browser.
 */

import { loadUltronSettings } from "@/lib/storage";
import { renderAiVideoWebm } from "@/lib/videoStudio";

const DEFAULT_API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export function getActiveBackendUrl(): string {
  const settings = loadUltronSettings();
  return (settings.backendUrl.trim() || DEFAULT_API_BASE).replace(/\/+$/, "");
}

function getClientConfig(): { baseUrl: string; headers: Record<string, string> } {
  const settings = loadUltronSettings();
  const baseUrl = getActiveBackendUrl();
  const headers: Record<string, string> = {};
  if (settings.accessKey.trim()) {
    headers["X-Access-Key"] = settings.accessKey.trim();
  }
  return { baseUrl, headers };
}

export interface ProviderStatus {
  provider: string;
  is_available: boolean;
  is_configured: boolean;
  active_model?: string;
  available_models: string[];
  latency_ms?: number;
  error_detail?: string;
}

export interface RecommendedModel {
  name: string;
  parameters: string;
  vram_required_mb: number;
  description: string;
  fits_vram: boolean;
}

export interface HardwareInfo {
  gpu_name?: string;
  vram_total_mb?: number;
  vram_free_mb?: number;
  driver_version?: string;
  recommended_models: RecommendedModel[];
}

export interface HealthResponse {
  status: string;
  app_name: string;
  version: string;
  greeting: string;
  tagline: string;
  default_provider: string;
  cloud_fallback_enabled: boolean;
  providers: Record<string, ProviderStatus>;
  hardware: HardwareInfo;
}

export type ProviderName = "ollama" | "openai" | "gemini";

export interface ChatRequestPayload {
  message: string;
  conversation_id?: string;
  provider?: ProviderName;
  model?: string;
  allow_cloud_fallback?: boolean;
  memory_enabled?: boolean;
  user_name?: string;
}

export interface ChatActionItem {
  type:
    | "open_url"
    | "media_control"
    | "launch_app"
    | "install_app"
    | "store_search"
    | "save_memory"
    | "add_task"
    | "complete_task"
    | "create_file"
    | "system_action"
    | "show_image"
    | "generate_video"
    | "video_studio"
    | "send_email";
  label: string;
  url?: string;
  command?: string;
  steps?: number;
  app_name?: string;
  package_key?: string;
  query?: string;
  key?: string;
  value?: string;
  title?: string;
  task_id?: string;
  filename?: string;
  content?: string;
  open_after_create?: boolean;
  sys_action?: string;
  text?: string;
  prompt?: string;
  width?: number;
  height?: number;
  duration?: number;
  scene_prompts?: string[];
  scene_captions?: string[];
  to_email?: string;
  subject?: string;
  body?: string;
  requires_confirmation?: boolean;
  status_text?: string;
  video_url?: string;
  image_blob_url?: string;
  image_mime?: string;
}

export async function openSafeExternalUrl(url: string): Promise<void> {
  if (typeof window === "undefined" || !url.startsWith("https://")) return;
  const win = window as unknown as {
    __TAURI_INTERNALS__?: {
      invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
    };
  };
  if (win.__TAURI_INTERNALS__?.invoke) {
    try {
      await win.__TAURI_INTERNALS__.invoke("plugin:opener|open_url", { url });
      return;
    } catch {
      // Fall back to standard browser tab if Tauri opener invocation fails
    }
  }
  window.open(url, "_blank", "noopener,noreferrer");
}

function triggerBrowserDownload(filename: string, content: string): void {
  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export async function requestGeneratedImageBlob(
  prompt: string,
  width: number = 1024,
  height: number = 1024
): Promise<Blob> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/media/image`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify({ prompt, width, height }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Image generation failed: HTTP ${res.status}`);
  }
  return res.blob();
}

export async function requestGeneratedVideo(
  prompt: string,
  duration: number = 4
): Promise<string> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/media/video`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify({ prompt, duration }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Video generation failed: HTTP ${res.status}`);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export async function tryDirectImageFetch(
  url: string,
  timeoutMs: number = 6500
): Promise<Blob | null> {
  if (!url.startsWith("https://")) return null;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { signal: controller.signal });
    if (!res.ok) return null;
    const ctype = res.headers.get("content-type") || "";
    if (!ctype.startsWith("image/")) return null;
    return await res.blob();
  } catch {
    return null;
  } finally {
    window.clearTimeout(timer);
  }
}

export async function executeClientAction(
  action: ChatActionItem
): Promise<{ ok: boolean; detail?: string; videoUrl?: string; imageBlobUrl?: string; imageMime?: string }> {
  if (typeof window === "undefined") return { ok: false };
  if (action.type === "open_url" && action.url) {
    await openSafeExternalUrl(action.url);
    return { ok: true, detail: `Opened ${action.label}` };
  }
  if (action.type === "show_image") {
    if (action.prompt && action.url?.includes("image.pollinations.ai")) {
      const cleanDirectUrl = action.url.replace("&enhance=true", "");
      const directBlob = await tryDirectImageFetch(cleanDirectUrl, 6500);
      if (directBlob) {
        return {
          ok: true,
          detail: "AI Image ready",
          imageBlobUrl: URL.createObjectURL(directBlob),
          imageMime: directBlob.type || "image/jpeg",
        };
      }
      try {
        const proxyBlob = await requestGeneratedImageBlob(
          action.prompt,
          action.width ?? 1024,
          action.height ?? 1024
        );
        return {
          ok: true,
          detail: "AI Visual ready",
          imageBlobUrl: URL.createObjectURL(proxyBlob),
          imageMime: proxyBlob.type || "image/svg+xml",
        };
      } catch (err: unknown) {
        return {
          ok: false,
          detail: err instanceof Error ? err.message : "Image generation unavailable.",
        };
      }
    }
    return { ok: true, detail: "Image preview ready" };
  }
  if (action.type === "video_studio" && action.scene_prompts && action.scene_prompts.length > 0) {
    try {
      const videoUrl = await renderAiVideoWebm(
        action.scene_prompts,
        action.scene_captions || [],
        action.duration ?? 6
      );
      return { ok: true, detail: "AI WebM video rendered", videoUrl };
    } catch (err: unknown) {
      return {
        ok: false,
        detail: err instanceof Error ? err.message : "Video rendering failed.",
      };
    }
  }
  if (action.type === "generate_video" && action.prompt) {
    try {
      const videoUrl = await requestGeneratedVideo(action.prompt, action.duration ?? 4);
      return { ok: true, detail: "AI video generated", videoUrl };
    } catch (err: unknown) {
      return {
        ok: false,
        detail: err instanceof Error ? err.message : "Video generation failed.",
      };
    }
  }
  if (action.type === "send_email" && action.to_email && action.subject && action.body) {
    try {
      const { baseUrl, headers } = getClientConfig();
      const res = await fetch(`${baseUrl}/api/actions/send-email`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...headers },
        body: JSON.stringify({
          to_email: action.to_email,
          subject: action.subject,
          body: action.body,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Email failed: HTTP ${res.status}`);
      }
      return { ok: true, detail: `Email sent to ${action.to_email}` };
    } catch (err: unknown) {
      return {
        ok: false,
        detail: err instanceof Error ? err.message : "Email send failed.",
      };
    }
  }

  try {
    if (action.type === "save_memory" && action.key && action.value) {
      await saveMemoryFact(action.key, action.value);
      return { ok: true, detail: `Saved memory '${action.key}'` };
    }
    if (action.type === "add_task" && action.title) {
      await createTaskItem(action.title);
      return { ok: true, detail: `Added task: ${action.title}` };
    }
    if (action.type === "complete_task" && action.task_id) {
      await toggleTaskItem(action.task_id, true);
      return { ok: true, detail: `Completed: ${action.title || "Task"}` };
    }
  } catch (err: unknown) {
    return {
      ok: false,
      detail: err instanceof Error ? err.message : "Database update failed.",
    };
  }

  const win = window as unknown as {
    __TAURI_INTERNALS__?: {
      invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
    };
  };
  const invoke = win.__TAURI_INTERNALS__?.invoke;

  if (action.type === "create_file" && action.filename && action.content) {
    if (invoke) {
      try {
        const res = await invoke("desktop_create_and_open_file", {
          filename: action.filename,
          content: action.content,
          openAfter: action.open_after_create ?? true,
        });
        return { ok: true, detail: typeof res === "string" ? res : `Saved ${action.filename}` };
      } catch (err: unknown) {
        return {
          ok: false,
          detail: typeof err === "string" ? err : err instanceof Error ? err.message : "File save failed.",
        };
      }
    }
    triggerBrowserDownload(action.filename, action.content);
    return { ok: true, detail: `Downloaded ${action.filename}` };
  }

  if (
    action.type === "system_action" &&
    action.sys_action === "copy_text" &&
    action.text &&
    !invoke
  ) {
    try {
      await navigator.clipboard.writeText(action.text);
      return { ok: true, detail: "Copied to clipboard." };
    } catch {
      return { ok: false, detail: "Clipboard permission blocked." };
    }
  }

  if (!invoke) {
    return { ok: false, detail: "Desktop .exe required for Windows system actions." };
  }

  try {
    if (action.type === "media_control" && action.command) {
      const res = await invoke("desktop_media_control", {
        command: action.command,
        steps: action.steps ?? 4,
      });
      return { ok: true, detail: typeof res === "string" ? res : undefined };
    }
    if (action.type === "launch_app" && action.app_name) {
      const res = await invoke("desktop_launch_app", {
        target: action.app_name,
      });
      return { ok: true, detail: typeof res === "string" ? res : undefined };
    }
    if (action.type === "install_app" && action.package_key) {
      const res = await invoke("desktop_install_app", {
        target: action.package_key,
      });
      return { ok: true, detail: typeof res === "string" ? res : "Installed." };
    }
    if (action.type === "store_search" && action.query) {
      const res = await invoke("desktop_store_search", {
        query: action.query,
      });
      return { ok: true, detail: typeof res === "string" ? res : "Opened Store." };
    }
    if (action.type === "system_action" && action.sys_action) {
      const res = await invoke("desktop_system_action", {
        sysAction: action.sys_action,
        text: action.text ?? null,
      });
      return { ok: true, detail: typeof res === "string" ? res : "Completed." };
    }
  } catch (err: unknown) {
    return {
      ok: false,
      detail: typeof err === "string" ? err : err instanceof Error ? err.message : "Action failed.",
    };
  }
  return { ok: false };
}

export interface ChatResponsePayload {
  conversation_id: string;
  message: string;
  provider_used: string;
  model_used: string;
  response_time_ms: number;
  tools_used?: string[];
  actions?: ChatActionItem[];
  timestamp: string;
}

export interface MemoryFact {
  key: string;
  value: string;
  updated_at?: string;
}

export interface TaskItem {
  id: string;
  title: string;
  done: boolean;
  created_at?: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface MessageRecord {
  id: string;
  conversation_id: string;
  sender: "user" | "assistant" | "system";
  content: string;
  provider_used?: string;
  model_used?: string;
  tools_used?: string[];
  actions?: ChatActionItem[];
  created_at: string;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/health`, { cache: "no-store", headers });
  if (!res.ok) {
    throw new Error(`Health check failed: HTTP ${res.status}`);
  }
  return res.json();
}

export async function fetchHardware(): Promise<HardwareInfo> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/health/hardware`, { cache: "no-store", headers });
  if (!res.ok) {
    throw new Error(`Hardware query failed: HTTP ${res.status}`);
  }
  return res.json();
}

export async function postChatMessage(payload: ChatRequestPayload): Promise<ChatResponsePayload> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || `Chat request failed: HTTP ${res.status}`);
  }
  return res.json();
}

export async function fetchConversations(): Promise<ConversationSummary[]> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/conversations`, { cache: "no-store", headers });
  if (!res.ok) {
    throw new Error(`Failed to fetch conversations: HTTP ${res.status}`);
  }
  return res.json();
}

export async function fetchConversationMessages(
  conversationId: string
): Promise<{ conversation: ConversationSummary; messages: MessageRecord[] }> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/conversations/${conversationId}`, {
    cache: "no-store",
    headers,
  });
  if (!res.ok) {
    throw new Error(`Failed to load conversation: HTTP ${res.status}`);
  }
  return res.json();
}

export async function deleteConversation(conversationId: string): Promise<void> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/conversations/${conversationId}`, {
    method: "DELETE",
    headers,
  });
  if (!res.ok) {
    throw new Error(`Failed to delete conversation: HTTP ${res.status}`);
  }
}

/**
 * Optional backend ElevenLabs TTS proxy (activated in Step 2 once ELEVENLABS_KEY is configured).
 * Returns null gracefully when backend voice endpoint is not yet available so caller can
 * fall back to browser speechSynthesis without throwing.
 */
export async function requestTtsAudio(text: string): Promise<Blob | null> {
  try {
    const { baseUrl, headers } = getClientConfig();
    const res = await fetch(`${baseUrl}/api/voice/tts`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...headers },
      body: JSON.stringify({ text }),
    });
    if (!res.ok) return null;
    const contentType = res.headers.get("content-type") || "";
    if (!contentType.startsWith("audio/")) return null;
    return await res.blob();
  } catch {
    return null;
  }
}

export async function requestSttTranscript(audioBlob: Blob): Promise<string> {
  const { baseUrl, headers } = getClientConfig();
  const arrayBuf = await audioBlob.arrayBuffer();
  const bytes = new Uint8Array(arrayBuf);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  const audioBase64 = btoa(binary);
  const res = await fetch(`${baseUrl}/api/voice/stt`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify({
      audio_base64: audioBase64,
      mime_type: audioBlob.type || "audio/webm",
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Speech transcription failed: HTTP ${res.status}`);
  }
  const data = (await res.json()) as { transcript?: string };
  return (data.transcript || "").trim();
}

export async function fetchMemories(): Promise<MemoryFact[]> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/memory`, { cache: "no-store", headers });
  if (!res.ok) throw new Error(`Memory fetch failed: HTTP ${res.status}`);
  return res.json();
}

export async function saveMemoryFact(key: string, value: string): Promise<MemoryFact> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/memory`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify({ key, value }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Memory save failed: HTTP ${res.status}`);
  }
  return res.json();
}

export async function deleteMemoryFact(key: string): Promise<void> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/memory/${encodeURIComponent(key)}`, {
    method: "DELETE",
    headers,
  });
  if (!res.ok) throw new Error(`Memory delete failed: HTTP ${res.status}`);
}

export async function fetchTasks(): Promise<TaskItem[]> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/tasks?include_done=true`, { cache: "no-store", headers });
  if (!res.ok) throw new Error(`Tasks fetch failed: HTTP ${res.status}`);
  return res.json();
}

export async function createTaskItem(title: string): Promise<TaskItem> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify({ title }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Task create failed: HTTP ${res.status}`);
  }
  return res.json();
}

export async function toggleTaskItem(taskId: string, done: boolean): Promise<TaskItem> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/tasks/${encodeURIComponent(taskId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify({ done }),
  });
  if (!res.ok) throw new Error(`Task update failed: HTTP ${res.status}`);
  return res.json();
}

export async function deleteTaskItem(taskId: string): Promise<void> {
  const { baseUrl, headers } = getClientConfig();
  const res = await fetch(`${baseUrl}/api/tasks/${encodeURIComponent(taskId)}`, {
    method: "DELETE",
    headers,
  });
  if (!res.ok) throw new Error(`Task delete failed: HTTP ${res.status}`);
}
