# VoiceStudio Pro

A provider-neutral platform for guided voice capture, recording-quality assessment, reusable voice-profile management, and integration with AI video-generation services.

**Status:** product and architecture specification. This repository is a documentation baseline, not a deployed service or finished application.

## Product intent
VoiceStudio Pro guides a person through recording their own voice (or a voice they are explicitly authorized to use), evaluates the dataset, creates a reusable provider-backed voice profile, and makes that profile available to supported AI video workflows.

## MVP principles
- React + TypeScript guided recording experience.
- Explicit, versioned speaker authorization and provider-use disclosure.
- Browser microphone calibration, segment capture and retakes.
- Objective audio QA and dataset completeness feedback.
- Private AWS media storage and profile lifecycle management.
- Provider-neutral adapters for voice and video services.
- Serverless-first AWS design; no always-on GPU in the MVP.
- Auditable asynchronous processing, deletion and usage controls.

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

## Proposed stack
React/TypeScript; S3 + CloudFront; Cognito; API Gateway HTTP API; Lambda; S3 private media storage; SQS; Step Functions; DynamoDB; EventBridge; CloudWatch; Secrets Manager. Use MediaConvert or on-demand Fargate for heavier media tasks. External voice/video providers are accessed only through backend adapters.

## Safety boundary
Only use a speaker's voice with informed authorization and in accordance with provider policies. Do not support non-consensual cloning, impersonation, deception, or bypassing provider identity checks.

## Public repository rule
Never commit voice recordings, generated voice samples, transcripts, consent documents, identity documents, credentials, real AWS account identifiers, ARNs, bucket/table/queue names, production logs, or account-specific configuration. See [SECURITY.md](SECURITY.md).

## Limitations
Provider capabilities, pricing, API entitlements and data policies change. Verify them directly before implementation or procurement. No AWS resources or provider credentials are configured by this repository.
