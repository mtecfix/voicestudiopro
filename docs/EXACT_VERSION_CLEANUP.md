# Exact-version consent cleanup

Consent revocation must remove every version and delete marker for the asset's exact S3 object key. Prefix listings can also return neighboring keys, so every listed entry is filtered by exact key equality before deletion.

## Bounded deletion behavior

The cleanup routine now:

1. Lists the first page for the exact key's prefix with `MaxKeys=1000`.
2. Filters the page to entries whose `Key` exactly equals the asset object key.
3. Validates every version ID in that batch before deleting any entry from the batch.
4. Deletes those exact versions and delete markers with one S3 `DeleteObjects` request for the batch, then re-reads the first page. A partial `DeleteObjects` response is treated as retryable, not success.
5. Verifies the exact key has no remaining versions or delete markers before allowing cleanup to complete.

It deliberately restarts from the first page after each delete batch instead of following pagination markers while mutating the version listing. This bounds in-memory version metadata and avoids marker instability caused by deleting earlier pages. Keys that merely share the prefix are never deleted.

## Per-invocation retry bound

At most ten batches of up to 1,000 exact-key entries are deleted in one invocation, using at most ten multi-object delete requests rather than up to 10,000 individual delete requests. If the final bounded check still finds versions, the function raises a retryable `ObjectVersionCleanupIncomplete` exception. The revocation reconciler must retry it; the asset must not be marked `COMPLETE` or converted to `MANUAL_REVIEW` solely because the invocation budget was exhausted.

Malformed or ambiguous version identifiers remain a manual-review condition. AWS list/delete failures propagate for retry. Cleanup is idempotent: each retry starts from the current first page and removes only remaining exact-key versions.

## Validation and remaining limits

Unit coverage includes more than one batch, both versions and delete markers, malformed IDs, neighboring prefix keys, and retry behavior after the per-invocation batch budget is exhausted.

This is not a distributed lock. A concurrent writer could create another version after the final empty check. The surrounding consent and asset state machine must continue to prevent new uploads/completions after revocation; AWS integration testing should exercise completion/revocation races before production use. Large histories may require multiple scheduled retry cycles, so queue/reconciler retry age and terminal manual-review handling must be monitored.

No AWS cleanup has been run as part of this change.
