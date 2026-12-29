export type SpeakerType = "own_voice" | "explicitly_authorized_speaker";

export type ConsentPurpose =
  | "recording_capture"
  | "voice_profile_creation"
  | "ai_video_generation"
  | "third_party_provider_processing";

export interface CreateConsentRecordInput {
  speakerType: SpeakerType;
  termsVersion: string;
  purposes: ConsentPurpose[];
  authorizationConfirmed: true;
}

export interface ConsentRecord {
  consentId: string;
  state: "ACTIVE";
  schemaVersion: 1;
  createdAt: string;
}

export interface ConsentRevocation {
  consentId: string;
  state: "REVOKED";
  revokedAt: string;
}

export interface CreateSessionInput {
  consentId: string;
  speakerType: SpeakerType;
  authorizationConfirmed: true;
}

export interface RecordingSession {
  sessionId: string;
  state: "CREATED";
  createdAt: string;
}

export interface UploadPart {
  partNumber: number;
  url: string;
}

export interface UploadIntent {
  assetId: string;
  uploadId: string;
  partSizeBytes: number;
  parts: UploadPart[];
  expiresInSeconds: number;
}

export interface CompletedAsset {
  assetId: string;
  state: "UPLOADED";
  sizeBytes: number;
}

export interface ResumedUpload {
  assetId: string;
  partSizeBytes: number;
  uploadedParts: Array<{ partNumber: number; etag: string }>;
  missingParts: UploadPart[];
  expiresInSeconds: number;
}

export interface SessionQaReport {
  sessionId: string;
  reportVersion: number;
  scope: "SEGMENT_COMPLETENESS_ONLY";
  status: "READY_FOR_AUDIO_QA" | "RETAKE_REQUIRED" | "IN_PROGRESS" | "INCOMPLETE";
  coveragePercent: number;
  completedSegmentCount: number;
  requiredSegmentCount: number;
  segments: Array<{ segmentId: string; state: "UPLOADED" | "PENDING" | "RETAKE_REQUIRED" | "MISSING"; assetId: string | null }>;
  missingSegmentIds: string[];
  pendingSegmentIds: string[];
  retakeSegmentIds: string[];
  duplicateSegmentIds: string[];
  notEvaluated: string[];
  generatedAt: string;
}

export class RecordingApiError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string) {
    super(message);
    this.name = "RecordingApiError";
  }
}

function apiUrl(baseUrl: string, path: string) {
  const base = baseUrl.trim().replace(/\/+$/, "");
  let parsed: URL;
  try { parsed = new URL(base); } catch { throw new Error("Configure a valid HTTPS API URL (localhost is allowed for development)."); }
  const localDevelopment = parsed.protocol === "http:" && parsed.hostname === "localhost";
  if ((parsed.protocol !== "https:" && !localDevelopment) || parsed.username || parsed.password) {
    throw new Error("Configure a valid HTTPS API URL (localhost is allowed for development).");
  }
  return base + path;
}

async function request<T>(
  baseUrl: string,
  accessToken: string,
  path: string,
  body: unknown,
  method: "POST" | "GET" = "POST",
): Promise<T> {
  if (!accessToken) throw new Error("A signed-in access token is required.");
  const result = await fetch(apiUrl(baseUrl, path), {
    method,
    headers: { authorization: `Bearer ${accessToken}`, "content-type": "application/json" },
    ...(method === "GET" ? {} : { body: JSON.stringify(body) }),
  });
  const payload = await result.json().catch(() => ({}));
  if (!result.ok) {
    const error = payload?.error;
    throw new RecordingApiError(
      typeof error?.message === "string" ? error.message : "Recording API request failed.",
      result.status,
      typeof error?.code === "string" ? error.code : undefined,
    );
  }
  return payload as T;
}

export function getRecordingSessionQa(baseUrl: string, accessToken: string, sessionId: string) {
  return request<SessionQaReport>(
    baseUrl, accessToken,
    `/recording-sessions/${encodeURIComponent(sessionId)}/qa`,
    undefined,
    "GET",
  );
}

