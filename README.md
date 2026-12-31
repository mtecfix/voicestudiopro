# VoiceStudio Pro

A consent-first, provider-neutral voice capture and profile-management platform for AI video workflows.

## Current implementation

The `feat/react-mvp-foundation` branch contains the first React + TypeScript browser prototype:
- Explicit speaker authorization screen.
- Microphone setup and permission handling.
- Guided segment-based recording.
- Local playback and retakes.
- Session review and responsive styling.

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
- Frontend audio-quality unit tests, a Playwright browser E2E foundation, backend unit tests, and GitHub Actions for frontend typecheck/build, both frontend test layers, backend tests and secret scanning (the browser suite is being added in the current open PR).

The latest checked CI on PR #8 succeeded, including the Vitest audio-quality suite and backend/secret checks. PR #7 (upload completion reconciliation), PR #8 (frontend unit tests), and the browser E2E work are open pull requests and are not yet merged into main. The Playwright suite uses synthetic browser media mocks; it does not test real microphone hardware, deployed Cognito, AWS, or provider services. Backend tests cover request validation, consent checks, safe session status, upload cancellation, race cases and infrastructure-template safeguards.

### Important known gaps

- Browser E2E and frontend unit-test suites are implemented in open PRs #8 and #9; they are not part of `main` until merged.
- No live AWS deployment or verified end-to-end Cognito/S3 environment test.
- PR #7 adds scheduled recovery for stale upload completions; PR #10 adds stale cancellation recovery. Both remain separate review branches until merged.
- PR #11 adds a backend resume endpoint, refreshes presigned URLs for missing parts, and makes S3's part list authoritative during completion.
- PR #12 adds opt-in, user-scoped IndexedDB retention for pending audio, 24-hour expiry on next app open, a signed-in recovery panel, missing-part retry, and explicit local-copy removal. Local copies are not separately encrypted and are cleared on sign-out when browser storage is available.
- PR #13 adds bounded server-side signature checks for WebM, MP4, MPEG and WAV during completion and stale-completion recovery. It does not decode or malware-scan media.
- PR #14 (this branch, stacked on PR #13) adds an authenticated four-segment completeness report and displays coverage, pending, missing, retake and duplicate segment states. It explicitly does not claim acoustic QA.
- End-to-end checksum/integrity verification is not implemented.
- Uploaded media is checked for size, declared content type, object metadata and a bounded 64-byte container signature. It is not decoded, malware-scanned or assessed for speech presence.
- No asynchronous decoder-backed media QA, malware scanning, speech-presence analysis or full quarantine workflow.
- No complete retention, version-aware deletion, deletion verification or audit-event lifecycle.
- No provider-backed voice-profile provisioning or profile-management API.
- No video-provider job lifecycle, signed webhook processing, usage metering or cost confirmation.
- No production operational controls or approved controlled pilot.

### Immediate next steps

1. **Review the stacked PRs in dependency order.** PR #7 is the base for #10; PR #8 is the base for #9. PR #11 is stacked on #10. Merge only after reviewing each PR and its passing CI.
2. **Validate browser-side upload recovery in a real browser.** PR #12 has unit tests for IndexedDB ownership/expiry and missing-part upload logic; add E2E coverage for page reload, signed-in account isolation, interrupted network requests, expired URLs, consent revocation and discard behavior.
4. **Validate AWS safely.** Run SAM lint/validation and least-privilege checks; then use a dedicated non-production environment for Cognito/JWT, DynamoDB and S3 integration tests. Do not deploy production.
5. **Complete decoder-backed media inspection.** Add bounded decoding, duration/codec/sample-rate/channel extraction, malware controls, quarantine and asynchronous acoustic QA. The current signature and completeness checks are preliminary only.
6. **Complete consent revocation, retention, deletion and audit evidence.**
7. **Only then implement provider-neutral voice profiles and approved provider integrations**, followed by video jobs, metering and production operations.

### Rules for the agent

- Read the relevant code, tests, architecture docs and Linear issue before changing a feature.
- Make small, reviewable changes and add tests for each behavior changed.
- Report exact commits, commands, test results and known gaps. Never claim a check passed unless its result is visible.
- Keep user data private; never commit recordings, transcripts, consent or identity documents, credentials, production logs or account-specific configuration.
- Do not deploy production infrastructure, use live provider credentials/traffic, incur paid provider usage, merge unreviewed changes or launch publicly without explicit human approval.
- Treat consent as a required authorization boundary. Never implement non-consensual cloning, impersonation, deception or provider-safeguard bypasses.

**Current gate:** review the stacked upload-reliability and test PRs in dependency order, validate the new browser recovery flow in E2E tests, and validate the AWS foundation in an isolated non-production environment before beginning provider integrations.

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


## Current implementation handoff — 2026-12-31

### Active review stack

- **PR #43**: post-scan-only media reads. This is the base for the current reconciliation work.
- **PR #48**: rebased exact-version reconciliation. It removes reconciler raw-object reads, uses exact-key S3 version listings, and deletes every exact-key version and delete marker during consent cleanup. Its first backend CI run exposed one retry-semantics regression in `test_revocation_cleanup_retries_s3_delete_failure`. The implementation was corrected in commit `54ef1a95b4d954763dc04f1aab14bd1646a9e85b`: malformed/ambiguous version state is marked MANUAL_REVIEW, while transient AWS failures propagate so the scheduled reconciler can retry. A fresh CI run on that commit is still required.
- **PR #50**: current handoff, indexed reconciliation design, and operating-cost guardrails. This supersedes the stale cost-only PR #49 branch.
- **PR #51**: focused regression test for retrying transient S3 deletion failures. Its CI result has not yet been observed.
- **PR #47**: original indexed reconciliation design proposal; its design is included in PR #50 as `docs/INDEXED_RECONCILIATION_DESIGN.md`.

### Next engineering sequence

1. Get fresh backend, frontend, container-build, and secret-scan CI on the latest PR #48 head. Fix every failure before implementation proceeds.
2. Keep scan-based reconciliation authoritative while adding GSI1 work keys and GSI2 owner-scoped consent-to-assets keys. Do not switch off Scan until a resumable backfill and scan/index parity evidence show that older and terminal assets are discoverable.
3. Add state-transition tests proving index membership is atomic: recoverable states add work keys; terminal states remove them; revocation work remains discoverable until cleanup is verified or explicitly placed in manual review.
4. Add bounded, paginated index queries, stable invocation cutoff, item/time budgets, retry backoff, and consumed-capacity/oldest-work telemetry.
5. Compare scan and index candidates in shadow mode using synthetic fixtures, including multiple historical S3 versions and cross-owner consent IDs.
6. Only after CI and non-production parity, remove Scan permission in a separate reviewed step. AWS deployment/index creation requires explicit account, region, stack and spend approval.

### Cost and safety gates

- Treat cost per successful generated audio minute as the primary variable-cost metric.
- Preserve per-user and global quotas, bounded retries/runtime/concurrency, scale-to-zero GPU inference, and per-job cost attribution.
- Do not enable GuardDuty Malware Protection, create AWS resources, deploy, or start paid inference without explicit approval and a spending ceiling.
- Do not merge unreviewed PRs. No local test run is claimed unless commands and results are recorded by an execution environment.
