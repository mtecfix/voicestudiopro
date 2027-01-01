# Implementation PR Plan

This plan sequences implementation from the current upload foundation through a controlled pilot. It is deliberately split into reviewable pull requests. A PR is not complete merely because it is open: required CI, code review, and environment-specific validation must pass.

## Current implementation review chain

The historical PR #7–#24 plan below records the original sequencing. The current active security work is a separate stacked chain; do not merge a child before its base.

| PR | Scope | Dependency | Current gate |
|---|---|---|---|
| #33 | Acoustic QA: speech presence, silence and clipping | #32 / main | Provisional thresholds; review and CI |
| #34 | GuardDuty exact-version scan-tag gate | #33 | Review and CI; GuardDuty plan not enabled |
| #35 | Consent-revocation concurrency/idempotency | #34 | Review and CI |
| #36 | Session QA completeness and tenant boundaries | #35 | Review; original CI failure remains relevant |
| #37 | Align asynchronous QA fixtures and edge cases | #36 | CI passed on its recorded head |
| #38 | Latest segment attempt authoritative in QA report | #37 | CI passed on its recorded head |
| #39 | README/handoff refresh | main | Separate documentation PR; review and CI |
| #40 | API exact-version IAM permission | #38 | CI passed on its recorded head |
| #41 | Reconciler exact-version IAM permission | #40 | CI passed on its recorded head |
| #42 | Document pre-scan S3 read boundary | #41 | Documentation design; no AWS changes |
| #43 | Remove API pre-scan reads; worker-side signature validation | #42 | CI passed on the checked head |
| #44 | Reconciler exact-version listing; remove pre-scan reads | #43 | Latest fixes require CI confirmation |
| #45 | GuardDuty TBAC bucket-policy design and test gate | #44 | Documentation only; no policy or GuardDuty activation |

PR #33–#44 are an ordered review chain. PR #39 is a separate README documentation branch based on main and is not a dependency of the security chain. CI statements are commit-specific; a prior green run does not validate later commits.

## Remaining implementation sequence

### PR #13 — Bounded server-side media signature validation
- Read only the first 64 bytes from S3 after multipart completion.
- Check the WebM EBML, MP4 ftyp, MPEG/ID3 and WAV RIFF/RF64 signatures against the declared content type.
- Apply the same checks during stale completion reconciliation so recovery cannot bypass validation.
- Mark mismatched files REJECTED_FORMAT and keep them private; add synthetic fixtures and transient-read retry tests.

**Exit:** malformed or mismatched file headers cannot become UPLOADED. This is not decoding, malware scanning or speech QA.

### PR #14 — Dataset segment completeness report
- Add an authenticated report for the four required guided segment IDs.
- Count only uploaded assets toward coverage and separately report pending, missing, rejected/retake and duplicate segments.
- Return an explicit READY_FOR_AUDIO_QA state only when all required segments are uploaded.
- Display coverage and retake guidance in the browser after upload/resume.
- Add owner-isolation, duplicate, pagination and state-mapping tests.

**Exit:** users and downstream workflows can determine whether all required capture segments exist. This report does not evaluate acoustic quality, media duration or provider acceptance.

### PR #15 — Asynchronous decoder-backed media inspection runtime
- Add an S3 ObjectCreated -> EventBridge -> SQS -> isolated worker workflow with a dead-letter queue and bounded retries.
- Resolve each object to its owner/session/asset record using the exact raw/{owner}/{session}/{asset} key.
- Re-check consent, object version, metadata and state before decoding.
- Extract duration, codec, sample rate and channels under strict resource limits.
- Enforce per-asset byte, duration, stream-count and decode-time limits.
- Run decoding in an isolated runtime; never decode untrusted uploads in the public API Lambda.
- Produce compact QA metadata only; never log or persist raw waveforms/transcripts by default.
- Prevent any downstream profile/provider workflow from consuming an asset until inspection is complete.
- Add event replay, duplicate-event, malformed media, DLQ and least-privilege IAM tests.

