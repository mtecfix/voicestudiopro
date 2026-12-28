export type AudioQualityMetrics = {
  durationSeconds: number;
  peakDbfs: number;
  rmsDbfs: number;
  clippingPercent: number;
  silencePercent: number;
  longestSilenceMs: number;
};

export type AudioQualityFinding = {
  level: "good" | "warning";
  message: string;
};

const SILENCE_THRESHOLD = 0.01;
const CLIPPING_THRESHOLD = 0.999;

export function measureAudioChannels(
  channels: readonly Float32Array[],
  sampleRate: number,
): AudioQualityMetrics {
  if (!channels.length || !Number.isFinite(sampleRate) || sampleRate <= 0) {
    throw new Error("Audio data and a valid sample rate are required.");
  }
  const frameCount = channels[0].length;
  if (!frameCount || channels.some((channel) => channel.length !== frameCount)) {
    throw new Error("Audio channels must contain the same non-zero number of frames.");
  }

  let peak = 0;
  let sumSquares = 0;
  let clippedFrames = 0;
  let silentFrames = 0;
  let currentSilentFrames = 0;
  let longestSilentFrames = 0;

  for (let frame = 0; frame < frameCount; frame += 1) {
    let framePeak = 0;
    let frameSquares = 0;
    for (const channel of channels) {
      const sample = Number.isFinite(channel[frame]) ? channel[frame] : 0;
      const magnitude = Math.abs(sample);
      framePeak = Math.max(framePeak, magnitude);
      frameSquares += sample * sample;
    }
    const frameRms = Math.sqrt(frameSquares / channels.length);
    peak = Math.max(peak, framePeak);
    sumSquares += frameSquares / channels.length;
    if (framePeak >= CLIPPING_THRESHOLD) clippedFrames += 1;
    if (frameRms < SILENCE_THRESHOLD) {
      silentFrames += 1;
      currentSilentFrames += 1;
      longestSilentFrames = Math.max(longestSilentFrames, currentSilentFrames);
    } else {
      currentSilentFrames = 0;
    }
  }

  const db = (value: number) => value > 0 ? 20 * Math.log10(value) : -Infinity;
  return {
    durationSeconds: frameCount / sampleRate,
    peakDbfs: db(peak),
    rmsDbfs: db(Math.sqrt(sumSquares / frameCount)),
    clippingPercent: (clippedFrames / frameCount) * 100,
    silencePercent: (silentFrames / frameCount) * 100,
    longestSilenceMs: (longestSilentFrames / sampleRate) * 1000,
  };
}

export function getAudioQualityFindings(metrics: AudioQualityMetrics): AudioQualityFinding[] {
  const findings: AudioQualityFinding[] = [];
  if (metrics.durationSeconds < 3) {
    findings.push({ level: "warning", message: "Very short segment. Record at least a few seconds of natural speech." });
  }
  if (metrics.peakDbfs > -1 || metrics.clippingPercent > 0.1) {
    findings.push({ level: "warning", message: "Audio peaks are close to or at digital clipping. Move slightly farther from the mic or lower input gain." });
  }
  if (metrics.rmsDbfs < -35) {
    findings.push({ level: "warning", message: "Average signal level is low. Check microphone distance and input level." });
  }
  if (metrics.silencePercent > 55 || metrics.longestSilenceMs > 2500) {
    findings.push({ level: "warning", message: "Long or frequent quiet sections detected. Check the recording for pauses or missing speech." });
  }
  if (!findings.length) {
    findings.push({ level: "good", message: "Basic signal checks look reasonable. Listen back to confirm clarity and natural delivery." });
  }
  return findings;
}

export async function analyzeAudioBlob(blob: Blob): Promise<AudioQualityMetrics> {
  const AudioContextConstructor = window.AudioContext;
  if (!AudioContextConstructor) throw new Error("Web Audio analysis is not supported in this browser.");
  const context = new AudioContextConstructor();
  try {
    const data = await blob.arrayBuffer();
    const decoded = await context.decodeAudioData(data);
    const channels = Array.from({ length: decoded.numberOfChannels }, (_, index) => decoded.getChannelData(index));
    return measureAudioChannels(channels, decoded.sampleRate);
  } finally {
    await context.close();
  }
}
