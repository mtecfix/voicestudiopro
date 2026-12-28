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
