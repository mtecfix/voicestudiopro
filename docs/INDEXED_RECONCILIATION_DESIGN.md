# Indexed Reconciliation Design

## Status

Proposed design only. No DynamoDB schema, deployed index, or runtime behavior is changed by this document. The current reconciler remains authoritative until an implementation PR and its tests are reviewed.

## Problem

The scheduled reconciler scans the metadata table and filters for asset and consent-revocation records. DynamoDB applies a scan filter after reading items, so the filter does not bound read capacity or work as the table grows. A sparse index over stale uploads alone is not sufficient: consent revocation must also find older and terminal assets.

## Proposed access patterns

Use sparse secondary-index keys on existing single-table records.

### GSI1: global reconciliation work

Only records requiring scheduled action carry GSI1 attributes.

| Record | GSI1PK | GSI1SK |
|---|---|---|
| Asset requiring upload/dispatch recovery | `RECONCILE#ASSET` | `<nextActionAt>#<assetId>` |
| Revocation with unfinished cleanup | `RECONCILE#REVOCATION` | `<nextActionAt>#<ownerId>#<consentId>` |

The scheduled worker performs bounded, paginated Query operations for each work type. Capture a stable upper time bound at invocation start, enforce per-invocation item/time budgets, and leave unprocessed work indexed for the next run.

Asset membership is state-derived:
- Include `UPLOAD_PENDING`, `COMPLETING`, and `CANCELING` while timeout/recovery checks are required.
- Include `UPLOADED` only while `inspectionDispatchState=PENDING`.
- Remove GSI1 attributes after successful dispatch, cancellation, terminal failure, or another terminal state.
- Set `nextActionAt` on creation and every retry/state transition. Use bounded backoff; do not create immediate retry loops.

A revocation record remains indexed until every associated asset has a verified cleanup result. `MANUAL_REVIEW` is a terminal automated outcome but remains visible as unresolved human review; it is not proof of deletion.

### GSI2: assets belonging to a consent record

Revocation must find all assets, including old and terminal uploads.

| Attribute | Value |
|---|---|
| GSI2PK | `USER#<ownerId>#CONSENT#<consentId>` |
| GSI2SK | `ASSET#<assetId>` |

Every asset stores these owner-scoped keys at creation. A revocation work item queries this partition and paginates through associated assets, then applies the existing exact-version cleanup and idempotent transition rules. Including owner ID prevents identical consent IDs across users from colliding.

Project only cleanup metadata required for ownership, session/asset identity, object key/version, upload ID, state, and cleanup status. Never retrieve raw media through the index.

## Correctness requirements

1. **Consent revocation wins.** Before dispatch or recovery, re-read authoritative session/consent/revocation records and retain conditional state transitions.
2. **Exact-version deletion only.** Delete only a validated S3 VersionId. Missing, null, ambiguous, or malformed versions remain pending/manual review; never fall back to an unversioned delete.
3. **Idempotency.** Duplicate schedule invocations and partial failures must be safe. A stale worker cannot overwrite a newer asset attempt or undo completed cleanup.
4. **No lost work.** Every transition into a recoverable state atomically sets GSI1 attributes; terminal transitions atomically remove them. A revocation request creates its work record as part of the durable revocation write.
5. **Bounded execution.** Enforce per-invocation item/time budgets and paginate with LastEvaluatedKey. Emit counts and oldest-work age, not media or PII.
6. **Eventual consistency.** GSI absence is never proof that work is complete or consent is active. Authoritative reads and conditional writes remain mandatory.
7. **Hot partitions.** Fixed GSI1 partition keys may become hot at scale. Measure throttling first; introduce deterministic sharding only if metrics justify the added fan-out.

## Migration and rollout

1. Add GSI definitions and key attributes in an isolated implementation PR. Keep scan-based discovery available behind a controlled migration switch until backfill and parity are proven.
2. Deploy only in approved non-production AWS after explicit account, region, and spending ceiling approval. Index creation/backfill consumes capacity and storage even with PAY_PER_REQUEST.
3. Backfill existing consent keys and eligible work keys using a rate-limited, resumable process; do not use an unbounded runtime-Lambda scan.
4. Shadow-compare scan and indexed candidate sets using synthetic fixtures, including terminal assets under revoked consent, pending dispatch, stale multipart states, delete markers, malformed records, and pagination boundaries.
5. Switch to indexed queries only after parity, IAM, capacity, and failure-recovery tests pass. Remove Scan permission only when no deployed path needs it.
6. Preserve a rollback path that cannot bypass consent checks or duplicate destructive cleanup.

## Cost and operational trade-offs

The index adds write amplification and storage but should avoid repeatedly reading unrelated records every five minutes. Measure reconciler read/write units and oldest pending-work age before claiming savings. PAY_PER_REQUEST does not make scans free, and GSIs add metered storage and writes.

Track GSI query pages/items by work type, consumed capacity, throttles, retries, invocation duration, oldest pending age, assets examined per revocation, and cleanup outcomes (complete/pending/manual review).

## Required tests

- Eligible states add correct GSI1 keys; terminal transitions remove them.
- Asset and revocation writes atomically become indexable.
- Revocation finds old assets across upload and QA terminal states.
- Cross-owner consent IDs do not share a partition.
- Pagination and invocation budgets preserve remaining work.
- Eventual-consistency delays do not bypass authoritative consent checks.
- Concurrent invocations and stale attempts cannot regress state.
- Missing/null/malformed/ambiguous versions remain fail-closed.
- Partial page failures leave remaining records discoverable.
- IAM permits Query on index ARNs; Scan is removed only after migration.

## Acceptance gate

No production index or runtime switch until full CI, non-production parity evidence, measured cost comparison, rollback procedure, and explicit owner approval for AWS resources and spend are complete.
