import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearPendingUploads,
  deletePendingUpload,
  listPendingUploads,
  PENDING_UPLOAD_TTL_MS,
  savePendingUpload,
  type PendingUploadRecord,
} from "./pendingUploadStore";

const databaseName = "voicestudio-upload-recovery";

function record(overrides: Partial<PendingUploadRecord> = {}): PendingUploadRecord {
  const now = Date.now();
  return {
    assetId: "asset-1",
    sessionId: "session-1",
    ownerId: "user-1",
    segmentId: "segment-01",
    contentType: "audio/webm",
    partSizeBytes: 8 * 1024 * 1024,
    blob: new Blob(["synthetic audio fixture"], { type: "audio/webm" }),
    createdAt: now,
    expiresAt: now + PENDING_UPLOAD_TTL_MS,
    ...overrides,
  };
}

function resetDatabase() {
  return new Promise<void>((resolve, reject) => {
    const request = indexedDB.deleteDatabase(databaseName);
    request.onsuccess = () => resolve();
    request.onerror = () => reject(request.error);
    request.onblocked = () => reject(new Error("Test database remained open."));
  });
}

describe("pending upload recovery store", () => {
  beforeEach(async () => {
    await resetDatabase();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("persists the Blob and returns records only to the owning account", async () => {
    const item = record();
    await savePendingUpload(item);

    const owned = await listPendingUploads("user-1");
    const otherAccount = await listPendingUploads("user-2");

    expect(owned).toHaveLength(1);
    expect(owned[0].assetId).toBe(item.assetId);
    expect(owned[0].blob).toBeInstanceOf(Blob);
    expect(await owned[0].blob.text()).toBe("synthetic audio fixture");
    expect(otherAccount).toEqual([]);
  });

  it("purges expired records when the store is next read", async () => {
    await savePendingUpload(record({ assetId: "expired", expiresAt: 10 }));
    await savePendingUpload(record({ assetId: "valid", expiresAt: 20_000 }));

    const items = await listPendingUploads("user-1", 100);

    expect(items.map((item) => item.assetId)).toEqual(["valid"]);
    expect(await listPendingUploads("user-1", 100_000)).toEqual([]);
  });

  it("deletes one saved upload or clears only the selected account", async () => {
    await savePendingUpload(record({ assetId: "user-one-a" }));
    await savePendingUpload(record({ assetId: "user-one-b" }));
    await savePendingUpload(record({ assetId: "user-two", ownerId: "user-2" }));

    await deletePendingUpload("user-one-a");
    await clearPendingUploads("user-1");

    expect(await listPendingUploads("user-1")).toEqual([]);
    expect((await listPendingUploads("user-2")).map((item) => item.assetId)).toEqual(["user-two"]);
  });

  it("clears all accounts when explicitly requested", async () => {
    await savePendingUpload(record({ assetId: "user-one" }));
    await savePendingUpload(record({ assetId: "user-two", ownerId: "user-2" }));

    await clearPendingUploads();

    expect(await listPendingUploads("user-1")).toEqual([]);
    expect(await listPendingUploads("user-2")).toEqual([]);
  });
});
