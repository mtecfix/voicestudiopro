# Implementation PR Plan

This plan is the current engineering sequence for VoiceStudio Pro. Product scope is defined in the Linear document **VoiceStudio Pro — Consolidated Product Definition & Execution Baseline** and in `docs/PRODUCT_OVERVIEW.md`. A PR is not complete merely because it is open: required CI, code review, security review and environment-specific validation must pass.

## Repository and PR status (2026-12-31)

PRs #7–#14 are merged into `main`. They deliver upload recovery, frontend tests, browser E2E, resumable multipart uploads, browser recovery, bounded container-signature checks and the four-segment completeness report. The signature and completeness checks are preliminary; they are not decoder-backed or acoustic QA.

### Active storage-isolation and IAM stack

| PR | Scope | Base/dependency | Latest known validation |
|---|---|---|---|
| [#15](https://github.com/mtecfix/voicestudiopro/pull/15) | Define per-user storage isolation invariants | `main` | Application CI and secret scan passed; review and non-production integration remain |
| [#16](https://github.com/mtecfix/voicestudiopro/pull/16) | Enforce owner-scoped S3 keys and validate persisted keys | #15 | First backend run failed on two stale fixtures; #17 fixes them |
| [#17](https://github.com/mtecfix/voicestudiopro/pull/17) | Correct owner-scoped storage test fixtures | #16 | Backend, frontend build/typecheck, unit tests, Playwright E2E and secret scan passed |
| [#20](https://github.com/mtecfix/voicestudiopro/pull/20) | Two-user tests for foreign resume and completion | #17 | Application CI and secret scan passed |
| [#21](https://github.com/mtecfix/voicestudiopro/pull/21) | Reject corrupted persisted S3 keys on resume and completion | #20 | Application CI and secret scan passed |
| [#22](https://github.com/mtecfix/voicestudiopro/pull/22) | Require reconciliation asset sort key to match asset ID | #21 | After correcting a test fixture, full Application CI and secret scan passed |
| [#23](https://github.com/mtecfix/voicestudiopro/pull/23) | Narrow API Lambda DynamoDB and S3 IAM actions | #22 | Included in descendant #27 full Application CI and secret scan; passed |
| [#24](https://github.com/mtecfix/voicestudiopro/pull/24) | Two-user test: foreign caller cannot create upload intent | #23 | Included in descendant #27 full Application CI and secret scan; passed (its own Playwright install was slow) |
| [#25](https://github.com/mtecfix/voicestudiopro/pull/25) | Add `cfn-lint template.yaml` to backend CI | #24 | cfn-lint, backend tests and frontend build/unit/E2E passed |
| [#27](https://github.com/mtecfix/voicestudiopro/pull/27) | Define strict versioned SQS media-inspection job contract (Linear MET-93) | #25 | Full Application CI and secret scan passed, including 94 backend tests and Playwright E2E |
| [#28](https://github.com/mtecfix/voicestudiopro/pull/28) | Add bounded shell-free FFprobe/FFmpeg inspection component (Linear MET-94) | #27 | Full Application CI and Secret scan passed, including real synthetic-WAV integration test |
| [#29](https://github.com/mtecfix/voicestudiopro/pull/29) | Add consent-aware versioned SQS media-inspection worker core (Linear MET-95) | #28 | Full Application CI and Secret scan passed after fixture corrections |
| [#30](https://github.com/mtecfix/voicestudiopro/pull/30) | Persist S3 object version and enqueue media inspection (Linear MET-96) | #29 | Full Application CI passed: cfn-lint, backend (122 tests), frontend build/unit and Playwright E2E; Secret scan passed on initial PR commit |
| [#31](https://github.com/mtecfix/voicestudiopro/pull/31) | Package and wire SQS media inspection worker runtime (Linear MET-97) | #30 | Full Application CI and Secret scan passed: cfn-lint, pinned archive SHA-256, in-container FFmpeg WAV smoke test, 122 backend tests and frontend E2E |
| [#32](https://github.com/mtecfix/voicestudiopro/pull/32) | Reconcile exact-version media cleanup after consent revocation (Linear MET-98) | #31 | Full Application CI and Secret scan passed: cfn-lint, 130 backend tests, Docker smoke test and frontend E2E |
| [#33](https://github.com/mtecfix/voicestudiopro/pull/33) | Add speech-presence, silence and clipping acoustic QA (Linear MET-99) | #32 | Full Application CI and Secret scan passed: cfn-lint, container VAD smoke test, 141 backend tests and frontend E2E |
| [#34](https://github.com/mtecfix/voicestudiopro/pull/34) | Gate media inspection on exact-version GuardDuty malware scan results (Linear MET-100) | #33 | Secret scan passed; Application CI remains in progress at FFmpeg availability setup |
| [#35](https://github.com/mtecfix/voicestudiopro/pull/35) | Make consent revocation idempotent under concurrent requests (Linear MET-101) | #34 | Secret scan passed; Application CI running |
| [#36](https://github.com/mtecfix/voicestudiopro/pull/36) | Test consent/session-QA tenant isolation and preserve segment completeness across async QA states (Linear MET-102/MET-103) | #35 | Application CI and Secret scan queued on latest head |

### Current security-boundary continuation (#37–#44)

The earlier table records the initial storage/IAM stack. The current continuation is:

| PR | Scope | Dependency | Latest known validation |
|---|---|---|---|
| [#37](https://github.com/mtecfix/voicestudiopro/pull/37) | Align session QA fixtures with asynchronous media states | #36 | Backend, frontend and secret scan passed |
| [#38](https://github.com/mtecfix/voicestudiopro/pull/38) | Make latest segment attempt authoritative in QA report | #37 | Backend, frontend and secret scan passed |
| [#39](https://github.com/mtecfix/voicestudiopro/pull/39) | Refresh README handoff | `main` | Documentation-only; latest content update pushed |
| [#40](https://github.com/mtecfix/voicestudiopro/pull/40) | Add exact-version read permission to API role | #38 | Backend, frontend and secret scan passed |
| [#41](https://github.com/mtecfix/voicestudiopro/pull/41) | Add exact-version read permission to reconciler role | #40 | Backend, frontend and secret scan passed |
| [#42](https://github.com/mtecfix/voicestudiopro/pull/42) | Document the pre-scan S3 read-boundary design | #41 | Documentation-only; defines API/reconciler no-read and worker post-scan read design |
| [#43](https://github.com/mtecfix/voicestudiopro/pull/43) | Remove API pre-scan raw reads; move signature validation into worker | #42 | Latest Application CI running after fixing missing Dockerfile copy of `backend/media_signature.py`; latest secret scan passed |
| [#44](https://github.com/mtecfix/voicestudiopro/pull/44) | Recover/clean up exact versions without reconciler raw reads | #43 | Application CI/secret scan running; adds pagination, exact-key, delete-marker, incomplete-listing and version-only deletion tests |

PRs #33–#44 remain open drafts. The active stacked code chain is #33 → #34 → #35 → #36 → #37 → #38 → #40 → #41 → #42 → #43 → #44. PR #39 is a separate documentation branch. PR #36's original backend fixture failures are addressed by #37; do not describe #36's original run as green. PR #43 and #44 must not be treated as validated until their latest-head CI completes successfully.

### Independent documentation PRs

- [#18](https://github.com/mtecfix/voicestudiopro/pull/18) updates the README development handoff and current PR status.
- [#19](https://github.com/mtecfix/voicestudiopro/pull/19) aligns the product overview with the accepted product scope.
- [#26](https://github.com/mtecfix/voicestudiopro/pull/26) reconciles this implementation plan and the decoder runtime decision with current repository state.

PRs #18 and #19 are documentation-only drafts against `main`; #26 is a documentation draft stacked on #18. The active code chain is #15 → #16 → #17 → #20 → #21 → #22 → #23 → #24 → #25 → #27 → #28 → #29 → #30 → #31 → #32 → #33 → #34 → #35 → #36. None is merged. Do not merge a child before its base or any PR without required review and explicit owner approval.

## Tenant-isolation invariants and remaining checks

- The verified Cognito `sub` is the sole owner identity for user-facing API requests.
- User-owned DynamoDB records are read/written under `USER#{sub}`.
- S3 object keys are built server-side as `raw/{owner}/{session}/{asset}`; persisted keys are revalidated before storage operations.
- Two-user negative tests cover session status, cancellation, resume, completion and upload-intent creation. Corrupt persisted-key tests cover resume, completion and scheduled reconciliation.
- The scheduled reconciliation worker is intentionally cross-tenant because it scans and repairs stale uploads for all users. It has a separate Lambda execution role. The user-facing API role should not have DynamoDB Scan or S3 object-delete permissions.
- Prefixes are logical namespaces, not per-user IAM boundaries. Review the shared bucket/table permissions, API/worker role separation, S3 ListBucket prefix conditions and worker audit behavior.
- Remaining route-level review: consent create/revoke and session create, session QA pagination/response allowlisting, all asset transitions and scheduled reconciliation. Confirm every query remains owner-partition-scoped and that no user-facing handler scans the table.

## Next implementation workstreams

### 1. Finish storage-isolation and IAM review

- Confirm full CI on #24 and #25, including the new SAM lint step.
- Review the full diff for #15–#25 in dependency order.
- Verify the API role only has the DynamoDB GetItem/PutItem/UpdateItem/Query actions and required S3 multipart/read actions.
- Verify the scheduled worker role alone has Scan, ListBucket, version-aware delete and abort permissions required for reconciliation.
- Run a threat-model review for cross-tenant object references, malformed stored records, event replay and concurrent state transitions.

**Exit:** all PR CI passes; API/worker IAM permissions are reviewed; cross-user tests fail closed; documentation matches the implementation.

### 2. Non-production AWS integration validation

- Run SAM validation and policy linting.
- In a dedicated non-production account/stack, test Cognito JWT claims, DynamoDB ownership, S3 multipart lifecycle, presigned URL scope, scheduled reconciliation, encryption, lifecycle rules and role separation.
- Keep all test media synthetic.
- Record stack outputs, test evidence, alarms and teardown procedure.

**Blocked on:** explicit owner approval for AWS account/role, region, stack naming, spending ceiling and permission to create/delete a non-production stack. No production deployment is included.

### 3. Decoder-backed media inspection runtime

The existing upload path checks object size, content type, metadata and a bounded 64-byte container signature. It does not decode media, malware-scan files or assess speech presence.

PR #27 defines a strict, versioned SQS message contract and validates bucket, owner/session/asset IDs, canonical object key and object version fields. PR #28 adds a bounded shell-free FFprobe/FFmpeg local-file component with file-only protocols, stream/probe limits, duration/sample-rate/channel validation and a full decode pass. PR #29 adds the consent-aware worker core: owner/session/asset revalidation, persisted object-version matching, bounded download, revocation-safe transactional QA updates and idempotent SQS redelivery. PR #30 adds the encrypted queue/DLQ, exact-version producer and scheduled retry of pending dispatch. PR #31 packages the worker in a Lambda container, adds the SQS event source mapping and partial batch failures, and bounds worker resources; full CI passed, but FFmpeg license review remains required before deployment. Recommended first worker implementation: an SQS-triggered Lambda container with a pinned, patched FFmpeg/ffprobe build, subject to workload benchmarks. Keep decoding out of the public API Lambda. The worker must:

- Consume a durable, idempotent inspection job and validate the S3 object version and exact owner/session/asset mapping.
- Re-check consent and current asset state before processing.
- Download one object to bounded ephemeral storage; enforce byte, duration, stream-count, CPU, memory and wall-clock limits.
- Run ffprobe for container, codec, duration, sample rate and channel metadata, then a full decode-to-null pass.
- Avoid shell interpolation, disable decoder network access and treat all media as hostile input.
- Store compact QA results and normalized failure codes only; never log audio, transcripts or waveform content.
- Use bounded retries, dead-letter handling, duplicate-event protection and reconciliation.

**Before deployment:** benchmark the existing 200 MiB upload ceiling against the maximum guided-segment duration and expected concurrency; select the AWS region and cost ceiling. Use Fargate only if the bounded Lambda container workload cannot meet those limits. No paid services or cloud resources are created by this plan.

### 4. Malware scanning, quarantine and acoustic QA

- PR #33 adds bounded WebRTC VAD speech-presence, silence and clipping metrics; `MEDIA_QA_PASSED` now requires both technical decode and acoustic thresholds. Initial thresholds are provisional and require a representative, consented evaluation corpus before production.
- PR #34 adds a fail-closed exact-VersionId S3 tag gate using `GuardDutyMalwareScanStatus`: only `NO_THREATS_FOUND` can be dispatched/downloaded; `THREATS_FOUND` becomes QUARANTINED and unsupported/failed/unknown results go to MALWARE_SCAN_REVIEW. GuardDuty is not enabled by CI or this PR.
- Enabling GuardDuty Malware Protection for S3 is a paid deployment decision. Object tagging must be enabled before pilot uploads; existing untagged objects require approved on-demand scanning or manual review. Obtain explicit approval and a spending ceiling before enabling it.
- Acoustic QA is not a malware scan and cannot replace this pre-decoder gate.
- PR #42 documents the required no-pre-scan-read boundary. PR #43 implements API multipart-size validation from `ListParts`, persists the completion `VersionId`, removes API `HeadObject`/ranged `GetObject`, and performs media-signature validation in the worker only after the exact-version clean scan gate and download.
- PR #44 replaces reconciler object reads with paginated `ListObjectVersions`, exact-key filtering and unambiguous latest-version recovery. It removes reconciler `GetObject`/version-read and unversioned delete permissions; cleanup uses exact `DeleteObjectVersion` only. Incomplete or ambiguous histories fail closed for manual review.
- These PRs do not enable GuardDuty or deploy an S3 TBAC bucket policy. The worker is the only application role retaining raw exact-version read access, but a universal pre-scan deny is not established until a tested bucket policy is deployed.
- Quarantine suspicious, malformed, unsupported or decoder-failing objects; do not expose them as approved assets.
- Extract duration, codec, sample rate, channels, peak/clipping, silence and speech-presence metrics.
- Separate deterministic technical thresholds from provider-specific model acceptance.
- Expose authenticated QA findings and retake guidance; retain compact, auditable results.
- Test corrupted files, decompression/resource exhaustion, timeout, decoder crash, retry, duplicate events and quarantine transitions.

**Exit:** downstream profile/model jobs can only consume assets that passed the required technical and safety checks.

### 5. Consent lifecycle, retention, deletion and audit

- PR #32 makes the revocation endpoint report cleanup as REQUESTED and extends scheduled reconciliation to abort multipart uploads and delete exact persisted S3 object versions. Legacy objects without a verifiable version are marked MANUAL_REVIEW; the API role retains no delete permissions.
- Provider-side derived artifacts, backups and final retention policy remain unresolved.
- Make consent evidence purpose-specific for capture, profile creation, provider processing, synthesis and video.
- Block new uploads, profile creation and provider submissions after revocation.
- Define safe handling for in-flight jobs, derived media, provider artifacts and cached copies.
- Add append-only audit events for consent, sharing, access, revocation, deletion and provider actions.
- Track version-aware S3 deletion, retries, verification and terminal outcomes.
- Add configurable retention and user-visible deletion status.

**Blocked on policy approval:** final consent wording, applicable jurisdictions, retention period, backup treatment and provider-specific deletion commitments. Do not invent legal policy.

### 6. Organization and workspace authorization

- Add personal workspaces and organization membership without conflating resource ownership.
- Implement Owner, Admin, Developer, Editor and Viewer as role bundles over granular resource/action permissions.
- Add explicit scoped sharing and revocation for voice profiles, agents, knowledge sources and video assets.
- Implement delegated billing permissions, shared credit pool, member limits and approval thresholds.
- Add cross-tenant and cross-workspace authorization tests for every resource type.

### 7. Provider-neutral voice profiles and GPU execution

- Implement Instant Voice Profile and Trained Custom Voice Model behind one provider-neutral contract.
- Add profile versioning, lifecycle, scoped sharing and consent checks.
- Keep GPU execution behind a provider-neutral job adapter; RunPod Serverless is the default candidate, not a production-approved integration.
- Benchmark model quality, latency, cost, cold start, concurrency and licensing before selecting model artifacts.
- Do not run paid provider/GPU jobs or use real customer voice data without explicit approval.

### 8. Agents, widgets, video and billing

- Build the agent service and replaceable TTS/STT/LLM interfaces; support browser real-time sessions.
- Add knowledge ingestion and retrieval with source-level authorization enforced at query time.
- Add private testing and secure embeddable widget publishing.
- Add talking-head video jobs using authorized portraits/avatars and voice profiles.
- Add durable usage events, reservations, quotas, budgets, approvals and reconciliation before billable provider dispatch.

### 9. Production-readiness gate

Complete threat modeling, privacy/accessibility review, penetration testing, load/failure testing, provider-license review, observability, incident response, backup/recovery drills and rollback. Production deployment, paid provider traffic and public launch require explicit owner approval.

## Rules across all PRs

- Keep synthetic test media only. Never commit recordings, transcripts, identity documents, credentials or production logs.
- Treat browser input, S3 objects, provider payloads and webhooks as untrusted.
- Keep consent and ownership checks server-side on every asset/profile/job operation.
- Use conditional state transitions and idempotency for retries and event delivery.
- Do not claim decoding, malware scanning, provider QA or deletion verification until implemented and evidenced.
- Do not deploy production, call paid provider APIs, merge unreviewed changes or launch publicly without explicit approval.
