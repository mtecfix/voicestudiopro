import { expect, test, type Page } from "@playwright/test";

async function installMediaMocks(page: Page, denyPermission = false) {
  await page.addInitScript((shouldDeny) => {
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: async () => {
          if (shouldDeny) throw new DOMException("Permission denied", "NotAllowedError");
          return { getTracks: () => [{ stop: () => undefined }] };
        },
      },
    });

    class MockMediaRecorder {
      static isTypeSupported() { return true; }
      state = "inactive";
      mimeType = "audio/webm";
      ondataavailable: ((event: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      constructor(_stream: unknown, _options?: unknown) {}
      start() { this.state = "recording"; }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob([new Uint8Array([1, 2, 3])], { type: this.mimeType }) });
        this.onstop?.();
      }
    }
    Object.defineProperty(window, "MediaRecorder", {
      configurable: true,
      value: MockMediaRecorder,
    });
  }, denyPermission);
}

async function authorizeAndOpenSetup(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Before we begin" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Continue to microphone setup/ })).toBeDisabled();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: /Continue to microphone setup/ }).click();
  await expect(page.getByRole("heading", { name: "Set up your microphone" })).toBeVisible();
}

test("requires affirmative authorization before microphone setup", async ({ page }) => {
  await installMediaMocks(page);
  await page.goto("/");
  const continueButton = page.getByRole("button", { name: /Continue to microphone setup/ });
  await expect(continueButton).toBeDisabled();
  await page.getByRole("checkbox").check();
  await expect(continueButton).toBeEnabled();
  await continueButton.click();
  await expect(page.getByRole("heading", { name: "Set up your microphone" })).toBeVisible();
});

test("shows a clear error when microphone permission is denied", async ({ page }) => {
  await installMediaMocks(page, true);
  await authorizeAndOpenSetup(page);
  await page.getByRole("button", { name: "Enable microphone" }).click();
  await expect(page.getByRole("alert")).toContainText("Microphone access was blocked");
  await expect(page.getByRole("heading", { name: "Set up your microphone" })).toBeVisible();
});

test("captures a segment, supports retakes, and advances only after capture", async ({ page }) => {
  await installMediaMocks(page);
  await authorizeAndOpenSetup(page);
  await page.getByRole("button", { name: "Enable microphone" }).click();
  await page.getByRole("button", { name: /Continue to guided recording/ }).click();

  await expect(page.getByText("SEGMENT 1 OF 4")).toBeVisible();
  const start = page.getByRole("button", { name: /Start recording/ });
  await start.click();
  await page.getByRole("button", { name: /Stop recording/ }).click();
  await expect(page.getByText("Recording captured")).toBeVisible();

  await page.getByRole("button", { name: /Record again/ }).click();
  await page.getByRole("button", { name: /Stop recording/ }).click();
  await expect(page.getByText("Recording captured")).toBeVisible();

  await page.getByRole("button", { name: /Save & next segment/ }).click();
  await expect(page.getByText("SEGMENT 2 OF 4")).toBeVisible();
  await expect(page.getByRole("button", { name: /Save & next segment/ })).toBeDisabled();
});
