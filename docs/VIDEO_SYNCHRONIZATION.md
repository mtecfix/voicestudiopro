# Voice-to-Video Workflow

## Job validation
Verify profile ownership, active status, consent scope, provider compatibility, request limits, quota and budget before submission.

## Lifecycle
QUEUED -> VALIDATING -> SUBMITTED -> PROCESSING -> SUCCEEDED. Exception states: FAILED, CANCEL_REQUESTED, CANCELLED and EXPIRED.

## Orchestration
1. API creates job and idempotency key.
2. Step Functions validates profile/request.
3. Video adapter submits job.
4. Persist provider job reference.
5. Webhook updates status; if unavailable, bounded scheduled reconciliation.
6. Register completed output in private S3 or retain provider URL according to contract.
7. Return short-lived authorized access URL.

## Cost protection
Show reliable cost estimate; require explicit confirmation for billable jobs; avoid automatic resubmission when provider may have accepted the request; use provider idempotency; separate transient from permanent errors; limit concurrency.

## Synchronization semantics
Lip-sync and voice/avatar synchronization are delegated to provider engine. Preserve timing metadata and output references, but do not promise quality independent of provider, language, model or input.
