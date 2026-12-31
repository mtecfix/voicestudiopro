# Operating Cost Model and Guardrails

## Purpose

Operating cost is a product and architecture constraint for VoiceStudio Pro. This document defines the cost model, the measurements required before a paid pilot, and the controls that should prevent idle capacity, unbounded processing, and unattributed usage.

This is a design and implementation gate, not a price quote. No monthly estimate is defensible until workload assumptions and provider/region pricing are selected.

## Cost model

Track cost in two ways:

1. **Platform baseline:** always-on services, minimum provisioned capacity, scheduled invocations, log ingestion/retention, container/image storage, and security services.
2. **Variable cost per successful workflow:** upload/storage, scan, media inspection, voice inference, generated output, retries, and data transfer.

The primary product metric should be **fully loaded cost per successful generated audio minute**, with supporting cost per uploaded minute and per completed recording session. Report failed/retried work separately so retries cannot hide waste.

A monthly model should use:

`Monthly cost = platform baseline + upload/storage + media QA + malware scan + voice inference + output delivery + observability + retries`

For each component, record the provider, region, unit price and pricing date, measured unit consumption, workload volume, and resulting cost. Keep taxes, support plans, and discounts separate.

## Current architecture cost exposure

| Component | Current design exposure | Cost-control implication |
|---|---|---|
| API and reconciliation Lambdas | Pay-per-request/compute; reconciliation is scheduled every 5 minutes | Keep functions short; avoid expensive full-table scans as the asset count grows. |
| DynamoDB | On-demand billing and a scheduled reconciliation scan | On-demand is appropriate while demand is uncertain, but a full-table scan every five minutes is a scaling cost risk. Move reconciliation to an indexed, bounded query before meaningful volume. |
| S3 media bucket | Versioning enabled; noncurrent versions expire after 1 day; incomplete multipart uploads abort after 1 day | Preserve required consent/revocation behavior while keeping lifecycle retention short and explicit. Measure stored GB-days, request counts and egress. |
| SQS and DLQ | Queues retain messages for up to 14 days; redrive after 5 receives | Bound retries and inspect DLQ growth. Avoid repeated poison-message processing. |
| Media inspection Lambda | 2 GiB memory, up to 300 seconds, 1 GiB ephemeral storage, reserved concurrency 2 | This bounds parallelism but not total monthly spend. Keep hard media duration/size limits, timeouts, and per-user quotas. Measure actual GB-seconds and job duration. |
| GuardDuty malware protection | Not enabled; scan tagging has usage charges | Treat as an explicit security/cost approval gate. Price expected GB scanned and object volume before activation. |
| Voice inference | No provider is approved or wired for production | Prefer scale-to-zero/serverless execution initially. No minimum GPU workers or idle capacity. Benchmark cost per generated minute, cold-start impact, retries and concurrency limits before selecting a provider. |
| Logs/metrics/traces | Required for operations; can grow with verbose logs and long retention | Set structured-log retention, avoid audio/PII payload logging, sample high-volume traces, and alarm on ingestion/retention growth. |
| Container registry | Worker image includes media tooling | Track image storage and build frequency; pin and reuse images rather than rebuilding on every job. |
| Data transfer | Upload and output delivery may cross regions/providers | Keep compute near media storage where feasible; measure internet egress and cross-region transfer. |

The reconciliation schedule alone is 288 invocations/day (about 8,640/month for a 30-day month). Invocation count is not the main risk; scanning an ever-growing table every time is. A future implementation should use a dedicated reconciliation index and bounded queries rather than relying on a full-table scan.

## Mandatory launch guardrails

### Workload and abuse controls
- Enforce maximum upload bytes, maximum media duration, and bounded decoder/worker runtime.
- Add per-user upload-minute, concurrent-job, and daily/monthly usage limits before opening self-service access.
- Cap worker concurrency and queue age; alert on sustained backlog and DLQ growth.
- Make processing idempotent so retries do not create duplicate paid inference or repeated media work.
- Apply provider request timeouts, bounded retries with backoff, and a circuit breaker for provider failures.
- Require explicit user confirmation before expensive generation or regeneration if the operation can materially increase usage.

### GPU/provider controls
- Start with on-demand/serverless GPU capacity and zero minimum warm workers unless measured latency requirements justify a paid warm pool.
- Set provider-side concurrency and spend limits where supported; mirror limits in our own job scheduler.
- Record model, provider, hardware class, input duration, output duration, wall-clock runtime, retry count, and cost estimate per job.
- Benchmark representative synthetic/consented evaluation jobs before committing to a provider. Compare cost per successful generated minute, not just hourly GPU price.
- Do not launch a job when its expected cost would exceed the user's remaining quota or the platform's configured budget.

### AWS controls
- Set AWS Budgets and billing alerts before any non-production or production stack is created. Budgets are alerts, not a hard spending cap; pair them with service-level quotas and application limits.
- Select a region and record the pricing date in the cost model.
- Keep S3 lifecycle rules, queue retention, log retention, Lambda timeouts, memory, and concurrency explicit and reviewed.
- Add alarms for Lambda duration/errors/throttles, SQS age/depth/DLQ, DynamoDB consumed capacity/throttling, S3 bytes/requests, and GuardDuty scan volume/cost indicators where available.
- Do not enable GuardDuty malware protection, paid GPU inference, or other metered services without explicit owner approval and a stated spend ceiling.

## Required cost telemetry

Every asynchronous job should emit a structured, non-sensitive cost record with:
- tenant/user internal identifier (never raw audio or personal data);
- job type and outcome;
- input and output duration/bytes;
- queue wait, execution duration, memory/compute class;
- provider/model and hardware class, where applicable;
- retry count and failure category;
- estimated component cost and pricing-version identifier.

Aggregate by day, tenant, job type, and provider. Add safeguards so cost telemetry itself does not become a high-volume cost source.

## Pre-pilot cost review

Do not approve a paid pilot until the owner has selected and documented:
1. target region and AWS account;
2. expected active users and sessions per day;
3. average and maximum uploaded minutes per session;
4. generated minutes per user/month and expected regeneration rate;
5. media retention and output retention;
6. expected concurrency and latency target;
7. chosen voice provider/model and price sheet;
8. monthly platform budget, per-user quota, and alert thresholds.

Produce low/base/high scenarios. Show both total monthly spend and unit economics. Include a stress scenario for retries, abandoned uploads, abuse, and a sudden usage spike.

## Decisions still open

- No provider or GPU class selected.
- No AWS region, account, monthly spend ceiling, or pilot workload approved.
- GuardDuty malware scanning remains disabled pending approval and cost review.
- No hard monthly spend cap is implied by Lambda reserved concurrency or AWS Budgets.
- The five-minute reconciliation scan needs an indexed/bounded design before scaling beyond small pilot data volumes.
- Cost per generated minute cannot be calculated until a provider/model is benchmarked with representative jobs.

## Acceptance criteria

- A reviewed low/base/high monthly cost model exists with dated provider pricing.
- Per-user and global quotas are enforced before paid work is dispatched.
- Provider/GPU execution scales to zero by default and has bounded concurrency/runtime.
- Retry paths are idempotent and bounded.
- Billing alerts and service-level alarms are configured before deployment.
- Cost is observable per successful job and per tenant without logging sensitive media.
- Owner explicitly approves the pilot budget and spend ceiling.
