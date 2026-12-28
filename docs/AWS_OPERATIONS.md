# AWS Operations

## MVP service map

| Need | Service | Responsibility |
|---|---|---|
| Web hosting | S3 + CloudFront | Static SPA and CDN |
| Identity | Cognito | Sign-in and JWT |
| API | API Gateway HTTP API | Authenticated endpoints |
| Compute | Lambda | Short handlers, QA, webhooks |
| Media | S3 | Private recordings and outputs |
| Queue | SQS | Durable asynchronous tasks |
| Orchestration | Step Functions | Multi-step jobs, retries, callbacks |
| Metadata | DynamoDB | Session/profile/job state |
| Events | EventBridge | Domain events and cleanup schedules |
| Secrets | Secrets Manager | Provider credentials |
| Monitoring | CloudWatch | Logs, metrics and alarms |
| Optional transforms | MediaConvert / Fargate | Heavier media workloads |

## Lambda-first boundaries
Use Lambda for short API calls, upload authorization, metadata inspection, bounded audio QA, webhooks and quick provider requests. Do not use it for long video rendering, GPU training, sustained inference, long polling loops, or unbounded in-memory processing. Lambda execution timeout is limited to 15 minutes and it has no GPU. Prefer managed MediaConvert or on-demand Fargate for heavier transforms; GPU infrastructure is outside MVP.

## Logical S3 prefixes
- raw/{tenantId}/{sessionId}/{assetId}
- qa/{tenantId}/{sessionId}/{assetId}.json
- processed/{tenantId}/{sessionId}/{assetId}
- exports/{tenantId}/{jobId}/{artifactId}

These are logical patterns, not actual bucket names. Real names, account IDs, ARNs and environment values must stay in private deployment configuration.

## Controls
Enable S3 Block Public Access, TLS, encryption at rest, lifecycle expiration, narrow IAM, API throttles, per-user quotas, SQS DLQs, Step Functions timeouts, CloudWatch alarms, budgets and anomaly alerts. Use KMS customer-managed keys where justified by the threat model.

## Environments
Use isolated development, staging and production environments. Parameterize region and account configuration. Use CDK, SAM or Terraform; never commit state files, generated deployment outputs or private context.

## Region choice
Choose region based on data residency, user proximity, service availability, provider latency and price. Do not hard-code it into frontend source or public docs.
