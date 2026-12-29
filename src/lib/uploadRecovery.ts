import {
  completeAudioUpload,
  resumeAudioUpload,
  uploadAudioParts,
} from "./recordingApi";
import { deletePendingUpload, type PendingUploadRecord } from "./pendingUploadStore";

export async function resumePendingUpload(
  apiBaseUrl: string,
  accessToken: string,
  record: PendingUploadRecord,
  onProgress?: (uploadedBytes: number, totalBytes: number) => void,
) {
  const plan = await resumeAudioUpload(apiBaseUrl, accessToken, record.sessionId, record.assetId);
  if (plan.partSizeBytes !== record.partSizeBytes) {
    throw new Error("The saved audio does not match the server upload plan. Remove this recovery copy and start a new upload.");
  }

  const uploadedBytes = plan.uploadedParts.reduce((total, part) => {
    const start = (part.partNumber - 1) * record.partSizeBytes;
    return total + Math.max(0, Math.min(record.partSizeBytes, record.blob.size - start));
  }, 0);
  const missingParts = await uploadAudioParts(
    plan.partSizeBytes,
    plan.missingParts,
    record.blob,
    (partBytes) => onProgress?.(uploadedBytes + partBytes, record.blob.size),
  );
  const completed = await completeAudioUpload(
    apiBaseUrl,
    accessToken,
    record.sessionId,
    record.assetId,
    [...plan.uploadedParts, ...missingParts],
  );
  await deletePendingUpload(record.assetId);
  return completed;
}
