# Non-production index backfill and parity runbook

## Status and boundary

This runbook prepares a controlled validation of the GSI1 reconciliation-work index and GSI2 consent-to-assets index. It does not authorize or perform AWS access. No production run is permitted by this document.

The current scan-based reconciler remains authoritative. GSI1 and GSI2 must not be used for runtime reads, and no scan path may be removed, until the applicable backfill and repeated complete shadow audits have passed review.

## Required approval record

Before running any command against AWS, record and obtain explicit approval for all of the following:

- AWS account ID and environment designation (non-production only).
- Exact IAM role/profile and confirmation that it is the intended isolated environment.
- AWS region and exact DynamoDB table name.
- Approved item/page/partition bounds for each run.
- DynamoDB read and write capacity mode, current utilization, throttling alarms, and an agreed read/write cost ceiling.
- Named operator, approver, execution window, rollback/stop contact, and evidence location.
- Confirmation that test records contain synthetic metadata only and no customer voice media.

Do not infer a hard spend cap from AWS Budgets: budgets alert; they do not stop usage. Use small bounded invocations and operator stop conditions.

## Execution sequence

### 1. Preflight

1. Verify the account, caller identity, region, table name, and table status using the approved role.
2. Verify both GSIs are ACTIVE: GSI1ReconciliationWork and GSI2ConsentAssets.
3. Capture baseline table/index consumed capacity, throttles, item counts, and current application error/reconciliation rates.
4. Confirm the deployment is not configured to use either GSI for authoritative runtime behavior.
5. Start with the smallest practical bounds. Do not run broad scans during a high-traffic period.

If any identity, table, index, or capacity assumption differs from the approval record, stop.

### 2. GSI1 reconciliation backfill

The tool is dry-run by default. It scans the table and plans only sparse work-index keys for active assets and incomplete consent revocations.

Dry-run example:

~~~bash
AWS_PROFILE=approved-nonprod \
TABLE_NAME=approved-nonprod-table \
AWS_REGION=approved-region \
python backend/reconciliation_index_backfill.py --page-size 25 --max-items 250
~~~

Review the JSON output: mode, scanned, evaluated, planned, unchanged, failed, and next_start_key. Investigate any failure before proceeding.

Only after a separate approval for writes, apply the same bounded slice:

~~~bash
AWS_PROFILE=approved-nonprod \
TABLE_NAME=approved-nonprod-table \
AWS_REGION=approved-region \
python backend/reconciliation_index_backfill.py --page-size 25 --max-items 250 --apply
~~~

Resume with the exact next_start_key JSON emitted by the prior run, using --resume-from '<JSON>'. Preserve every checkpoint and output. A conditional conflict is treated as a concurrent state change and skipped; transient errors stop the run and return a page-start checkpoint for safe replay.

### 3. GSI1 shadow audit

Run the read-only audit after GSI propagation:

~~~bash
AWS_PROFILE=approved-nonprod \
TABLE_NAME=approved-nonprod-table \
AWS_REGION=approved-region \
python backend/reconciliation_index_shadow_audit.py --page-size 25 --max-pages 10
~~~

Record the full JSON output, including completeness, malformed count, comparison counts, and consumed capacity. A truncated run is NOT_EVALUATED_INCOMPLETE, not a pass. A malformed-record result is not a pass.

### 4. GSI2 consent-to-assets backfill

The tool derives consent from the owning session using a strongly consistent read. It writes only consentId, GSI2PK, and GSI2SK; it does not change lifecycle state or touch S3.

Dry-run:

~~~bash
AWS_PROFILE=approved-nonprod \
TABLE_NAME=approved-nonprod-table \
AWS_REGION=approved-region \
python backend/consent_asset_index_backfill.py --page-size 25 --max-items 250
~~~

Review planned/unchanged/failed counts and every failure. If clean and separately approved for writes, apply the same bounded slice with --apply. Resume only from the exact JSON next_start_key. Never override an asset/session consent disagreement; investigate it as a data-integrity issue.

### 5. GSI2 shadow audit

Run the read-only audit after GSI propagation:

