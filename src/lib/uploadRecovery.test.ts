import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PendingUploadRecord } from "./pendingUploadStore";

const api = vi.hoisted(() => ({
  resumeAudioUpload: vi.fn(),
  uploadAudioParts: vi.fn(),
  completeAudioUpload: vi.fn(),
  deletePendingUpload: vi.fn(),
}));

vi.mock("./recordingApi", () => ({
  resumeAudioUpload: api.resumeAudioUpload,
  uploadAudioParts: api.uploadAudioParts,
  completeAudioUpload: api.completeAudioUpload,
}));
vi.mock("./pendingUploadStore", () => ({
  deletePendingUpload: api.deletePendingUpload,
}));

import { resumePendingUpload } from "./uploadRecovery";

const record: PendingUploadRecord = {
  assetId: "asset-1",
  sessionId: "session-1",
  ownerId: "user-1",
  segmentId: "segment-01",
  contentType: "audio/webm",
  partSizeBytes: 5 * 1024 * 1024,
  blob: new Blob([new ArrayBuffer(10 * 1024 * 1024)], { type: "audio/webm" }),
  createdAt: 1,
  expiresAt: 100_000,
};

describe("resumePendingUpload", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.resumeAudioUpload.mockResolvedValue({
      assetId: record.assetId,
      partSizeBytes: record.partSizeBytes,
      uploadedParts: [{ partNumber: 1, etag: '"part-one"' }],
      missingParts: [{ partNumber: 2, url: "https://s3.example.test/part-2" }],
      expiresInSeconds: 600,
    });
    api.uploadAudioParts.mockResolvedValue([{ partNumber: 2, etag: '"part-two"' }]);
    api.completeAudioUpload.mockResolvedValue({ assetId: record.assetId, state: "UPLOADED", sizeBytes: record.blob.size });
    api.deletePendingUpload.mockResolvedValue(undefined);
  });

  it("resumes only missing parts, completes the asset, then deletes the local Blob", async () => {
    const progress = vi.fn();

    const result = await resumePendingUpload("https://api.example.test/v1", "token", record, progress);

    expect(api.resumeAudioUpload).toHaveBeenCalledWith("https://api.example.test/v1", "token", "session-1", "asset-1");
    expect(api.uploadAudioParts).toHaveBeenCalledWith(
      record.partSizeBytes,
      [{ partNumber: 2, url: "https://s3.example.test/part-2" }],
      record.blob,
      expect.any(Function),
    );
    expect(api.completeAudioUpload).toHaveBeenCalledWith(
      "https://api.example.test/v1",
      "token",
      "session-1",
      "asset-1",
      [{ partNumber: 1, etag: '"part-one"' }, { partNumber: 2, etag: '"part-two"' }],
    );
    expect(api.deletePendingUpload).toHaveBeenCalledWith("asset-1");
    expect(result.state).toBe("UPLOADED");
  });

  it("keeps the saved Blob when the server part size does not match", async () => {
    api.resumeAudioUpload.mockResolvedValueOnce({
      assetId: record.assetId,
      partSizeBytes: record.partSizeBytes * 2,
      uploadedParts: [],
      missingParts: [],
      expiresInSeconds: 600,
    });

    await expect(resumePendingUpload("https://api.example.test/v1", "token", record))
      .rejects.toThrow("does not match the server upload plan");
    expect(api.uploadAudioParts).not.toHaveBeenCalled();
    expect(api.completeAudioUpload).not.toHaveBeenCalled();
    expect(api.deletePendingUpload).not.toHaveBeenCalled();
  });

  it("keeps the saved Blob if multipart completion fails", async () => {
    api.completeAudioUpload.mockRejectedValueOnce(new Error("completion unavailable"));

    await expect(resumePendingUpload("https://api.example.test/v1", "token", record))
      .rejects.toThrow("completion unavailable");
    expect(api.deletePendingUpload).not.toHaveBeenCalled();
  });
});
