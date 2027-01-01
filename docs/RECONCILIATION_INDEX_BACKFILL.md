# Reconciliation index backfill

The GSI1 reconciliation work index is initially seeded for newly created records. Existing assets and consent-revocation records need a backfill before a future shadow-query parity exercise can compare the index with the scan-based reconciler.

## Safety properties

- The script is **dry-run by default**. It does not write unless `--apply` is supplied.
- It only changes `GSI1PK` and `GSI1SK`; it does not change lifecycle state, consent, media, or S3 objects.
- Each write is conditional on the lifecycle fields observed by the scan. A concurrent state transition wins; conditional conflicts are counted and skipped.
- It is bounded by `--max-items` and `--page-size`.
- It prints a `next_start_key` checkpoint. If an unexpected error occurs, it returns the current page's starting key so that page can be safely replayed.
- It does not switch the reconciler to GSI queries or remove the existing scan.

## Dry run

Run from the repository root with AWS credentials that can read the table:

```bash
AWS_PROFILE=your-approved-nonprod-profile \
TABLE_NAME=voice-studio-table \
AWS_REGION=us-east-1 \
python backend/reconciliation_index_backfill.py --max-items 500 --page-size 100
```

Review the planned/unchanged counts before considering any write run.

## Apply

Only after the target account, region, table, backup/rollback plan, and spend/throughput limits have been explicitly approved:

```bash
AWS_PROFILE=your-approved-nonprod-profile \
TABLE_NAME=voice-studio-table \
AWS_REGION=us-east-1 \
python backend/reconciliation_index_backfill.py --apply --max-items 500 --page-size 100
```

Use the emitted `next_start_key` with `--resume-from '<JSON>'` to continue a bounded run. Protect checkpoint output because it contains DynamoDB owner partition identifiers.

## Indexed record rules

- Assets in `UPLOAD_PENDING`, `CANCELING`, or `COMPLETING` are indexed.
- Assets in `UPLOADED` are indexed only while `inspectionDispatchState=PENDING`.
- Other asset states have GSI1 keys removed.
- Revocations in `REQUESTED`, `PROCESSING`, or `MANUAL_REVIEW` are indexed.
- Revocations in `COMPLETE` have GSI1 keys removed.

After backfill, use a read-only shadow query and compare its candidate set with the scan over multiple reconciliation cycles. Do not cut over until parity, pagination, concurrency, and cost have been measured.
