# Implementation PR Plan

This plan sequences implementation from the current upload foundation through a controlled pilot. It is deliberately split into reviewable pull requests. A PR is not complete merely because it is open: required CI, code review, and environment-specific validation must pass.

## Operating cost is a launch requirement

PR #46 adds `docs/OPERATING_COST_MODEL_AND_GUARDRAILS.md`. This is a required planning input for implementation, not a post-launch optimization. Do not enable paid voice inference, GPU capacity, or GuardDuty malware scanning until workload assumptions, dated provider pricing, an owner-approved spend ceiling, quotas, and billing alerts are documented.

The next cost-sensitive engineering work, after the active storage/IAM chain is validated, is:
1. Replace the five-minute full-table reconciliation scan with a sparse, indexed, bounded query for work that genuinely needs reconciliation. Preserve consent-revocation cleanup semantics; do not simply filter terminal assets out of cleanup.
2. Add per-user and global limits for uploaded minutes, concurrent media jobs, generated minutes, and regeneration frequency before enabling self-service paid inference.
3. Add per-job cost attribution (job type, input/output duration, provider/model, compute class, runtime, retry count, outcome, estimated cost) without logging audio or sensitive personal data.
4. Benchmark candidate voice providers on representative synthetic/consented jobs. Compare fully loaded cost per successful generated audio minute, including retries and cold starts, rather than hourly GPU price alone.
5. Produce low/base/high monthly cost scenarios and approve the pilot spend ceiling before any metered service activation.

Current cost posture: the media worker is bounded to 2 GiB memory, 300 seconds and reserved concurrency 2; S3 noncurrent versions and incomplete multipart uploads have one-day lifecycle rules; SQS/DLQ retention is 14 days with five receives before redrive; GuardDuty and paid voice inference are not enabled. These limits reduce exposure but do not constitute a hard monthly spend cap.

## Current open PR stack

| PR | Scope | Depends on | Gate |
|---|---|---|---|
| #7 | Scheduled recovery for stale multipart completion | main | CI, review, then isolated AWS schedule validation |
| #8 | Frontend audio-quality unit-test foundation | main | Unit tests and CI |
| #9 | Browser E2E for consent and recording | #8 | Playwright Chromium tests |
| #10 | Scheduled recovery for stale cancellation | #7 | Backend tests and CI |
| #11 | Authenticated multipart resume API; S3 ListParts is authoritative at completion | #10 | Backend/frontend CI, secret scan, API review |
| #12 | Opt-in browser Blob persistence, resume UI, expiry and discard behavior | #11 | Frontend build, unit tests, Playwright, secret scan |
| #13 | Bounded server-side media signature checks during completion and reconciliation | #12 | Backend/frontend CI and secret scan |
| #14 | Authenticated four-segment completeness report and retake guidance | #13 | Backend/frontend CI and secret scan |

The current branches are stacked, not merged. The safe dependency order is #7 -> #10 -> #11 -> #12, and separately #8 -> #9. Do not merge a child before its base.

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
