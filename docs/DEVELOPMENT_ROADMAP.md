# Development Roadmap

## Phase 0 — Foundation
Confirm user requirements, provider policies and consent/legal review. Finalize API contracts and threat model. Create React/TypeScript skeleton, select IaC framework, CI checks and secret-handling model.
**Exit:** architecture accepted; synthetic data only.

## Phase 1 — Recording
Authentication, consent flow, microphone calibration, script/segment model, recording wizard, retakes, resumable upload UX and private S3 upload API.
**Exit:** authorized test recordings upload reliably.

## Phase 2 — Audio QA
Metadata/integrity validation, silence/clipping/level/noise metrics, completeness score, user-facing remediation, queues, DLQ and monitoring.
**Exit:** reproducible QA and clear retake guidance.

## Phase 3 — Voice profiles
Voice adapter, capability/policy checks, explicit submission confirmation, provisioning state machine, profile list, disable and deletion.
**Exit:** authorized user can create/manage provider-backed profile.

## Phase 4 — Video
Video adapter, profile compatibility, job submission/idempotency, webhooks/status dashboard, usage metering and cost confirmation.
**Exit:** supported video generated using authorized profile.

## Phase 5 — Production hardening
Security review, penetration testing, accessibility/browser compatibility, load/failure testing, deletion verification, dashboards/budgets/runbooks and provider pricing/policy revalidation.

## Open decisions
First voice/video vendors; consent wording/jurisdiction; scripts/languages; retention defaults and backup policy; DynamoDB table strategy; CDK vs SAM vs Terraform; team/talent delegation scope.
