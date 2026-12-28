# VoiceStudio Pro

A provider-neutral platform for guided voice capture, recording-quality assessment, reusable voice-profile management, and integration with AI video-generation services.

**Status:** product and architecture specification. This repository is a documentation baseline, not a deployed service or finished application.

## Product intent
VoiceStudio Pro guides a person through recording their own voice (or a voice they are explicitly authorized to use), evaluates the dataset, creates a reusable provider-backed voice profile, and makes that profile available to supported AI video workflows.

## MVP principles
- React + TypeScript guided recording experience.
- Explicit, versioned speaker authorization and provider-use disclosure.
- Browser microphone calibration, segment capture and retakes.
- Objective audio QA and dataset completeness feedback.
- Private AWS media storage and profile lifecycle management.
- Provider-neutral adapters for voice and video services.
- Serverless-first AWS design; no always-on GPU in the MVP.
- Auditable asynchronous processing, deletion and usage controls.

## Documentation
- [Product overview](docs/PRODUCT_OVERVIEW.md)
- [Market research](docs/MARKET_RESEARCH.md)
- [System architecture](docs/SYSTEM_ARCHITECTURE.md)
- [AWS operations](docs/AWS_OPERATIONS.md)
- [Cost model](docs/COST_MODEL.md)
- [Recording workflow](docs/RECORDING_WORKFLOW.md)
- [Audio processing and QA](docs/AUDIO_PROCESSING.md)
- [Voice profiles](docs/VOICE_PROFILES.md)
- [Provider integrations](docs/PROVIDER_INTEGRATIONS.md)
- [Video workflow](docs/VIDEO_SYNCHRONIZATION.md)
- [API specification](docs/API_SPECIFICATION.md)
- [Database schema](docs/DATABASE_SCHEMA.md)
- [Security and privacy](docs/SECURITY_AND_PRIVACY.md)
- [Deployment guide](docs/DEPLOYMENT_GUIDE.md)
- [Monitoring and recovery](docs/MONITORING_AND_RECOVERY.md)
- [Development roadmap](docs/DEVELOPMENT_ROADMAP.md)

## Proposed stack
React/TypeScript; S3 + CloudFront; Cognito; API Gateway HTTP API; Lambda; S3 private media storage; SQS; Step Functions; DynamoDB; EventBridge; CloudWatch; Secrets Manager. Use MediaConvert or on-demand Fargate for heavier media tasks. External voice/video providers are accessed only through backend adapters.

## Safety boundary
Only use a speaker's voice with informed authorization and in accordance with provider policies. Do not support non-consensual cloning, impersonation, deception, or bypassing provider identity checks.

## Public repository rule
Never commit voice recordings, generated voice samples, transcripts, consent documents, identity documents, credentials, real AWS account identifiers, ARNs, bucket/table/queue names, production logs, or account-specific configuration. See [SECURITY.md](SECURITY.md).

## Limitations
Provider capabilities, pricing, API entitlements and data policies change. Verify them directly before implementation or procurement. No AWS resources or provider credentials are configured by this repository.
