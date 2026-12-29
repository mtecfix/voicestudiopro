# Monitoring and Recovery

## Indicators
- API: 5xx rate, latency, throttles.
- Lambda: errors, throttles, duration, concurrency.
- SQS: oldest message age, visible count, DLQ depth.
- Step Functions: failed/timed-out executions.
- S3: access errors, storage growth, incomplete multipart uploads.
- Providers: errors, latency, rejected jobs and spend.
- Product: upload completion, QA retakes and video job success.

## Correlation
Generate request/workflow IDs and propagate them through API, queue messages, state machines, provider metadata when supported and logs. Do not use personal identifiers as correlation IDs.

## Upload completion reconciliation

A scheduled Lambda runs every five minutes and inspects asset records that have remained in `COMPLETING` or `CANCELING` for at least ten minutes. It checks S3 before changing metadata:

- If the object exists, validate its size, content type and upload metadata, then mark it `UPLOADED` or a specific `REJECTED_*` state.
- If the object does not exist, abort the remaining multipart upload and mark it `FAILED_COMPLETION`.
- If consent was revoked before completion recovery, delete the exact completed S3 object version (with a version-aware delete) and mark it `CONSENT_REVOKED`.
- If cancellation was already requested, abort the multipart upload; treat `NoSuchUpload` as an idempotent success. If an object unexpectedly exists at the exact key, delete that exact version, then mark the asset `CANCELED`.
- Conditional DynamoDB updates ensure a concurrent state transition is not overwritten. Transient S3 or DynamoDB errors leave the item eligible for a later run.

The reconciliation Lambda needs DynamoDB read/write access, S3 get/delete/abort access to `raw/*`, and `ListBucket` permission restricted to the `raw/*` prefix. It lists by the exact object key before calling `HeadObject`, so a missing object can be distinguished from an authorization failure without granting unrestricted bucket listing. Monitor its errors and the count/age of both `COMPLETING` and `CANCELING` assets. This scheduled scan is a foundation; at higher volume, replace the table scan with a dedicated status/updated-time index or a durable work queue.

## Failure handling
Retry transient network/throttling errors with exponential backoff and jitter. Do not retry permanent validation/policy failures. Use DLQs for poison messages. Make state transitions idempotent. Reconcile uncertain provider submissions before retry. Set explicit workflow timeouts and user-visible terminal states.

## Playbooks
**Provider outage:** throttle new submissions, retain approved jobs in queue, communicate degraded status and resume gradually.
**Upload interruption:** resume multipart upload where possible; expire abandoned uploads; let user retry individual segments.
**Processing failure:** retry transient errors only; retain source until QA/retention permits deletion.
**Credential exposure:** revoke/rotate, inspect logs, assess scope, notify as required and purge exposed history after rotation.
**Deletion failure:** keep profile disabled, retry safe provider deletion, record failure and show unresolved state until confirmed.

## Review cadence
Review cost, queue age, provider error rate, access anomalies, retention compliance and deletion backlog. Test restore and incident procedures before production.
