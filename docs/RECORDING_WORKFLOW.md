# Recording Workflow

## Session states
DRAFT -> CONSENT_REQUIRED -> READY -> RECORDING -> UPLOADING -> QA_PENDING -> QA_REVIEW -> APPROVED -> PROVISIONING -> COMPLETE. Exception states: CANCELLED, EXPIRED, REJECTED, FAILED and DELETION_PENDING.

## Consent
Explain whose voice is recorded, which providers receive it, intended synthetic speech/video uses, commercial scope, retention/deletion and provider verification. Require affirmative authorization. Store consent text version, actor, timestamp, purpose and provider scope. Microphone permission is not voice-use consent.

## Microphone calibration
Request permission after a clear user action. Provide device selection where supported, short test recording, input level, clipping/noise warnings and playback. Avoid retaining calibration audio unnecessarily.

## Guided script
Use short segments with phonetic coverage, common phrases, numbers, names, questions/statements, varied intonation, calm/energetic/explanatory delivery, natural pauses and sentence lengths. Encourage the speaker's natural voice; do not direct imitation of another person or protected performance.

## Capture
Use MediaRecorder where supported; detect codec incompatibility and provide fallback. Address segments independently. Show progress and elapsed time. Permit retakes. Persist session progress. Never upload without explicit user action and clear status.

## Upload
Create backend upload intent; use scoped presigned multipart URLs; verify size, checksum and object key at completion; abort/expire abandoned uploads; start QA only after integrity checks.

## Review
Show QA severity and actionable remediation. Require explicit confirmation before sending voice media to an external provider. Make submission auditable and idempotent.
