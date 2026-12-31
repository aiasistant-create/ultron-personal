/**
 * Web Audio Speech Isolation, Noise Gate & Owner Voice Calibration.
 * Filters ambient room hum via 110Hz-3800Hz bandpass + compressor, rejects faint
 * distant chatter via adaptive RMS gating, and checks owner pitch/timbre when enrolled.
 */

import { OwnerVoiceProfile, VoiceSensitivity } from "@/lib/storage";

export interface VoiceCaptureSummary {
  peakRms: number;
  meanVoicedRms: number;
  voicedFrames: number;
  medianPitchHz: number;
  medianCentroidHz: number;
}

export interface VoiceAnalysisPipeline {
  filteredStream: MediaStream;
  getSummary: () => VoiceCaptureSummary;
  resetStats: () => void;
  hasSpoken: () => boolean;
  isSilentFor: (ms: number) => boolean;
  getCurrentRms: () => number;
  cleanup: () => void;
}

function median(values: number[]): number {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid];
}

function computeRms(buf: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < buf.length; i++) {
    sum += buf[i] * buf[i];
  }
  return Math.sqrt(sum / Math.max(1, buf.length));
}

function estimatePitchHz(buf: Float32Array, sampleRate: number): number {
  const minLag = Math.floor(sampleRate / 340);
  const maxLag = Math.min(buf.length - 1, Math.floor(sampleRate / 75));
  if (maxLag <= minLag) return 0;

  let energy = 0;
  for (let i = 0; i < buf.length; i++) {
    energy += buf[i] * buf[i];
  }
  if (energy < 1e-5) return 0;

  let bestLag = -1;
  let bestCorr = 0;
  for (let lag = minLag; lag <= maxLag; lag++) {
    let cross = 0;
    let normA = 0;
    let normB = 0;
    const limit = buf.length - lag;
    for (let i = 0; i < limit; i++) {
      const a = buf[i];
      const b = buf[i + lag];
      cross += a * b;
      normA += a * a;
      normB += b * b;
    }
    const denom = Math.sqrt(normA * normB);
    const corr = denom > 0 ? cross / denom : 0;
    if (corr > bestCorr) {
      bestCorr = corr;
      bestLag = lag;
    }
  }
  if (bestLag <= 0 || bestCorr < 0.38) return 0;
  return sampleRate / bestLag;
}

function computeSpectralCentroid(
  freqData: Uint8Array,
  sampleRate: number,
  fftSize: number
): number {
  const binHz = sampleRate / fftSize;
  let weighted = 0;
  let total = 0;
  for (let i = 0; i < freqData.length; i++) {
    const hz = i * binHz;
    if (hz < 180 || hz > 3800) continue;
    const mag = freqData[i];
    weighted += hz * mag;
    total += mag;
  }
  return total > 0 ? weighted / total : 0;
}

export async function getFilteredMicStream(): Promise<MediaStream> {
  try {
    return await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });
  } catch {
    return navigator.mediaDevices.getUserMedia({ audio: true });
  }
}

