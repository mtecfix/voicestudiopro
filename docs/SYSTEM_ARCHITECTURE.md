# System Architecture

## Goals
Serverless-first, low idle cost, no dedicated GPU in MVP, private media storage, backend-only provider credentials, asynchronous workflows, and vendor-independent domain objects.

## Logical architecture
```text
React SPA -> CloudFront -> S3 static assets
     | Cognito JWT
     v
API Gateway HTTP API -> Lambda handlers -> DynamoDB metadata
                              |          -> S3 presigned multipart upload
                              |          -> SQS / Step Functions
                              v
                     asynchronous workflow
                       | audio QA Lambda
                       | optional MediaConvert / Fargate
                       | voice provider adapter
                       | video provider adapter
                       | webhook/EventBridge updates
```

## Components
- React: capture UX, playback, progress, profile and job dashboard.
- S3/CloudFront: static frontend and private media origin.
- Cognito: authentication and JWT.
- API Gateway: authenticated HTTP boundary, throttling and request validation.
- Lambda: short request handlers, bounded QA, webhooks and orchestration.
- S3: raw, processed and generated media.
- SQS: durable work queues and back-pressure.
- Step Functions: job state, retries, timeouts and callbacks.
- DynamoDB: users, sessions, profiles, jobs and audit metadata.
- EventBridge: domain events and scheduled cleanup/reconciliation.
- Secrets Manager: provider API keys and webhook secrets.
- CloudWatch: logs, metrics, alarms.
- MediaConvert/Fargate: optional heavier transforms.

## Data flow
1. Browser asks API for an upload intent.
2. API verifies owner, consent, quotas and allowed media type.
3. API returns scoped, short-lived multipart upload instructions.
4. Browser uploads directly to private S3.
5. Completion triggers idempotent QA workflow.
6. QA report is persisted and presented for review.
7. User explicitly confirms provider submission.
8. Adapter submits data and stores normalized provider reference.
9. Video job verifies profile ownership/compatibility and submits asynchronously.
10. Webhook or bounded reconciliation updates status; authorized user receives a short-lived output URL.

## Trust boundaries
Treat browser input, uploaded files, provider responses and webhook payloads as untrusted. Verify ownership on every operation. Presigned URLs are bearer credentials. Validate webhook signatures and replay protection. Never log media, transcripts, credentials or presigned URLs.

## Design decisions
Media bytes belong in S3, not DynamoDB. Long-running tasks are asynchronous. Prefer provider webhooks over polling. Keep vendor payloads out of public API contracts. Use idempotency keys for billable operations.
