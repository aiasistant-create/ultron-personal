/**
 * Free Client-Side AI Video Studio Renderer.
 * Combines AI scene visuals (direct keyless / backend-proxied / Gemini AI SVG / procedural canvas fallback)
 * with Canvas 2D Ken Burns zoom/pan, crossfades, and subtitle captions into a playable .webm clip.
 */

import { requestGeneratedImageBlob, tryDirectImageFetch } from "@/lib/api";

async function loadBlobImage(blob: Blob): Promise<HTMLImageElement> {
  const objUrl = URL.createObjectURL(blob);
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(objUrl);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(objUrl);
      reject(new Error("Failed decoding generated scene image."));
    };
    img.src = objUrl;
  });
}

async function resolveSceneImage(prompt: string, index: number): Promise<HTMLImageElement | null> {
  try {
    // Only attempt direct Pollinations for scene 0 (respects 1 req/45s free tier); others use backend Gemini SVG/proxy
    if (index === 0) {
      const encoded = encodeURIComponent(prompt.trim());
      const directUrl = `https://image.pollinations.ai/prompt/${encoded}?width=1280&height=720&nologo=true`;
      const directBlob = await tryDirectImageFetch(directUrl, 6000);
      if (directBlob) {
        return await loadBlobImage(directBlob);
      }
    }
    const proxyBlob = await requestGeneratedImageBlob(prompt, 1280, 720);
    return await loadBlobImage(proxyBlob);
  } catch {
    return null;
  }
}