~~~bash
AWS_PROFILE=approved-nonprod \
TABLE_NAME=approved-nonprod-table \
AWS_REGION=approved-region \
python backend/consent_asset_index_shadow_audit.py \
  --page-size 25 --max-pages 10 --max-index-partitions 100
~~~

Record scan, session lookup and GSI query capacity totals; scanned asset count; partition count; malformed records; completeness; and parity. The tool checks legacy and terminal assets as well as active assets. A bounded or malformed result is not a pass.

### 6. Repeatability and lifecycle coverage

A single PASS is insufficient for cutover. After each backfill:

1. Wait for GSI propagation and a quiet interval.
2. Run the complete audit again; retain all output.
3. Exercise controlled synthetic non-production transitions covering upload pending, completion/inspection dispatch pending, dispatch queued/blocked, cancellation, revocation requested, processing, manual review, and cleanup complete.
4. Re-run the applicable audits after propagation.
5. Confirm no missing, unexpected, or wrong-key entries; no malformed records; complete pagination; and no unexplained capacity/throttle increase.
6. Repeat in at least two separate observation windows. Review any transient mismatch rather than dismissing it.

No runtime cutover is proposed by this runbook. A separate implementation PR and explicit review are required after evidence and cost analysis.

## Stop conditions

Stop immediately and preserve the checkpoint/output if any of the following occurs:

- Account, role, region, or table identity does not match the approval.
- Any malformed owner/session/consent association or unexpected record is found.
- A non-conditional AWS error occurs, throttling rises materially, or latency/error rates breach the agreed threshold.
- The item/page/partition bound is reached before a complete run.
- Actual capacity consumption or projected cost approaches the approved ceiling.
- A lifecycle state or index key changes in a way not covered by the conditional-update logic.

Do not increase bounds or retry aggressively to force completion. Reassess with the approver.

## Cost worksheet

Capture actual values from the approved environment; do not substitute assumed prices.

| Measure | GSI1 | GSI2 |
|---|---:|---:|
| Base-table scan pages / evaluated items | Record | Record |
| Session GetItem calls | N/A | Record |
| Index query pages / partitions | 2 fixed partitions | Record distinct partitions |
| Backfill update attempts / successful writes | Record | Record |
| Conditional conflicts / failed operations | Record | Record |
| Table read capacity consumed | Record | Record |
| Index read capacity consumed | Record | Record |
| Base-table write capacity consumed | Record | Record |
| GSI write capacity consumed | Record | Record |
| Index storage before / after | Record | Record |
| Throttles and p95 latency before / during / after | Record | Record |

Estimate incremental cost using the actual table billing mode and current regional price sheet:

- On-demand: measured read/write request units multiplied by the applicable per-unit rates, plus incremental GSI storage.
- Provisioned: incremental provisioned capacity-hours (if any), consumed capacity and any autoscaling changes, plus GSI storage.
- Include operator execution time and repeat audits in the operational estimate.
- Do not count an index query as automatically cheaper than a scan; compare measured capacity and latency at representative data volume.
- GSI ALL projection increases index storage and write amplification; measure before deciding whether to retain it.

The GSI1/GSI2 audit scripts report consumed capacity for their measured reads. Backfill scripts currently report item/write counts, not a complete capacity ledger; capture CloudWatch/DynamoDB metrics around each bounded run. Do not present estimated totals as billed actuals.

## Evidence package and exit criteria

Retain approval record, caller identity evidence, exact command lines, code commit SHA, start/end timestamps, JSON outputs, checkpoints, CloudWatch capacity/throttle observations, and reviewer sign-off.

The validation phase is complete only when:
- Both backfills have complete reviewed checkpoints and no unresolved failures.
- Both shadow audits report complete parity in repeated observation windows.
- Controlled lifecycle tests preserve index membership semantics.
- Capacity, storage, throttling and operational cost are reviewed and accepted.
- A separate decision explicitly authorizes or rejects any future runtime GSI query migration.

Until then, the existing Scan-based reconciler and current revocation lookup behavior remain authoritative.
