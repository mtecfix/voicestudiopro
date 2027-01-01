# Consent-to-assets GSI2 shadow audit

## Purpose

This is a read-only parity check for `GSI2ConsentAssets`. It compares the expected owner/consent-to-asset mapping derived from every base-table ASSET record with the actual GSI2 query results.

The audit deliberately includes all asset lifecycle states, including terminal assets and legacy assets created before GSI2 write support. For every asset, it performs a strongly consistent base-table read of the owning session and derives the expected consent association from that session. A missing session, invalid identifier, invalid consent, or disagreement between an existing asset `consentId` and the session's `consentId` is reported as malformed and prevents a PASS.

## Safety

- Read-only: no DynamoDB writes, S3 calls, state transitions, or cleanup actions.
- It does not change runtime revocation lookup behavior and does not authorize removal of the existing Scan path.
- Run only in an approved non-production environment until access, read-capacity impact, and spend ceiling are explicitly approved.
- The base-table Scan and GSI queries are not a transactional snapshot. GSI propagation is eventual; rerun after a quiet interval before treating a mismatch as persistent.
- The scan, per-asset strongly consistent session lookups, and index queries consume read capacity. Use conservative page sizes and bounds.

## Bounded operation

Example (read-only):

```bash
TABLE_NAME=voice-studio-assets AWS_REGION=us-east-1 \
  python backend/consent_asset_index_shadow_audit.py \
  --page-size 50 --max-pages 10 --max-index-partitions 250
```

- `--page-size` bounds each Scan or Query page (1–1000).
- `--max-pages` bounds pages per scan and per consent partition.
- `--max-index-partitions` bounds the number of distinct consent partitions queried.
- If any bound truncates the source, the report is `NOT_EVALUATED_INCOMPLETE`; it never claims parity from partial data.
- The report includes Scan, session lookup, and GSI query consumed-capacity totals.

## Outcomes

- `PASS`: complete scan and index queries; all assets have valid session-derived consent; no missing, unexpected, or wrong-key index entries.
- `MISMATCH`: complete audit found missing, unexpected, or incorrectly keyed index entries.
- `NOT_EVALUATED_MALFORMED_RECORDS`: one or more assets have invalid/missing session or consent association.
- `NOT_EVALUATED_INCOMPLETE`: a page or partition bound was reached.

A PASS is necessary but not sufficient for runtime cutover. Repeat the audit after the backfill has completed, allow for GSI propagation, and obtain an approved non-production parity result. Keep the Scan fallback until parity and operational cost are reviewed.
