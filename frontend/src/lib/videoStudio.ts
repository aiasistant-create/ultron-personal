/**
 * Free Client-Side AI Video Studio Renderer.
 * Combines backend-proxied AI scene images (CORS-safe Blobs) with Canvas 2D
 * Ken Burns zoom/pan, crossfades, and subtitle captions into a playable/downloadable .webm clip.
 */

import { requestGeneratedImageBlob } from "@/lib/api";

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
  const imgRatio = img.width / Math.max(1, img.height);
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
  const blobs = await Promise.all(
    prompts.map((p) => requestGeneratedImageBlob(p, 1280, 720))
  );
  const images = await Promise.all(blobs.map(loadBlobImage));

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
  const sceneCount = images.length;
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
      const sceneFloat = Math.min(sceneCount - 0.0001, (elapsed / sceneMs));
      const idx = Math.floor(sceneFloat);
      const localProgress = sceneFloat - idx;

      ctx.fillStyle = "#080203";
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const zoom = 1.0 + localProgress * 0.1;
      drawCoverZoom(ctx, images[idx], canvas.width, canvas.height, zoom, 1.0);

      if (localProgress > 0.78 && idx + 1 < sceneCount) {
        const fade = (localProgress - 0.78) / 0.22;
        drawCoverZoom(ctx, images[idx + 1], canvas.width, canvas.height, 1.0, fade);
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