export function createVoiceAnalysisPipeline(
  rawStream: MediaStream,
  sensitivity: VoiceSensitivity
): VoiceAnalysisPipeline {
  const AudioCtx =
    typeof window !== "undefined"
      ? window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      : undefined;

  if (!AudioCtx) {
    return {
      filteredStream: rawStream,
      getSummary: () => ({
        peakRms: 0.05,
        meanVoicedRms: 0.04,
        voicedFrames: 5,
        medianPitchHz: 0,
        medianCentroidHz: 0,
      }),
      resetStats: () => {},
      hasSpoken: () => false,
      isSilentFor: () => false,
      getCurrentRms: () => 0.05,
      cleanup: () => {
        rawStream.getTracks().forEach((t) => t.stop());
      },
    };
  }

  const ctx = new AudioCtx();
  const source = ctx.createMediaStreamSource(rawStream);

  // Voice-band isolation: attenuate fan/AC (<110Hz) & high hiss (>3800Hz)
  const highPass = ctx.createBiquadFilter();
  highPass.type = "highpass";
  highPass.frequency.value = 110;

  const lowPass = ctx.createBiquadFilter();
  lowPass.type = "lowpass";
  lowPass.frequency.value = 3800;

  const compressor = ctx.createDynamicsCompressor();
  compressor.threshold.value = -28;
  compressor.ratio.value = 3.5;

  const analyser = ctx.createAnalyser();
  analyser.fftSize = 2048;

  const dest = ctx.createMediaStreamDestination();
  source.connect(highPass);
  highPass.connect(lowPass);
  lowPass.connect(compressor);
  compressor.connect(analyser);
  compressor.connect(dest);

  const timeBuf = new Float32Array(analyser.fftSize);
  const freqBuf = new Uint8Array(analyser.frequencyBinCount);
  const frameGate = sensitivity === "strict" ? 0.02 : 0.011;

  let peakRms = 0;
  let voicedRmsSum = 0;
  let voicedFrames = 0;
  let currentRms = 0;
  let spoken = false;
  let lastSpeechAt = 0;
  let pitchSamples: number[] = [];
  let centroidSamples: number[] = [];

  const samplerId = window.setInterval(() => {
    analyser.getFloatTimeDomainData(timeBuf);
    analyser.getByteFrequencyData(freqBuf);
    const rms = computeRms(timeBuf);
    currentRms = rms;
    if (rms > peakRms) peakRms = rms;

    if (rms >= frameGate) {
      spoken = true;
      lastSpeechAt = performance.now();
      voicedFrames += 1;
      voicedRmsSum += rms;
      const pitch = estimatePitchHz(timeBuf, ctx.sampleRate);
      if (pitch >= 75 && pitch <= 340) {
        pitchSamples.push(pitch);
      }
      const centroid = computeSpectralCentroid(freqBuf, ctx.sampleRate, analyser.fftSize);
      if (centroid > 0) {
        centroidSamples.push(centroid);
      }
    }
  }, 50);

  return {
    filteredStream: dest.stream,
    getSummary: () => ({
      peakRms,
      meanVoicedRms: voicedFrames > 0 ? voicedRmsSum / voicedFrames : 0,
      voicedFrames,
      medianPitchHz: Math.round(median(pitchSamples)),
      medianCentroidHz: Math.round(median(centroidSamples)),
    }),
    resetStats: () => {
      peakRms = 0;
      voicedRmsSum = 0;
      voicedFrames = 0;
      spoken = false;
      lastSpeechAt = 0;
      pitchSamples = [];
      centroidSamples = [];
    },
    hasSpoken: () => spoken && voicedFrames >= 2,
    isSilentFor: (ms: number) => spoken && performance.now() - lastSpeechAt >= ms,
    getCurrentRms: () => currentRms,
    cleanup: () => {
      window.clearInterval(samplerId);
      try {
        source.disconnect();
        highPass.disconnect();
        lowPass.disconnect();
        compressor.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      dest.stream.getTracks().forEach((t) => t.stop());
      rawStream.getTracks().forEach((t) => t.stop());
      ctx.close().catch(() => {});
    },
  };
}

export async function enrollOwnerVoiceProfile(
  durationMs: number = 3200
): Promise<OwnerVoiceProfile> {
  const rawStream = await getFilteredMicStream();
  const pipeline = createVoiceAnalysisPipeline(rawStream, "normal");
  try {
    await new Promise<void>((resolve) => {
      window.setTimeout(resolve, durationMs);
    });
    const summary = pipeline.getSummary();
    if (summary.voicedFrames < 4 || summary.peakRms < 0.012 || summary.medianPitchHz === 0) {
      throw new Error(
        "No clear speech detected during calibration. Speak closer to the mic and try again."
      );
    }
    return {
      pitchHz: summary.medianPitchHz,
      centroidHz: summary.medianCentroidHz || 950,
      meanRms: Number(summary.meanVoicedRms.toFixed(4)),
      enrolledAt: new Date().toISOString(),
    };
  } finally {
    pipeline.cleanup();
  }
}

export function evaluateOwnerVoiceMatch(
  summary: VoiceCaptureSummary,
  profile: OwnerVoiceProfile | null,
  ownerVoiceOnly: boolean,
  sensitivity: VoiceSensitivity
): { accepted: boolean; reason?: string } {
  const baseGate = sensitivity === "strict" ? 0.022 : 0.012;
  const adaptiveGate = profile
    ? Math.max(baseGate, Math.min(0.042, profile.meanRms * (sensitivity === "strict" ? 0.45 : 0.3)))
    : baseGate;

  if (summary.voicedFrames < 2 || summary.peakRms < adaptiveGate) {
    return {
      accepted: false,
      reason: "Background noise or distant voice ignored.",
    };
  }

  if (ownerVoiceOnly && profile) {
    const pitchTol = sensitivity === "strict" ? 0.28 : 0.38;
    const centroidTol = sensitivity === "strict" ? 0.34 : 0.45;
    const pitchDiff =
      summary.medianPitchHz > 0 && profile.pitchHz > 0
        ? Math.abs(summary.medianPitchHz - profile.pitchHz) / profile.pitchHz
        : 0;
    const centroidDiff =
      summary.medianCentroidHz > 0 && profile.centroidHz > 0
        ? Math.abs(summary.medianCentroidHz - profile.centroidHz) / profile.centroidHz
        : 0;

    if (
      (summary.medianPitchHz > 0 && pitchDiff > pitchTol) ||
      (pitchDiff > pitchTol * 0.72 && centroidDiff > centroidTol)
    ) {
      return {
        accepted: false,
        reason: "Non-owner speaker voice ignored (Owner Voice Lock active).",
      };
    }
  }

  return { accepted: true };
}
