import { afterEach, describe, expect, it, vi } from "vitest";
import { getRecordingSessionQa, uploadAudioParts } from "./recordingApi";

describe("resumable multipart client", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("loads the authenticated session completeness report with GET", async () => {
    const report = {
      sessionId: "session-1",
      reportVersion: 1,
      scope: "SEGMENT_COMPLETENESS_ONLY",
      status: "INCOMPLETE",
      coveragePercent: 25,
      completedSegmentCount: 1,
      requiredSegmentCount: 4,
      segments: [],
      missingSegmentIds: ["segment-02", "segment-03", "segment-04"],
      pendingSegmentIds: [],
      retakeSegmentIds: [],
      duplicateSegmentIds: [],
      notEvaluated: ["duration"],
      generatedAt: "2026-12-29T00:00:00Z",
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(report), { status: 200, headers: { "content-type": "application/json" } }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await getRecordingSessionQa("https://api.example.test/v1", "access-token", "session-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/v1/recording-sessions/session-1/qa",
      expect.objectContaining({ method: "GET", headers: expect.objectContaining({ authorization: "Bearer access-token" }) }),
    );
    expect(result.coveragePercent).toBe(25);
  });

  it("uploads only the missing parts and returns their ETags", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(null, { status: 200, headers: { ETag: '"part-two-etag"' } }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const blob = new Blob([new ArrayBuffer(10 * 1024 * 1024)], { type: "audio/webm" });
    const progress = vi.fn();

    const completed = await uploadAudioParts(
      5 * 1024 * 1024,
      [{ partNumber: 2, url: "https://s3.example.test/part-2" }],
      blob,
      progress,
    );

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("https://s3.example.test/part-2");
    expect((fetchMock.mock.calls[0][1] as RequestInit).body).toBeInstanceOf(Blob);
    expect(((fetchMock.mock.calls[0][1] as RequestInit).body as Blob).size).toBe(5 * 1024 * 1024);
    expect(completed).toEqual([{ partNumber: 2, etag: '"part-two-etag"' }]);
    expect(progress).toHaveBeenCalledWith(5 * 1024 * 1024, blob.size);
  });

  it("rejects duplicate, out-of-range, and non-HTTPS upload URLs", async () => {
    const blob = new Blob([new ArrayBuffer(5 * 1024 * 1024)]);
    await expect(uploadAudioParts(5 * 1024 * 1024, [
      { partNumber: 1, url: "https://s3.example.test/one" },
      { partNumber: 1, url: "https://s3.example.test/duplicate" },
    ], blob)).rejects.toThrow("invalid part number or URL");
    await expect(uploadAudioParts(5 * 1024 * 1024, [
      { partNumber: 2, url: "https://s3.example.test/out-of-range" },
    ], blob)).rejects.toThrow("invalid part number or URL");
    await expect(uploadAudioParts(5 * 1024 * 1024, [
      { partNumber: 1, url: "http://s3.example.test/insecure" },
    ], blob)).rejects.toThrow("invalid part number or URL");
  });

  it("fails when S3 does not return an ETag", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 200 })));
    const blob = new Blob([new Uint8Array(5 * 1024 * 1024)]);
    await expect(uploadAudioParts(5 * 1024 * 1024, [
      { partNumber: 1, url: "https://s3.example.test/part-1" },
    ], blob)).rejects.toThrow("ETag");
  });
});
