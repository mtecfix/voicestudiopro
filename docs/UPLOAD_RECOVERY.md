# Browser upload recovery

## User-visible behavior

Upload recovery is opt-in. Before uploading, the signed-in user can enable **temporary upload recovery**. When enabled, the app writes the original audio Blob and the minimum upload metadata to IndexedDB before sending the first multipart segment.

After a page refresh, the app restores the Cognito session, scopes the recovery records to the authenticated Cognito user ID, and displays any unexpired interrupted uploads before the user starts another recording session. The user can resume an upload or remove its local audio copy.

Resume calls the authenticated backend endpoint. The backend reads S3 multipart state and returns fresh presigned URLs for missing parts only. The browser uploads only those parts and then asks the backend to complete the multipart upload. S3's ListParts result is authoritative; browser-provided ETags are not trusted by the backend.

## Local data and retention

Each IndexedDB record contains:
- Cognito user ID (local display/isolation scope; backend authorization remains authoritative)
- Recording session ID and opaque asset ID
- Segment ID and declared content type
- Multipart part size
- Original audio Blob
- Creation and expiry timestamps

The default expiry is 24 hours after the upload intent was created. Expired records are purged when the app next reads the recovery store; browser storage cannot guarantee deletion at an exact time while the app is closed. Successful completion deletes the local record. Sign-out attempts to clear records belonging to the current account. The user can remove a saved local copy from the recovery panel.

IndexedDB is origin-scoped browser storage and is **not separately encrypted by this application**. Users should enable recovery only on a trusted device/browser profile. Browser storage quotas, private-browsing restrictions, user-cleared site data, browser crashes, and device loss can make a recovery copy unavailable. This is a best-effort convenience, not durable backup.

## Failure behavior

- If local storage is unavailable or quota is exceeded after the upload intent is created, the upload is stopped and the user receives an error. The server-side incomplete multipart upload remains subject to its lifecycle cleanup.
- A missing/expired multipart upload is reported by the backend; the user must remove the saved copy and start a new upload.
- Consent revocation is enforced by the backend resume route. A saved local copy remains removable even if resume is rejected.
- Removing a local copy also attempts to cancel the server-side multipart upload. If the cancellation request cannot be completed, S3's incomplete-multipart lifecycle rule is the fallback cleanup mechanism.
- Sign-out clears the current account's local recovery records on a best-effort basis.

## Verification boundary

Unit tests cover user scoping, expiry, deletion, and uploading only the missing part URLs. These tests use synthetic audio fixtures. Browser E2E tests must still verify the complete reload/recovery interaction, cross-account behavior, consent revocation, storage failure, and user discard flow. No live microphone recording or AWS integration is used by these tests.

This feature does not implement a general-purpose local recording library, encrypted local storage, multi-device resume, a server-side asset listing UI, or guaranteed deletion from browser backups/OS storage. It does not make the current AWS deployment production-ready.
