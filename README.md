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

**Start here before making more feature changes.** The first three pull requests form a stacked change set. Their latest recorded GitHub Actions runs passed, but that is not the same as complete integration or production validation.

### Immediate tasks
1. **Check PR #3** ([React capture foundation](https://github.com/mtecfix/voicestudiopro/pull/3)). Confirm its latest head and CI are still current. It is the base for the next two PRs.
2. **Check PR #4** ([session status endpoint](https://github.com/mtecfix/voicestudiopro/pull/4)). Its latest recorded head is `94aa6ba72bbeeb5dc8716d8a2b8e2ad217d6f525`. The Application CI and secret scan passed on that commit. Add tests for DynamoDB pagination, empty results, cross-user access, wrong-session assets and response-field allowlisting.
3. **Synchronize PR #5** ([multipart cancellation](https://github.com/mtecfix/voicestudiopro/pull/5)) with the latest PR #4 branch before relying on it. The last checked PR #5 head was 2 commits behind and 7 commits ahead of PR #4's latest head. Rebase or safely update the branch, resolve conflicts without dropping changes, then rerun CI and secret scanning.
4. **Harden upload lifecycle tests.** Cover concurrent cancellation, cancellation-versus-completion races, retries after S3 abort, DynamoDB update failures, S3 errors, and recovery from assets stuck in `COMPLETING` or `CANCELING`.
5. **Add reconciliation.** Design and test recovery that checks the real S3 multipart-upload and object state before changing DynamoDB lifecycle state. Do not assume a Lambda retry alone fixes a stuck state.
6. **Expand frontend verification.** Add unit/component tests and browser end-to-end coverage for recording, upload progress, cancellation and recovery. Current CI's frontend check is typecheck/build, not full browser testing.
7. **Validate AWS behavior safely.** Add integration coverage for Cognito/JWT authorization, DynamoDB conditional writes, S3 multipart operations and SAM/IAM configuration. Use a dedicated test environment; do not deploy to production.

### After the immediate gate
Continue in this order:
1. Recording projects, script library and segment/dataset model.
2. Resumable uploads and end-to-end media integrity checks.
3. Actual media inspection, speech-presence checks and dataset-quality scoring.
4. Consent revocation, retention, deletion and audit evidence.
5. Reusable voice-profile lifecycle.
6. Separate asynchronous video-job workflow, provider adapters and signed webhook handling.
7. Usage metering, quotas, security controls, operations and controlled-pilot readiness.

### Rules for the agent
- Read the relevant code, tests, architecture docs and Linear issue before changing a feature.
- Make small, reviewable changes and add tests for each behavior changed.
- Report exact commits, commands, test results and known gaps. Never claim a check passed unless its result is visible.
- Keep PRs stacked and branches synchronized. Do not force-push or rewrite shared history unless there is a safe, clearly justified procedure.
- Do not merge pull requests, deploy AWS infrastructure, use live provider credentials/traffic, incur paid provider usage, or launch publicly without explicit human approval.
- Treat consent as a required product and authorization boundary. Never implement non-consensual cloning, impersonation, deception or provider-safeguard bypasses.
- Do not commit recordings, voice samples, transcripts, consent or identity documents, credentials, real account identifiers, production logs or account-specific configuration.

**Current gate:** verify the PR stack, synchronize PR #5, and strengthen status/upload lifecycle tests before starting another major feature.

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
- [Development roadmap](docs/DEVELOPMENT_ROADMAP.md)

```bash
npm install
npm run dev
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
