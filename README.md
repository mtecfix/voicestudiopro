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

Current open draft PRs (checked 2026-12-30):
- PRs #15–#32 are merged into `main`. They establish owner-scoped storage and upload authorization, reconciliation-key validation, narrow API IAM, SAM template validation, the versioned media-inspection contract, bounded FFmpeg worker, SQS wiring, exact-version consent-revocation cleanup and the worker runtime.
- [PR #33 — Add speech-presence and acoustic QA](https://github.com/mtecfix/voicestudiopro/pull/33): open draft based on `main`; adds WebRTC VAD, silence/clipping metrics and requires acoustic QA to pass before assets become eligible. Thresholds remain provisional and need a consented evaluation corpus. CI passed on the reviewed commit. Tracked in Linear as [MET-99](https://linear.app/metrotec/issue/MET-99).
- [PR #34 — Gate processing on GuardDuty malware scan results](https://github.com/mtecfix/voicestudiopro/pull/34): open draft stacked on #33; requires the exact S3 object version to have `GuardDutyMalwareScanStatus=NO_THREATS_FOUND` before dispatch/download; threats are quarantined and failed/unsupported scans require manual review. CI passed. GuardDuty is not enabled and this PR only consumes scan tags; it does not provision the GuardDuty protection plan or an S3 tag-based access-control (TBAC) bucket policy. Enable post-scan tagging **before** new objects are uploaded; AWS notes that enabling it after upload does not tag already-uploaded objects and that tagging has an associated cost ([tagging setup](https://docs.aws.amazon.com/guardduty/latest/ug/enable-malware-protection-s3-bucket.html), [managed tags](https://docs.aws.amazon.com/guardduty/latest/ug/monitor-enable-s3-object-tagging-malware-protection.html)). Before deployment, review every principal with object-read access and decide whether TBAC should deny reads until the exact object version is clean; account for the API's bounded pre-scan signature read. Enabling GuardDuty is a metered deployment decision requiring approval and a spending ceiling. Tracked in Linear as [MET-100](https://linear.app/metrotec/issue/MET-100).
- [PR #35 — Make consent revocation idempotent under concurrency](https://github.com/mtecfix/voicestudiopro/pull/35): open draft stacked on #34; handles concurrent duplicate revocation requests and returns the durable winning revocation. Adds foreign-user revocation isolation and concurrency regression tests. CI passed. Tracked in Linear as [MET-101](https://linear.app/metrotec/issue/MET-101).
- [PR #36 — Fix segment QA completeness and test tenant boundaries](https://github.com/mtecfix/voicestudiopro/pull/36): open draft stacked on #35; adds foreign-consent/session isolation tests and makes `MEDIA_QA_PASSED` the completed state. Its initial backend CI failed because three fixtures still expected `UPLOADED` to mean complete.
- [PR #37 — Align session QA fixtures with asynchronous media states](https://github.com/mtecfix/voicestudiopro/pull/37): open draft stacked on #36; updates fixtures to the worker's actual state machine and adds pending-upload coverage. Backend, frontend and secret-scan checks passed.
- [PR #38 — Make latest segment attempt authoritative in QA report](https://github.com/mtecfix/voicestudiopro/pull/38): open draft stacked on #37; makes the newest attempt determine segment completeness so an older successful recording cannot mask a pending or failed retake. Adds regression tests for pending, failed and successful newer attempts. Backend, frontend and secret-scan checks passed.
- [PR #40 — Grant API access to exact uploaded S3 versions](https://github.com/mtecfix/voicestudiopro/pull/40): open draft stacked on #38; adds `s3:GetObjectVersion` to the recording API role because upload completion reads a specific version when validating the bounded media header. Backend, frontend and secret-scan checks passed.
- [PR #41 — Grant reconciler access to exact uploaded S3 versions](https://github.com/mtecfix/voicestudiopro/pull/41): open draft stacked on #40; adds the same version-specific read action to the scheduled reconciler, which uses the shared exact-version header reader when recovering stale multipart completions. Backend, frontend and secret-scan checks passed.
- [PR #39 — Refresh README implementation handoff](https://github.com/mtecfix/voicestudiopro/pull/39): separate documentation-only draft based on `main`; application CI and secret scan passed on the prior revision; checks for the latest handoff update are pending.

The active code review chain is #33 → #34 → #35 → #36 → #37 → #38 → #40 → #41. PR #39 is a separate documentation branch. All are open drafts and must be reviewed in dependency order where stacked. Passing CI is not a substitute for security review, acoustic-threshold evaluation or non-production AWS integration. PRs #18 and #26 are merged documentation updates; PR #19 remains separate from this implementation chain.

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

1. **Review the active PR chain #33–#38 in dependency order.** PRs #33–#35 and #37–#38 have passing CI; PR #36's original commit has the three fixture failures addressed by stacked PR #37. Do not merge without human review.
2. **Complete security review of tenant boundaries and IAM.** Static review has now traced the API, reconciler, malware-gate and worker AWS SDK calls against the SAM role policies. PRs #40 and #41 close the concrete exact-version read permission gaps in the API and reconciler. No additional missing action was confirmed in this pass: the worker's exact-version read/tagging and DynamoDB transaction actions, reconciler scan/list/delete/abort actions, API multipart actions, and SQS send/consume wiring are represented. Still verify deployed effective permissions and actual calls in an isolated AWS environment; static review cannot validate organization SCPs, bucket policies, KMS policies or service-generated event-source permissions.
3. **Evaluate malware-gate deployment prerequisites.** GuardDuty Malware Protection for S3 and post-scan tagging are not enabled by these code changes. Configure tagging before uploads; enabling it later does not backfill tags on existing objects. Review whether S3 TBAC is required to prevent reads by every principal until an object version is clean, and test how that policy interacts with the API's pre-scan bounded signature read. Confirm bucket versioning, protection-plan health, exact-version scan-tag behavior, event/retry handling, quarantine access and costs.
4. **Validate AWS safely only after explicit authorization.** Use a dedicated non-production account/role, named region and stack, approved spending ceiling and cleanup plan for Cognito/JWT, DynamoDB, versioned S3, SQS/DLQ, GuardDuty and worker integration tests. Do not deploy production.
5. **Evaluate acoustic QA thresholds.** Build a consented, representative evaluation corpus and measure VAD/silence/clipping false positives before treating provisional thresholds as product acceptance criteria.
6. **Complete retention, deletion verification and audit evidence**, then move to provider-neutral voice profiles and approved provider integrations, followed by agent runtime, talking-head video, metering and production operations.

### Rules for the agent

- Read the relevant code, tests, architecture docs and Linear issue before changing a feature.
- Make small, reviewable changes and add tests for each behavior changed.
- Report exact commits, commands, test results and known gaps. Never claim a check passed unless its result is visible.
- Keep user data private; never commit recordings, transcripts, consent or identity documents, credentials, production logs or account-specific configuration.
- Do not deploy production infrastructure, use live provider credentials/traffic, incur paid provider usage, merge unreviewed changes or launch publicly without explicit human approval.
- Treat consent as a required authorization boundary. Never implement non-consensual cloning, impersonation, deception or provider-safeguard bypasses.

**Current gate:** review the open PR chain #33–#38 and #40–#41 in dependency order, resolve the S3 pre-scan read/TBAC architecture, evaluate acoustic thresholds using a consented corpus, and authorize an isolated non-production AWS validation plan. Do not begin live provider integration or production deployment until the media-safety, consent, tenant-isolation and operational release gates are met.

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
