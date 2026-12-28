# Product Overview

## Vision
A trustworthy, repeatable workflow for acquiring a speaker-authorized voice dataset, assessing technical quality, creating a reusable provider-backed voice profile, and using that profile in AI video production.

## Primary journey
1. Sign in and create a recording project.
2. Review voice-use disclosure and affirm authorization.
3. Calibrate microphone and environment.
4. Follow a guided script covering phonetic, emotional, pacing and pronunciation variety.
5. Record short segments with individual retakes.
6. Upload directly to private object storage.
7. Run automated quality and completeness checks.
8. Review findings and re-record flagged segments.
9. Explicitly confirm submission to a voice provider.
10. Store provider profile reference and lifecycle metadata.
11. Select the profile in a supported video workflow.
12. Inspect job status and manage, disable or request deletion of the profile.

## Target users
Creators using their own voice; production teams managing authorized talent assets; developers integrating voice profiles into video services; administrators responsible for consent and retention.

## MVP scope
- React/TypeScript application and authenticated project dashboard.
- Versioned consent/authorization records.
- Microphone permission, level meter, clipping warning and test playback.
- Configurable script and segment-level retakes.
- Resumable direct-to-S3 uploads.
- QA for duration, sample rate, channels, silence, clipping, noise estimate, speech presence and completeness.
- One voice-provider adapter and one video-provider adapter.
- Voice profile lifecycle, asynchronous jobs, usage metering and audit events.
- Disable and deletion workflows.

## Non-goals
No proprietary foundation model training, self-hosted GPU inference, unrestricted third-party voice cloning, real-time impersonation, or full nonlinear video editor in MVP.

## Principles
Consent first; quality over unnecessary recording; provider neutrality; privacy by default; transparent processing; recoverable workflows.

## Acceptance criteria
A user can complete a guided session, retake individual segments, upload securely, receive actionable QA, provision an authorized provider profile, use it in a supported video job, and disable/request deletion. No raw media or secrets appear in logs or this public repository.