**Decision needed before implementation:** select the decoder runtime (container-based Fargate task, managed MediaConvert workflow, or an approved Lambda layer), target AWS region, expected throughput, and monthly cost ceiling. A header-only parser is not a substitute for this PR.

**Exit:** every completed upload enters a durable, decoder-backed inspection state; duplicate or early S3 events cannot corrupt the asset lifecycle.

### PR #16 — Acoustic dataset QA and retake guidance
- Aggregate per-asset technical QA and required-segment coverage.
- Add deterministic completeness, duration, level, clipping, silence and speech-presence findings.
- Define configurable thresholds separately from provider-specific acceptance rules.
- Expose an authenticated QA report API and actionable browser remediation.
- Test missing segments, duplicate assets, inconsistent levels and partial failures.

**Exit:** the user can see why a dataset is or is not ready, without the app claiming a provider acceptance guarantee.

### PR #17 — Consent lifecycle, retention and deletion evidence
- Add append-only audit events for consent, upload, access, revocation, deletion and provider actions.
- On revocation, block new uploads/resumes/submissions and schedule deletion of source/derived objects.
- Track version-aware S3 deletion, retries, verification and terminal outcomes.
- Add configurable retention/expiry and a user-facing deletion status.
- Add cross-owner and race-condition tests.

**Decision needed:** approved consent wording/purposes, applicable jurisdictions, retention period, backup treatment, and any provider-specific retention/deletion commitments. The code can implement a configurable framework, but must not invent legal policy.

### PR #18 — Non-production AWS integration validation
- Add SAM lint/validate and template policy checks to CI.
- Provision an isolated test stack and run Cognito JWT, DynamoDB, S3 multipart, SQS, EventBridge, DLQ, revocation and deletion integration tests.
- Add deployment outputs and a teardown runbook; keep test media synthetic.
- Capture evidence of IAM, CORS, encryption, lifecycle and alarm behavior.

**Blocked on:** a user-approved AWS account/role, region, stack naming, budget ceiling and permission to deploy/delete a non-production stack. No production deployment is included.

### PR #19 — Provider-neutral voice-profile lifecycle
- Add profile/session ownership and consent-purpose checks.
- Implement profile state machine, disable, deletion-pending and audit transitions.
- Add provider adapter interface and fake provider contract tests.
- Keep profile creation behind an explicit user confirmation and a validated QA dataset.
- Do not store vendor credentials or vendor-specific payloads in the browser.

**Exit:** a provider-independent lifecycle is testable with a fake adapter.

### PR #20 — First voice-provider adapter
- Implement one selected provider's create/read/disable/delete flows, error normalization, idempotency, webhook verification and usage accounting.
- Add policy/consent checks and provider deletion reconciliation.
- Keep credentials in Secrets Manager and add contract tests using synthetic fixtures.

**Blocked on:** user selection of the first provider and plan, confirmation of supported use cases, current vendor terms/identity verification requirements, processing region and budget. Do not make paid API calls before approval.

### PR #21 — Provider-neutral video-job orchestration
- Add job state machine, idempotency keys, profile compatibility checks, cancellation and output registration.
- Use Step Functions/SQS for long-running operations and a normalized webhook/reconciliation contract.
- Add fake-provider and duplicate-event tests.

### PR #22 — First video-provider adapter and explicit cost confirmation
- Implement the selected provider's submit/status/cancel/webhook flow.
- Show a reliable estimate and require explicit confirmation before billable submission.
- Add provider usage reconciliation and prevent blind resubmission after ambiguous timeouts.

**Blocked on:** provider choice, API plan, target video formats/quality, pricing/usage model and budget policy.

### PR #23 — Metering, quotas and cost controls
- Add per-user limits for storage, duration, profiles and generated minutes.
- Record provider usage, retries and AWS workflow metrics.
- Add budget alerts, anomaly alarms, concurrency limits and idempotent billing records.
- Add tests for quota races and ambiguous provider acceptance.

### PR #24 — Controlled-pilot and production-readiness gate
- Complete threat model, privacy/accessibility review, penetration testing and load/failure testing.
- Verify retention/deletion including provider and backup behavior.
- Add operational dashboards, alerts, runbooks, incident response, support process and rollback.
- Confirm terms, privacy disclosures, consent and provider policies are current.