function drawProceduralScene(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  sceneIdx: number,
  progress: number,
  alpha: number
): void {
  ctx.save();
  ctx.globalAlpha = alpha;
  const palettes = [
    ["#060108", "#2d0724", "#dc2626"],
    ["#030712", "#1e1b4b", "#f87171"],
    ["#090205", "#450a0a", "#ef4444"],
  ];
  const [c1, c2, c3] = palettes[sceneIdx % palettes.length];
  const bg = ctx.createLinearGradient(0, 0, w, h);
  bg.addColorStop(0, c1);
  bg.addColorStop(1, c2);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  // Moving orbital glow + starfield
  const cx = w * (0.45 + progress * 0.12);
  const cy = h * (0.42 - sceneIdx * 0.04);
  const rad = ctx.createRadialGradient(cx, cy, 12, cx, cy, 340);
  rad.addColorStop(0, "rgba(254, 202, 202, 0.9)");
  rad.addColorStop(0.35, c3);
  rad.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = rad;
  ctx.beginPath();
  ctx.arc(cx, cy, 340, 0, Math.PI * 2);
  ctx.fill();

  for (let i = 0; i < 42; i++) {
    const sx = ((i * 197 + sceneIdx * 89 + progress * 90) % w);
    const sy = ((i * 131 + sceneIdx * 53) % (h - 140)) + 20;
    ctx.fillStyle = `rgba(255,255,255,${0.35 + (i % 5) * 0.12})`;
    ctx.beginPath();
    ctx.arc(sx, sy, 1 + (i % 3) * 0.7, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

function drawCoverZoom(
  ctx: CanvasRenderingContext2D,
  img: HTMLImageElement,
  w: number,
  h: number,
  zoom: number,
  alpha: number
): void {
  ctx.save();
  ctx.globalAlpha = alpha;
  const srcW = Math.max(1, img.naturalWidth || img.width || w);
  const srcH = Math.max(1, img.naturalHeight || img.height || h);
  const imgRatio = srcW / srcH;
  const canvasRatio = w / h;
  let baseW = w;
  let baseH = h;
  if (imgRatio > canvasRatio) {
    baseH = h;
    baseW = h * imgRatio;
  } else {
    baseW = w;
    baseH = w / Math.max(0.1, imgRatio);
  }
  const drawW = baseW * zoom;
  const drawH = baseH * zoom;
  const dx = (w - drawW) / 2;
  const dy = (h - drawH) / 2;
  ctx.drawImage(img, dx, dy, drawW, drawH);
  ctx.restore();
}

export async function renderAiVideoWebm(
  scenePrompts: string[],
  sceneCaptions: string[],
  durationSeconds: number = 6
): Promise<string> {
  if (typeof document === "undefined" || typeof MediaRecorder === "undefined") {
    throw new Error("Video recording is not supported in this environment.");
  }

  const prompts = scenePrompts.slice(0, 3);
  const images = await Promise.all(prompts.map((p, idx) => resolveSceneImage(p, idx)));

  const canvas = document.createElement("canvas");
  canvas.width = 1280;
  canvas.height = 720;
  const ctx = canvas.getContext("2d");
  if (!ctx || typeof canvas.captureStream !== "function") {
    throw new Error("HTML5 Canvas captureStream is unavailable on this browser.");
  }

  const mimeType = MediaRecorder.isTypeSupported("video/webm;codecs=vp9")
    ? "video/webm;codecs=vp9"
    : MediaRecorder.isTypeSupported("video/webm;codecs=vp8")
    ? "video/webm;codecs=vp8"
    : "video/webm";

  const stream = canvas.captureStream(25);
  const recorder = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 2_500_000 });
  const chunks: Blob[] = [];
  recorder.ondataavailable = (ev) => {
    if (ev.data && ev.data.size > 0) chunks.push(ev.data);
  };

  const totalMs = Math.max(3000, Math.min(15000, durationSeconds * 1000));
  const sceneCount = Math.max(1, images.length);
  const sceneMs = totalMs / sceneCount;

  const donePromise = new Promise<string>((resolve) => {
    recorder.onstop = () => {
      const videoBlob = new Blob(chunks, { type: recorder.mimeType || "video/webm" });
      resolve(URL.createObjectURL(videoBlob));
    };
  });

  recorder.start(200);
  const startTs = performance.now();

  await new Promise<void>((resolve) => {
    const timer = window.setInterval(() => {
      const elapsed = performance.now() - startTs;
      const progress = Math.min(1, elapsed / totalMs);
      const sceneFloat = Math.min(sceneCount - 0.0001, elapsed / sceneMs);
      const idx = Math.floor(sceneFloat);
      const localProgress = sceneFloat - idx;

      ctx.fillStyle = "#080203";
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const zoom = 1.0 + localProgress * 0.1;
      const currImg = images[idx];
      if (currImg) {
        drawCoverZoom(ctx, currImg, canvas.width, canvas.height, zoom, 1.0);
      } else {
        drawProceduralScene(ctx, canvas.width, canvas.height, idx, localProgress, 1.0);
      }

      if (localProgress > 0.78 && idx + 1 < sceneCount) {
        const fade = (localProgress - 0.78) / 0.22;
        const nextImg = images[idx + 1];
        if (nextImg) {
          drawCoverZoom(ctx, nextImg, canvas.width, canvas.height, 1.0, fade);
        } else {
          drawProceduralScene(ctx, canvas.width, canvas.height, idx + 1, 0, fade);
        }
      }

      // Dark bottom subtitle gradient + caption
      const grad = ctx.createLinearGradient(0, canvas.height - 180, 0, canvas.height);
      grad.addColorStop(0, "rgba(0,0,0,0)");
      grad.addColorStop(1, "rgba(10,2,4,0.88)");
      ctx.fillStyle = grad;
      ctx.fillRect(0, canvas.height - 180, canvas.width, 180);

      const caption = sceneCaptions[idx] || "";
      if (caption) {
        ctx.font = "bold 32px system-ui, -apple-system, sans-serif";
        ctx.textAlign = "center";
        ctx.fillStyle = "rgba(0,0,0,0.8)";
        ctx.fillText(caption, canvas.width / 2 + 2, canvas.height - 54);
        ctx.fillStyle = "#f8fafc";
        ctx.fillText(caption, canvas.width / 2, canvas.height - 56);
      }

      // Subtle ULTRON corner tag
      ctx.font = "bold 16px monospace";
      ctx.textAlign = "left";
      ctx.fillStyle = "rgba(248, 113, 113, 0.85)";
      ctx.fillText("ULTRON AI STUDIO", 28, 38);

      if (progress >= 1) {
        window.clearInterval(timer);
        resolve();
      }
    }, 40);
  });

  recorder.stop();
  return donePromise;
}
