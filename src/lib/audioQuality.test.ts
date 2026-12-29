import { describe, expect, it } from "vitest";
import { getAudioQualityFindings, measureAudioChannels } from "./audioQuality";

describe("measureAudioChannels", () => {
  it("rejects missing audio and invalid sample rates", () => {
    expect(() => measureAudioChannels([], 48_000)).toThrow(
      "Audio data and a valid sample rate are required.",
    );
    expect(() => measureAudioChannels([new Float32Array([0.2])], 0)).toThrow(
      "Audio data and a valid sample rate are required.",
    );
    expect(() => measureAudioChannels([new Float32Array([0.2])], Number.NaN)).toThrow(
      "Audio data and a valid sample rate are required.",
    );
  });

  it("rejects empty or mismatched channel frame counts", () => {
    expect(() => measureAudioChannels([new Float32Array()], 48_000)).toThrow(
      "Audio channels must contain the same non-zero number of frames.",
    );
    expect(() =>
      measureAudioChannels(
        [new Float32Array([0.1, 0.2]), new Float32Array([0.1])],
        48_000,
      ),
    ).toThrow("Audio channels must contain the same non-zero number of frames.");
  });

  it("calculates duration, peak, RMS, clipping and silence metrics", () => {
    const metrics = measureAudioChannels(
      [new Float32Array([0, 0.5, -0.5, 1])],
      4,
    );

    expect(metrics.durationSeconds).toBe(1);
    expect(metrics.peakDbfs).toBeCloseTo(0, 6);
    expect(metrics.rmsDbfs).toBeCloseTo(20 * Math.log10(Math.sqrt(0.375)), 6);
    expect(metrics.clippingPercent).toBe(25);
    expect(metrics.silencePercent).toBe(25);
    expect(metrics.longestSilenceMs).toBe(250);
  });

  it("averages RMS across channels and treats non-finite samples as silence", () => {
    const metrics = measureAudioChannels(
      [new Float32Array([0.5, Number.NaN]), new Float32Array([0.5, Number.POSITIVE_INFINITY])],
      2,
    );

    expect(metrics.durationSeconds).toBe(1);
    expect(metrics.peakDbfs).toBeCloseTo(20 * Math.log10(0.5), 6);
    expect(metrics.rmsDbfs).toBeCloseTo(20 * Math.log10(Math.sqrt(0.125)), 6);
    expect(metrics.silencePercent).toBe(50);
    expect(metrics.longestSilenceMs).toBe(500);
  });
});

describe("getAudioQualityFindings", () => {
  it("reports each applicable warning", () => {
    const findings = getAudioQualityFindings({
      durationSeconds: 2,
      peakDbfs: -0.5,
      rmsDbfs: -40,
      clippingPercent: 0.2,
      silencePercent: 60,
      longestSilenceMs: 3_000,
    });

    expect(findings).toHaveLength(4);
    expect(findings.every((finding) => finding.level === "warning")).toBe(true);
  });

  it("returns a positive advisory when metrics are within heuristic thresholds", () => {
    expect(
      getAudioQualityFindings({
        durationSeconds: 8,
        peakDbfs: -6,
        rmsDbfs: -20,
        clippingPercent: 0,
        silencePercent: 10,
        longestSilenceMs: 1_000,
      }),
    ).toEqual([
      {
        level: "good",
        message: "Basic signal checks look reasonable. Listen back to confirm clarity and natural delivery.",
      },
    ]);
  });
});
