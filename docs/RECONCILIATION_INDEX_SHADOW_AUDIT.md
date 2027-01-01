# Reconciliation index shadow audit

This is a read-only comparison utility for the GSI1 reconciliation work index. It compares lifecycle-derived expected membership from a DynamoDB table scan with actual results from the `GSI1ReconciliationWork` index.

It does not write records, change lifecycle state, dispatch jobs, or alter the reconciler. It is intended for an explicitly approved non-production environment after the index backfill has been reviewed.

## Bounded read-only run

The default is ten pages per source (one table scan and one query for each GSI1 partition). A bounded run that reaches its page limit reports `complete=false` and `NOT_EVALUATED_INCOMPLETE`; it makes no parity claim. Use a page size and page limit appropriate to the approved test table.

```bash
AWS_PROFILE=your-approved-nonprod-profile \
TABLE_NAME=your-nonprod-table \
AWS_REGION=your-region \
python backend/reconciliation_index_shadow_audit.py --page-size 100 --max-pages 10
```

For a full parity result, every scan and index query must reach the end of pagination. Increase `--max-pages` only after estimating the read capacity and confirming the approved test-data scope. The report includes consumed capacity units for the scan and index reads.

## Interpreting results

- `PASS`: complete scan and both complete index queries agree on primary-key membership and GSI1 key values, with no malformed active records.
- `MISMATCH`: the complete result contains missing index entries, unexpected index entries, or incorrect GSI1 key values.
- `NOT_EVALUATED_INCOMPLETE`: at least one source reached the page limit; no parity conclusion is made.
- `NOT_EVALUATED_MALFORMED_RECORDS`: the complete scan found active records that cannot be safely classified.

DynamoDB GSIs are eventually consistent, and the scan and index queries are not a transactional snapshot. A transient mismatch can therefore reflect index propagation delay or a concurrent lifecycle transition rather than a durable defect. Re-run after a propagation/quiet interval and investigate persistent mismatches before treating them as index-maintenance failures. Run the audit repeatedly across multiple reconciliation cycles and during controlled state transitions. A single passing snapshot is not enough to prove that index maintenance is race-safe.

## Cost and rollout gate

The scan and GSI queries are real DynamoDB reads and can incur cost. Do not run against production without explicit approval, an agreed read-capacity/spend ceiling, and an operational rollback plan. Compare the returned capacity units and elapsed workflow telemetry against the existing reconciler's baseline.

Do not switch the scheduled reconciler to GSI queries or remove the scan fallback as part of this audit. Runtime cutover requires a separate reviewed change after repeated parity, pagination, concurrency, and cost evidence.
