import { expect, test } from "@playwright/test";

test("retains an opt-in audio Blob across reload and resumes only missing parts", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(async () => {
    const store = await import("/src/lib/pendingUploadStore.ts");
    const now = Date.now();
    await store.savePendingUpload({
      assetId: "asset-e2e",
      sessionId: "session-e2e",
      ownerId: "user-e2e",
      segmentId: "segment-01",
      contentType: "audio/webm",
      partSizeBytes: 5 * 1024 * 1024,
      blob: new Blob([new ArrayBuffer(10 * 1024 * 1024)], { type: "audio/webm" }),
      createdAt: now,
      expiresAt: now + 60_000,
    });
  });

  await page.reload();

  await page.route("https://api.example.test/v1/**", async (route) => {
    const corsHeaders = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Access-Control-Allow-Headers": "authorization, content-type",
    };
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }
    const url = route.request().url();
    if (url.endsWith("/resume")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        headers: corsHeaders,
        body: JSON.stringify({
          assetId: "asset-e2e",
          partSizeBytes: 5 * 1024 * 1024,
          uploadedParts: [{ partNumber: 1, etag: '"part-one"' }],
          missingParts: [{ partNumber: 2, url: "https://s3.example.test/part-2" }],
          expiresInSeconds: 600,
        }),
      });
      return;
    }
    if (url.endsWith("/complete")) {
      expect(route.request().method()).toBe("POST");
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        headers: corsHeaders,
        body: JSON.stringify({ assetId: "asset-e2e", state: "UPLOADED", sizeBytes: 10 * 1024 * 1024 }),
      });
      return;
    }
    await route.fulfill({ status: 404, headers: corsHeaders });
  });
  await page.route("https://s3.example.test/part-2", async (route) => {
    const corsHeaders = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "PUT, OPTIONS",
      "Access-Control-Allow-Headers": "content-type",
      "Access-Control-Expose-Headers": "ETag",
    };
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }
    expect(route.request().method()).toBe("PUT");
    await route.fulfill({ status: 200, headers: { ...corsHeaders, ETag: '"part-two"' } });
  });
  await page.route("https://api.example.test/v1/recording-sessions/session-e2e/assets/asset-e2e/complete", async (route) => {
    expect(route.request().method()).toBe("POST");
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ assetId: "asset-e2e", state: "UPLOADED", sizeBytes: 10 * 1024 * 1024 }),
    });
  });

  const result = await page.evaluate(async () => {
    const store = await import("/src/lib/pendingUploadStore.ts");
    const recovery = await import("/src/lib/uploadRecovery.ts");
    const ownRecords = await store.listPendingUploads("user-e2e");
    const otherRecords = await store.listPendingUploads("different-user");
    const blobSize = ownRecords[0]?.blob.size ?? 0;
    const completed = await recovery.resumePendingUpload(
      "https://api.example.test/v1",
      "synthetic-test-token",
      ownRecords[0],
    );
    const remaining = await store.listPendingUploads("user-e2e");
    return { ownCount: ownRecords.length, otherCount: otherRecords.length, blobSize, completedState: completed.state, remaining: remaining.length };
  });

  expect(result).toEqual({
    ownCount: 1,
    otherCount: 0,
    blobSize: 10 * 1024 * 1024,
    completedState: "UPLOADED",
    remaining: 0,
  });
});