**Blocked on:** human security/legal review, approved vendor terms, verified non-production evidence, and explicit production-launch authorization.


### PR #42 — Remove pre-scan application object-read access

- Replace API pre-scan `HeadObject` and bounded object-body signature reads with validation from persisted upload intent, authoritative multipart part listings, and the `CompleteMultipartUpload` response's exact VersionId.
- Replace reconciler pre-scan `HeadObject`/body reads with paginated, exact-key S3 object-version listing. Fail closed on ambiguous version history; preserve exact-version deletion.
- Move signature/content-type validation into the isolated inspection worker after it confirms the exact version has a clean GuardDuty scan tag and downloads that version.
- Remove raw-object read actions from API and reconciler roles; use narrowly prefix-scoped `s3:ListBucketVersions` for recovery. Keep exact-version object reads only on the worker role.
- Add template and behavior regression tests for no pre-scan reads, version recovery, ambiguous histories, and worker-side signature validation.

**Exit:** no API or reconciler code path retrieves raw object bytes before malware scan; only the isolated worker downloads an exact version after a clean scan tag. S3 TBAC remains a separate deployment policy gate and must be validated with GuardDuty in an authorized non-production account before enabling.

**Design:** [S3 malware-scan read boundary](S3_MALWARE_READ_BOUNDARY.md).

## Rules across all PRs

- Keep synthetic test media only. Never commit recordings, transcripts, identity documents, credentials or production logs.
- Treat all browser input, S3 objects, provider payloads and webhooks as untrusted.
- Keep consent and ownership checks server-side on every asset/profile/job operation.
- Use conditional state transitions and idempotency for retries and event delivery.
- Do not claim decoding, malware scanning, provider QA or deletion verification until implemented and evidenced.
- Do not deploy production, call paid provider APIs, merge unreviewed changes or launch publicly without explicit approval.


## Current security-chain implementation notes

### PR #43 — Post-scan-only raw media reads

- The recording API validates multipart part numbers and total size from S3 `ListParts` results and persists the exact version returned by `CompleteMultipartUpload`.
- API no longer uses `HeadObject` or ranged `GetObject` to inspect raw bytes before scanning.
- Worker validates the downloaded local file signature after the exact version has a clean malware-scan tag and before decoder invocation.
- Worker container packaging includes the signature-validation module.

**Exit:** checked GitHub Actions run passed on the recorded PR #43 head. Recheck if the branch receives further commits.

### PR #44 — Reconcile versions without pre-scan reads

- Recover stale multipart completion using paginated `ListObjectVersions`, exact-key filtering, and one unambiguous latest non-delete-marker version.
- Fail closed on malformed, ambiguous, or incomplete version listings.
- Use exact version IDs for cancellation and revocation cleanup; remove reconciler object-read IAM actions and unversioned deletion.
- Validate listed object size against persisted upload intent.

**Exit:** current branch head must pass backend, frontend, container smoke/build, and secret-scan CI. The latest observed workflow was running on an earlier branch commit; do not treat it as validation of later fixes.

### PR #45 — GuardDuty TBAC policy gate (design only)

- Document the AWS-supported read-deny and scan-tag-integrity policy pattern.
- Require a dedicated GuardDuty scan role. Do not exempt the API, reconciler, or inspection worker from the pre-scan read deny.
- Define exact-version tests for missing, pending, clean, threat, unsupported, access-denied, failed, and mismatched-version tags.
- Preserve fail-closed behavior when tags are absent or cannot be read.
- Keep deployment, GuardDuty plan creation, object tagging, and associated costs behind explicit non-production authorization and a spending ceiling.

**Design:** [GuardDuty TBAC policy gate](GUARDDUTY_TBAC_POLICY_GATE.md).

**Exit:** approved non-production integration evidence demonstrates GuardDuty can scan/tag while application roles cannot retrieve raw bytes before clean status. No bucket policy is deployed by the documentation PR.
