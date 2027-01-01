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

**Use this section as the current handoff; older PR numbers and steps below this point in the repository history are superseded.** The current upload/reconciliation work is being developed as a reviewable PR stack. None of these PRs has been merged or deployed.

### Current PR stack

| PR | Scope | Current status |
|---|---|---|
| [#43](https://github.com/mtecfix/voicestudiopro/pull/43) | Post-scan-only media reads and exact completed S3 version handling | Open base branch |
| [#48](https://github.com/mtecfix/voicestudiopro/pull/48) | Rebased exact-version reconciliation and version-aware consent cleanup | Open; review with #51 |
| [#51](https://github.com/mtecfix/voicestudiopro/pull/51) | Regression test: transient S3 delete errors must remain retryable | Application CI and secret scan passed |
| [#52](https://github.com/mtecfix/voicestudiopro/pull/52) | Owner-scoped consent-to-assets GSI2 schema and asset write | Application CI and secret scan passed |
| [#53](https://github.com/mtecfix/voicestudiopro/pull/53) | Sparse GSI1 reconciliation work index schema and asset keys | Application CI and secret scan passed |
| [#54](https://github.com/mtecfix/voicestudiopro/pull/54) | Atomic GSI1 asset-key maintenance across upload, dispatch, cancel and cleanup states | Application CI and secret scan passed |
| [#55](https://github.com/mtecfix/voicestudiopro/pull/55) | GSI1 consent-revocation work keys and retry lifecycle | Application CI and secret scan passed |
| [#56](https://github.com/mtecfix/voicestudiopro/pull/56) | Dry-run-first, resumable GSI1 backfill utility and documentation | Application CI and secret scan passed |
| [#57](https://github.com/mtecfix/voicestudiopro/pull/57) | Read-only GSI1 shadow parity audit | Application CI and secret scan passed on code commit `6bc285b`; latest README-only update has no new code changes |
| [#58](https://github.com/mtecfix/voicestudiopro/pull/58) | Bounded, exact-key S3 version/delete-marker cleanup with retryable batch-budget exhaustion | Application CI and secret scan passed on `0a86694` |
| [#59](https://github.com/mtecfix/voicestudiopro/pull/59) | Dry-run-first, resumable GSI2 consent-to-assets backfill utility | Application CI and secret scan passed on `1efea13` |
| [#61](https://github.com/mtecfix/voicestudiopro/pull/61) | Read-only GSI2 shadow audit, including legacy and terminal assets | Application CI and secret scan passed on `deac1b4` |
| [#62](https://github.com/mtecfix/voicestudiopro/pull/62) | Controlled non-production backfill and parity validation runbook | Application CI and secret scan passed on `53e1e34` |
| [#63](https://github.com/mtecfix/voicestudiopro/pull/63) | Acknowledge terminal malware inspection SQS redeliveries without repeated media reads | CI pending |

The docs-only [PR #50](https://github.com/mtecfix/voicestudiopro/pull/50) separately captures the indexed-reconciliation design and operating-cost guardrails. It is not part of the current code stack. PR #49 is superseded by #50. Older reconciliation branches based on the diverged PR #44 should not be used as the implementation base.

### What the reconciliation index does

- GSI1 asset work is present only while an asset has an automated action pending: `UPLOAD_PENDING`, `CANCELING`, `COMPLETING`, or `UPLOADED` with inspection dispatch still `PENDING`.
- GSI1 revocation work remains present while cleanup is `REQUESTED`, `PROCESSING`, or `MANUAL_REVIEW`; it is removed when cleanup is `COMPLETE`.
- GSI2 maps a user's consent record to its assets so revocation cleanup can find old and terminal assets.
- The backfill tool in PR #56 is dry-run by default, bounded by item/page limits, resumable with a checkpoint, and uses conditional updates so concurrent lifecycle transitions win.
- The PR #57 shadow audit is read-only. It compares lifecycle-derived expected GSI1 membership from a table scan against both GSI1 partitions, reports pagination completeness and consumed capacity, and refuses to claim parity when bounded reads are incomplete or records are malformed.
- PR #59 adds a separate GSI2 backfill because legacy assets may predate the GSI2 write path. It derives each asset's consent association from its strongly-read session record, uses conditional writes, and is dry-run by default. It does not enable GSI2 runtime reads.
- PR #61 adds a read-only GSI2 shadow audit. It scans every ASSET lifecycle state, derives expected consent from a strongly consistent session read, checks malformed/mismatched associations, queries expected and existing consent partitions, and reports missing, unexpected and wrong-key entries plus read-capacity totals. Bounded/incomplete runs cannot claim parity.\n- PR #62 documents the gated non-production run sequence, separate write approval, stop conditions, evidence retention and capacity/cost worksheet. It does not authorize or perform AWS operations.\n- PR #63 fixes a worker redelivery gap: malware-terminal assets (QUARANTINED and MALWARE_SCAN_REVIEW) are acknowledged idempotently after the persisted owner/session/object-version tuple is verified, without re-reading tags or downloading media.

### Current safety and cost gates

- **The scan-based reconciler remains authoritative.** No runtime GSI query or scan removal is implemented.
- Existing records still need a resumable backfill, followed by repeated read-only shadow audits across multiple reconciliation cycles and controlled state transitions before any cutover.
- PR #57 CI passed (Application CI and Secret scan) on implementation commit `6bc285b`. PR #61 also passed Application CI (backend SAM lint, worker-container build/smoke test, Lambda dependency install, Python compile/tests; frontend typecheck/build, unit tests and Playwright E2E) and Secret scan on `deac1b4`. These are code-validation results only; no AWS shadow audit has been run.
- GSI projection and write amplification have storage/write costs. Measure them in an approved non-production environment before deciding whether `ALL` projection is justified.
- Do not enable GuardDuty Malware Protection, run a paid GPU/provider job, create AWS resources, or deploy without explicit account/region, role, spend ceiling and approval.
- Do not merge unreviewed PRs. CI results are recorded per PR above; no local test run is claimed. PR #63 specifically adds a regression guard for terminal malware-state redeliveries.
- Keep all test media synthetic. Do not upload real customer voice data until consent, retention, deletion, audit and production controls are complete.

### Next implementation steps

1. Review PRs #56 and #57, including conditional-write races, audit completeness and cost behavior.
2. In an explicitly approved non-production AWS environment, dry-run and review the backfill, then apply it with a bounded checkpointed run.
3. Run the read-only shadow audit repeatedly after propagation intervals and across controlled lifecycle transitions; retain the scan as fallback.
4. Measure scan versus GSI read/write cost, index storage, throttling and hot-partition behavior before proposing runtime query cutover in a separate PR.
5. Review PR #58's bounded cleanup behavior and CI. It caps each invocation at ten batches of up to 1,000 exact-key versions/delete markers, using S3 multi-object deletion to reduce request overhead; excess work and partial delete failures remain retryable and cannot be marked complete.
6. Review PR #59's GSI2 backfill dry-run output in approved non-production; after apply, add a separate GSI2 parity audit before any revocation lookup cutover.
7. Continue production gates: malware scan configuration, acoustic QA acceptance corpus, retention/deletion verification, audit evidence, workspace authorization, FFmpeg licensing review and non-production AWS integration tests.

## Documentation

- [Reconciliation index backfill](docs/RECONCILIATION_INDEX_BACKFILL.md)
- [Reconciliation index shadow audit](docs/RECONCILIATION_INDEX_SHADOW_AUDIT.md)
- [Consent asset index backfill](docs/CONSENT_ASSET_INDEX_BACKFILL.md)
- [Consent asset index shadow audit](docs/CONSENT_ASSET_INDEX_SHADOW_AUDIT.md)
- [Exact-version consent cleanup](docs/EXACT_VERSION_CLEANUP.md)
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
