# VoiceStudio Pro

A consent-first, provider-neutral voice capture and profile-management platform for AI video workflows.

## Current implementation

The `main` branch contains the React + TypeScript recording foundation:
- Explicit speaker authorization and purpose-scoped consent.
- Microphone setup and permission handling.
- Guided segment-based recording, local playback and retakes.
- Authenticated recording sessions and private multipart S3 uploads.
- Session review, upload recovery and preliminary quality/completeness feedback.

This is an early foundation, not the complete VoiceStudio Pro product. See the current product definition and known gaps below.

## Run the prototype

Requirements: Node.js 20+.
## Current development handoff for AI agents

**Read this before starting another major feature.** The first implementation stack has now been merged to `main`:

- [PR #3 — React voice-capture foundation](https://github.com/mtecfix/voicestudiopro/pull/3): merged.
- [PR #4 — Authenticated session-status endpoint](https://github.com/mtecfix/voicestudiopro/pull/4): merged.
- [PR #5 — Safe multipart-upload cancellation](https://github.com/mtecfix/voicestudiopro/pull/5): merged.
- [PR #6 — Pre-deployment safety fixes and dependency updates](https://github.com/mtecfix/voicestudiopro/pull/6): merged.

### What is in main now

- React + TypeScript guided recording, local playback, retakes and review.
- Optional Cognito authentication and explicit, purpose-scoped recording consent.
- User-owned recording sessions and private S3 multipart uploads.
- Authenticated session-status API with pagination and response-field allowlisting.
- Pending-upload cancellation with conditional DynamoDB transitions and S3 abort.
- First-pass browser-local audio signal advisories.
- Frontend audio-quality unit tests, Playwright browser E2E tests, backend unit tests, and GitHub Actions for frontend typecheck/build, frontend tests, backend tests and secret scanning.

PRs #7–#14 are merged into `main`. They deliver stale-upload recovery, frontend unit tests, browser E2E coverage, resumable multipart uploads, browser upload recovery, server-side container-signature checks and dataset segment-completeness reporting. The Playwright suite uses synthetic browser media mocks; it does not test real microphone hardware, deployed Cognito, AWS or provider services. Backend tests cover request validation, consent checks, safe session status, upload cancellation, upload lifecycle/race cases and infrastructure-template safeguards.

Current open draft PRs:
- [PR #15 — Define per-user storage isolation](https://github.com/mtecfix/voicestudiopro/pull/15): Application CI and secret scan passed; security review and non-production integration tests remain required.
- [PR #16 — Enforce owner-scoped media storage keys](https://github.com/mtecfix/voicestudiopro/pull/16): first backend CI run failed on two stale fixtures; [PR #17](https://github.com/mtecfix/voicestudiopro/pull/17) fixed them and its full CI passed.
- [PR #18 — Refresh this development handoff](https://github.com/mtecfix/voicestudiopro/pull/18) and [PR #19 — Align product overview to accepted scope](https://github.com/mtecfix/voicestudiopro/pull/19): independent documentation-only drafts against main.
- [PR #20 — Add two-user upload-route isolation tests](https://github.com/mtecfix/voicestudiopro/pull/20): Application CI and secret scan passed.
- [PR #21 — Reject corrupted persisted keys on resume/complete](https://github.com/mtecfix/voicestudiopro/pull/21): Application CI and secret scan passed.
- [PR #22 — Validate reconciliation asset sort keys](https://github.com/mtecfix/voicestudiopro/pull/22): initial CI exposed an incomplete test fixture; the fixture was corrected. The latest backend job passed and frontend CI is still running.
- [PR #23 — Narrow API Lambda IAM permissions](https://github.com/mtecfix/voicestudiopro/pull/23): replaces broad DynamoDB CRUD and unnecessary API-role S3 delete permissions with explicit actions. The changes passed backend CI as part of descendant PR #27's full Application CI.
- [PR #24 — Reject cross-user upload intent creation](https://github.com/mtecfix/voicestudiopro/pull/24): adds a two-user test proving a foreign caller cannot start an S3 multipart upload against another user's session. Its backend and secret scan passed; the same change is covered by descendant PR #27's full passing CI.
- [PR #25 — Validate the SAM template in CI](https://github.com/mtecfix/voicestudiopro/pull/25): adds `cfn-lint template.yaml` to backend CI; cfn-lint, backend tests and frontend build/unit tests passed, with Playwright E2E still running at the last check.
- [PR #26 — Reconcile the implementation PR plan and decoder gates](https://github.com/mtecfix/voicestudiopro/pull/26): updates the stale PR sequence and clarifies decoder runtime assumptions and deployment gates.
- [PR #27 — Define the media-inspection job contract](https://github.com/mtecfix/voicestudiopro/pull/27): adds strict, versioned queue-message validation and synthetic tests; full Application CI and secret scan passed, including 94 backend tests and Playwright E2E. It does not yet deploy a worker or decode media. Tracked in Linear as [MET-93](https://linear.app/metrotec/issue/MET-93).
- [PR #28 — Add bounded FFmpeg inspection runner](https://github.com/mtecfix/voicestudiopro/pull/28): adds a shell-free local-file probe and full-decode component with resource limits, synthetic unit tests and a real synthetic-WAV FFmpeg integration test; full Application CI and Secret scan passed. Tracked in Linear as [MET-94](https://linear.app/metrotec/issue/MET-94).
- [PR #29 — Add consent-aware media inspection worker core](https://github.com/mtecfix/voicestudiopro/pull/29): verifies tenant ownership, active capture consent, no revocation, and the persisted S3 object version; downloads with a byte cap, decodes, commits QA state transactionally and handles duplicate SQS deliveries idempotently. Full Application CI and Secret scan passed after fixture corrections. It is not yet deployed. Tracked in Linear as [MET-95](https://linear.app/metrotec/issue/MET-95).
- [PR #30 — Persist S3 version and enqueue media inspection](https://github.com/mtecfix/voicestudiopro/pull/30): stores the exact S3 VersionId, validates the same version, adds encrypted SQS queue/DLQ resources, and retries pending dispatch from scheduled reconciliation after transient send failures. Producer-only; no consumer deployed. Full Application CI passed: cfn-lint, backend (122 tests), frontend build/unit and Playwright E2E. Secret scan passed on the initial PR commit. Tracked in Linear as [MET-96](https://linear.app/metrotec/issue/MET-96).
- [PR #31 — Package and wire the media inspection worker](https://github.com/mtecfix/voicestudiopro/pull/31): adds a pinned LGPL FFmpeg/ffprobe Lambda container, SQS event source mapping, partial-batch failure handling and bounded runtime resources. Full Application CI and Secret scan passed, including checksum verification, in-container synthetic WAV decode, cfn-lint, 122 backend tests and Playwright E2E. FFmpeg license review is still required before deployment. Tracked in Linear as [MET-97](https://linear.app/metrotec/issue/MET-97).
- [PR #32 — Reconcile media cleanup after consent revocation](https://github.com/mtecfix/voicestudiopro/pull/32): scheduled reconciliation aborts multipart uploads and deletes only the exact persisted S3 object version after revocation; legacy objects without a verifiable version are marked for manual review. Full Application CI and Secret scan passed, including cfn-lint, 130 backend tests, container smoke test and frontend E2E. Tracked in Linear as [MET-98](https://linear.app/metrotec/issue/MET-98).
- [PR #33 — Add speech-presence and acoustic QA](https://github.com/mtecfix/voicestudiopro/pull/33): adds WebRTC VAD, silence/clipping metrics and requires acoustic QA to pass before assets become eligible. Thresholds are provisional and need a consented evaluation corpus. Full Application CI and Secret scan passed, including in-container VAD smoke test, 141 backend tests and frontend E2E. Malware scanning remains a separate unfinished gate. Tracked in Linear as [MET-99](https://linear.app/metrotec/issue/MET-99).
- [PR #34 — Gate processing on GuardDuty malware scan results](https://github.com/mtecfix/voicestudiopro/pull/34): requires the exact S3 object version to have `GuardDutyMalwareScanStatus=NO_THREATS_FOUND` before dispatch/download; threat results are quarantined and failed/unsupported scans require manual review. Full Application CI and Secret scan passed, including cfn-lint, container smoke test, 158 backend tests and frontend E2E. GuardDuty is not enabled; it is a metered deployment decision requiring approval and a spending ceiling. Tracked in Linear as [MET-100](https://linear.app/metrotec/issue/MET-100).
- [PR #35 — Make consent revocation idempotent under concurrency](https://github.com/mtecfix/voicestudiopro/pull/35): handles the conditional-write race when duplicate revocation requests arrive concurrently and returns the durable winning revocation. Adds foreign-user revocation isolation and concurrency regression tests. Secret scan passed; Application CI is running. Tracked in Linear as [MET-101](https://linear.app/metrotec/issue/MET-101).
- [PR #36 — Fix segment QA completeness and test tenant boundaries](https://github.com/mtecfix/voicestudiopro/pull/36): adds negative tests proving foreign consent cannot create a session and foreign session QA cannot query assets. Also counts `MEDIA_QA_PASSED` as complete and maps failed/quarantined/manual-review media to retake-required; the worker's new states previously made successful segments disappear from the completeness report. CI is pending on the latest head. Tracked in Linear as [MET-102](https://linear.app/metrotec/issue/MET-102) and [MET-103](https://linear.app/metrotec/issue/MET-103).

The storage-isolation/security chain is #15 → #16 → #17 → #20 → #21 → #22 → #23. PRs #18 and #19 are independent documentation drafts. All remain unmerged and require review; passing CI does not replace security review or AWS integration validation.

### Important known gaps

- No live AWS deployment or verified end-to-end Cognito/S3 environment test.
- The main branch includes resumable upload, browser recovery, server-side container-signature checks and a four-segment completeness report. These are preliminary safeguards, not full media/acoustic QA.
- Browser recovery uses opt-in, user-scoped IndexedDB retention for pending audio, 24-hour expiry on next app open, a signed-in recovery panel, missing-part retry and explicit local-copy removal. Local copies are not separately encrypted and are cleared on sign-out when browser storage is available.
- Container validation checks bounded signatures for WebM, MP4, MPEG and WAV. It does not decode media, malware-scan it or assess speech presence.
- Dataset completeness reports coverage, pending, missing, retake and duplicate segment states; it is not acoustic QA.
- End-to-end checksum/integrity verification is not implemented.
- Uploaded media is checked for size, declared content type, object metadata and a bounded 64-byte container signature. It is not decoded, malware-scanned or assessed for speech presence.
- No asynchronous decoder-backed media QA, malware scanning, speech-presence analysis or full quarantine workflow.
- No complete retention, version-aware deletion, deletion verification or audit-event lifecycle.
- No provider-backed voice-profile provisioning or profile-management API.
- No video-provider job lifecycle, signed webhook processing, usage metering or cost confirmation.
- No production operational controls or approved controlled pilot.

### Immediate next steps

1. **Finish the storage-isolation/security PR chain.** Confirm corrected #22 CI and latest #23 CI; complete review and merge only in dependency order after security review.
2. **Close remaining authorization gaps.** Audit session status, asset creation, resume, completion, cancellation, reconciliation and consent routes; retain two-user negative tests and fail-closed persisted-key checks.
3. **Validate IAM and infrastructure.** Confirm the API role is limited to GetItem/PutItem/UpdateItem/Query and required S3 multipart/read actions; keep Scan and version-aware deletion on the separate reconciliation worker role. Run SAM validation and policy checks.
4. **Validate AWS safely.** Use a dedicated non-production environment for Cognito/JWT, DynamoDB and S3 integration tests. Do not deploy production.
5. **Complete decoder-backed media inspection.** Add bounded decoding, duration/codec/sample-rate/channel extraction, malware controls, quarantine and asynchronous acoustic QA. Existing signature checks are not full inspection.
6. **Complete consent revocation, retention, deletion verification and audit evidence.**
7. **Then implement provider-neutral voice profiles and approved provider integrations**, followed by agent runtime, talking-head video, metering and production operations.

### Rules for the agent

- Read the relevant code, tests, architecture docs and Linear issue before changing a feature.
- Make small, reviewable changes and add tests for each behavior changed.
- Report exact commits, commands, test results and known gaps. Never claim a check passed unless its result is visible.
- Keep user data private; never commit recordings, transcripts, consent or identity documents, credentials, production logs or account-specific configuration.
- Do not deploy production infrastructure, use live provider credentials/traffic, incur paid provider usage, merge unreviewed changes or launch publicly without explicit human approval.
- Treat consent as a required authorization boundary. Never implement non-consensual cloning, impersonation, deception or provider-safeguard bypasses.

**Current gate:** complete review and CI for PRs #15–#17, add the remaining cross-user authorization tests, and validate the AWS foundation in an isolated non-production environment. Do not begin live provider integration or production deployment until the media-safety, consent, tenant-isolation and operational release gates are met.

## Documentation
- [Product overview](docs/PRODUCT_OVERVIEW.md)
- [Market research](docs/MARKET_RESEARCH.md)
- [System architecture](docs/SYSTEM_ARCHITECTURE.md)
- [AWS operations](docs/AWS_OPERATIONS.md)
- [Cost model](docs/COST_MODEL.md)
- [Recording workflow](docs/RECORDING_WORKFLOW.md)
- [Audio processing and QA](docs/AUDIO_PROCESSING.md)
- [Voice profiles](docs/VOICE_PROFILES.md)
- [Provider integrations](docs/PROVIDER_INTEGRATIONS.md)
- [Video workflow](docs/VIDEO_SYNCHRONIZATION.md)
- [API specification](docs/API_SPECIFICATION.md)
- [Database schema](docs/DATABASE_SCHEMA.md)
- [Security and privacy](docs/SECURITY_AND_PRIVACY.md)
- [Deployment guide](docs/DEPLOYMENT_GUIDE.md)
- [Monitoring and recovery](docs/MONITORING_AND_RECOVERY.md)
- [Browser upload recovery](docs/UPLOAD_RECOVERY.md)
- [Implementation PR plan and external gates](docs/IMPLEMENTATION_PR_PLAN.md)
- [Decoder runtime decision](docs/DECODER_RUNTIME_DECISION.md)
- [Development roadmap](docs/DEVELOPMENT_ROADMAP.md)

```bash
npm install
npm run dev

# Run frontend unit tests
npm test

# Run browser E2E tests (installs Chromium once with the command below)
npx playwright install chromium
npm run test:e2e
```

Open the Vite URL in a supported browser. Microphone capture requires HTTPS or localhost and explicit browser permission.

## Current backend foundation

The same branch now includes an AWS SAM starter (`template.yaml`) with Cognito JWT authorization, API Gateway HTTP API, a private encrypted S3 bucket, DynamoDB metadata, and Lambda routes for recording-session creation and multipart upload intent/completion. See [infrastructure deployment notes](infrastructure/README.md) and the [API specification](docs/API_SPECIFICATION.md).

## Important limitations

The React app now includes an optional Cognito sign-in/sign-up/verification flow when the Vite Cognito environment variables are configured. With Cognito and the API base URL configured, the authorization screen creates a user-scoped, versioned consent record for the recording_capture purpose before continuing. Local-only development remains available when Cognito is not configured. The review screen can now upload captured segments to the authenticated recording session through the multipart upload client and short-lived S3 presigned URLs. Upload is user-initiated; local-only mode remains available when Cognito is not configured. The app now runs first-pass browser-local audio signal checks after capture (duration, peak/RMS level, clipping estimate and quiet-span estimate) and shows advisory findings in session review. The checks do not upload audio or send it to a third-party service; they are not speech recognition, a trained voice-activity detector, media-safety inspection, or provider acceptance. Server-side media inspection, checksum validation, quotas, asynchronous QA, full audit-event workflows, deletion, voice-provider provisioning and video-provider integration remain unimplemented. Consent records are application-level evidence and do not establish identity, legal capacity, ownership or provider-specific authorization. Do not use this as a production voice-data platform or upload real customer voice datasets yet.

### Optional Cognito configuration

Copy .env.example to .env.local and set the deployment outputs for the Cognito user pool, public app client, AWS region and API base URL. Use placeholders in committed files; never commit .env.local. When Cognito variables are absent or retain REPLACE_ placeholders, the app stays in local prototype mode. Cognito sign-in uses email and password; the initial screen supports registration and email confirmation. Configure any additional MFA or account-recovery requirements in the user pool before production use.

## Product and architecture documentation

See [docs/](docs/PRODUCT_OVERVIEW.md) for the product overview, market research, AWS/serverless architecture, cost model, recording workflow, [browser audio quality checks](docs/AUDIO_QUALITY_CHECKS.md), provider adapters, data model, security/privacy, deployment and roadmap.

## Security

Never commit voice recordings, transcripts, consent documents, credentials, actual AWS account identifiers, ARNs or production resource names. See [SECURITY.md](SECURITY.md).
