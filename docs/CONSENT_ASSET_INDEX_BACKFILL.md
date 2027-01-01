# Consent-to-assets GSI2 backfill

PR #52 added the owner-scoped `GSI2ConsentAssets` index and writes GSI2 keys for newly created assets. Existing asset records created before that change may not have `consentId`, `GSI2PK`, or `GSI2SK`. This utility fills those fields without changing lifecycle state or touching S3.

## Source of truth and key shape

For each `ASSET` record, the tool reads its owner-scoped session record using a strongly consistent DynamoDB read and derives `consentId` from that session. It then writes:

- `GSI2PK=USER#<ownerId>#CONSENT#<consentId>`
- `GSI2SK=ASSET#<assetId>`

An existing asset `consentId` that disagrees with the session is treated as malformed and stops the run. Missing sessions, invalid identifiers, and unexpected records also stop the run with a checkpoint at the start of the current page. The tool does not guess or overwrite conflicting consent associations.

## Dry-run and bounded apply

The default is dry-run. Review the planned counts before adding `--apply`. Each run is bounded by `--page-size` and `--max-items`; the JSON output includes `next_start_key` for resuming. Conditional writes require the asset identity, session, and prior consent state to remain unchanged. A concurrent lifecycle/consent update therefore wins; conditional conflicts are counted and skipped.

Example dry-run:

```bash
AWS_PROFILE=your-approved-nonprod-profile \
TABLE_NAME=your-nonprod-table \
AWS_REGION=your-region \
python backend/consent_asset_index_backfill.py --page-size 100 --max-items 1000
```

After reviewing the dry-run and obtaining explicit non-production approval, apply a bounded page:

```bash
AWS_PROFILE=your-approved-nonprod-profile \
TABLE_NAME=your-nonprod-table \
AWS_REGION=your-region \
python backend/consent_asset_index_backfill.py --page-size 100 --max-items 1000 --apply
```

Resume with the exact JSON checkpoint from the prior output:

```bash
python backend/consent_asset_index_backfill.py --page-size 100 --max-items 1000 \
  --resume-from '{"pk":"USER#...","sk":"ASSET#..."}' --apply
```

## Safety and cost

- No writes occur without `--apply`.
- Only `consentId`, `GSI2PK`, and `GSI2SK` are written.
- No S3 object, recording, or lifecycle state is read or changed.
- The table scan and one strongly consistent session read per asset incur DynamoDB read costs; writes incur base-table and GSI write costs. Measure in approved non-production first.
- Do not run against production without explicit account/role, region, item scope, and read/write spend ceiling approval.
- GSI2 is not authoritative until backfill is complete and a separate read-only parity audit confirms coverage, including legacy and terminal assets. No runtime cutover is included.