export function createConsentRecord(baseUrl: string, accessToken: string, input: CreateConsentRecordInput) {
  return request<ConsentRecord>(baseUrl, accessToken, "/consent-records", input);
}

export function revokeConsentRecord(baseUrl: string, accessToken: string, consentId: string) {
  return request<ConsentRevocation>(
    baseUrl, accessToken, "/consent-records/" + encodeURIComponent(consentId) + "/revoke", {},
  );
}

export function createRecordingSession(baseUrl: string, accessToken: string, input: CreateSessionInput) {
  return request<RecordingSession>(baseUrl, accessToken, "/recording-sessions", input);
}

export function createUploadIntent(
  baseUrl: string,
  accessToken: string,
  sessionId: string,
  input: { contentType: string; expectedSizeBytes: number; segmentId: string },
) {
  return request<UploadIntent>(
    baseUrl, accessToken, `/recording-sessions/${encodeURIComponent(sessionId)}/assets`, input,
  );
}

export async function uploadAudioParts(
  partSizeBytes: number,
  parts: UploadPart[],
  blob: Blob,
  onProgress?: (uploadedBytes: number, totalBytes: number) => void,
) {
  if (!blob.size || blob.size > 200 * 1024 * 1024) {
    throw new Error("Audio must be between 1 byte and 200 MiB.");
  }
  const expectedParts = Math.ceil(blob.size / partSizeBytes);
  if (partSizeBytes < 5 * 1024 * 1024 || !Array.isArray(parts)) {
    throw new Error("Upload plan does not match the audio size.");
  }
  const seen = new Set<number>();
  for (const part of parts) {
    if (!Number.isInteger(part.partNumber) || part.partNumber < 1 ||
        part.partNumber > expectedParts || seen.has(part.partNumber) ||
        !part.url.startsWith("https://")) {
      throw new Error("Upload plan contains an invalid part number or URL.");
    }
    seen.add(part.partNumber);
  }

  const completedParts: Array<{ partNumber: number; etag: string }> = [];
  let uploadedBytes = 0;
  for (const part of [...parts].sort((a, b) => a.partNumber - b.partNumber)) {
    const start = (part.partNumber - 1) * partSizeBytes;
    const chunk = blob.slice(start, Math.min(start + partSizeBytes, blob.size));
    const result = await fetch(part.url, {
      method: "PUT",
      body: chunk,
      headers: blob.type ? { "content-type": blob.type } : undefined,
    });
    if (!result.ok) throw new Error(`S3 upload failed for part ${part.partNumber}.`);
    const etag = result.headers.get("ETag");
    if (!etag) throw new Error("S3 did not expose the ETag response header.");
    completedParts.push({ partNumber: part.partNumber, etag });
    uploadedBytes += chunk.size;
    onProgress?.(uploadedBytes, blob.size);
  }
  return completedParts;
}

export async function uploadAudioBlob(
  intent: UploadIntent,
  blob: Blob,
  onProgress?: (uploadedBytes: number, totalBytes: number) => void,
) {
  const expectedParts = Math.ceil(blob.size / intent.partSizeBytes);
  if (intent.parts.length !== expectedParts ||
      intent.parts.some((part, index) => part.partNumber !== index + 1)) {
    throw new Error("Upload intent does not match the audio size.");
  }
  return uploadAudioParts(intent.partSizeBytes, intent.parts, blob, onProgress);
}

export function resumeAudioUpload(
  baseUrl: string,
  accessToken: string,
  sessionId: string,
  assetId: string,
) {
  return request<ResumedUpload>(
    baseUrl, accessToken,
    `/recording-sessions/${encodeURIComponent(sessionId)}/assets/${encodeURIComponent(assetId)}/resume`,
    {},
  );
}

export function completeAudioUpload(
  baseUrl: string,
  accessToken: string,
  sessionId: string,
  assetId: string,
  parts: Array<{ partNumber: number; etag: string }>,
) {
  return request<CompletedAsset>(
    baseUrl, accessToken,
    `/recording-sessions/${encodeURIComponent(sessionId)}/assets/${encodeURIComponent(assetId)}/complete`,
    { parts },
  );
}
