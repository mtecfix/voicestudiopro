# VoiceStudio Pro — Product Overview

## Product definition

VoiceStudio Pro is a consent-first platform for creating, validating, managing and using authorized voice profiles across AI speech agents and talking-head video workflows. It supports individual creators and production teams, with personal workspaces, organizations, explicit resource sharing, auditable permissions and transparent usage controls.

The product is designed around a complete, recoverable lifecycle: authorized audio intake → technical and acoustic QA → reusable voice profile/model → AI speech agents and talking-head video → usage, consent and asset lifecycle management.

## Primary user journeys

### 1. Create and validate a voice dataset
1. Sign in and work in a personal workspace or an organization.
2. Review speaker authorization and purpose-specific consent.
3. Calibrate the microphone and recording environment.
4. Record guided script segments or upload existing recordings.
5. Review playback, retake segments and upload media securely.
6. Run server-side media inspection, dataset completeness and acoustic QA.
7. Review actionable quality findings and correct the dataset before profile creation.

### 2. Create and manage voice profiles
1. Select an authorized dataset.
2. Choose an **Instant Voice Profile** or **Trained Custom Voice Model**.
3. Review expected processing, quality, lifecycle and usage differences.
4. Provision a profile through a provider-neutral interface.
5. Manage versions, access grants, consent, disablement and deletion.
6. Share privately with explicitly authorized team/workspace members when permitted.

Instant profiles use reference-conditioned synthesis or reusable speaker representations without dedicated per-customer fine-tuning. Trained custom models use a larger quality-approved dataset and a managed training/fine-tuning workflow to produce a dedicated versioned artifact.

### 3. Create and publish AI agents
- Create text-to-speech agents and real-time conversational voice agents.
- Configure agents through simple setup or advanced settings.
- Use direct instructions, uploaded knowledge files and authorized connected sources.
- Test agents privately in VoiceStudio Pro.
- Publish through an embeddable web widget.
- Enforce profile access, source-level knowledge authorization, consent, quotas and usage attribution at runtime.

### 4. Generate talking-head video
- Use an approved portrait/avatar and an authorized voice profile.
- Generate speech and synchronize facial/mouth animation to the audio.
- Track the job, provider/model version, output provenance and video usage separately.

## First-release scope

### Accounts, organizations and permissions
- Individual accounts and organizations/workspaces.
- Users can create or join organizations while retaining private personal workspaces.
- Built-in roles: Owner, Admin, Developer, Editor and Viewer.
- Granular resource/action permissions, with server-side authorization.
- Private-by-default voice profiles with explicit, scoped sharing.
- Owner-controlled organization billing with delegated Billing Admin permissions.
- Shared organization credit pool, member-level usage limits and optional approval thresholds for expensive operations.

### Audio and voice
- Guided in-app recording and upload of existing audio.
- Shared consent, validation, provenance, QA and dataset processing for both intake paths.
- English language support at launch.
- Instant Voice Profiles and Trained Custom Voice Models.
- Provider-neutral profile lifecycle and GPU execution contracts.
- Consent evidence and purpose restrictions for recording, profile creation, provider processing, synthesis and video generation as applicable.

### Agents and knowledge
- Text-to-speech and real-time conversational voice agents.
- Browser-based conversational agents inside VoiceStudio Pro.
- Simple and advanced configuration.
- Direct instructions, uploaded documents/text and connected external knowledge sources.
- Private in-platform testing and embeddable web widgets.

### Video
- Talking-head video generation using approved portrait/avatar assets and authorized voice profiles.

### Pricing and usage
- Hybrid subscription plus usage-credit model.
- Separate metering for profile creation/training, generated audio, live conversational sessions and talking-head video.
- Preflight usage/cost estimates where practical.
- Server-side quotas, concurrency controls, organization/member budgets and optional approvals.
- Auditable usage events and versioned pricing rules.

## Deferred scope

The following are intentionally not required for the first release:
- Spanish-language support (planned future addition).
- Inbound/outbound phone and telephony channels.
- General prompt-to-video scene generation.
- Public voice-profile marketplace or public profile publishing.
- Direct public API product for third-party application integrations.
- Unlimited generation.

The architecture should leave room for these capabilities without pulling them into the first-release critical path.

## Architecture direction

- AWS remains the application/control plane: Cognito, API Gateway/Lambda, DynamoDB metadata, SQS/EventBridge orchestration and private S3 media/artifact storage.
- RunPod Serverless is the initial GPU execution platform, defaulting to scale-to-zero. All GPU execution is behind a provider-neutral adapter. Temporary GPU Pods are an exception for training jobs only if Serverless constraints require it.
- ZONOS3-Mini and CosyVoice are evaluation candidates for zero-shot/inference and trained-model paths respectively; neither is production-approved until licensing, quality, deployment and cost benchmarks pass.
- LiveKit Agents is an evaluation candidate for real-time agent orchestration; keep runtime, speech and LLM providers replaceable.
- Talking-head/video processing is asynchronous and provider-neutral.
- S3 is the durable source of truth for media and artifacts. Workers receive short-lived, job-scoped access.
- Persist job state, use idempotency, bounded retries, timeouts, dead-letter handling and reconciliation.
- Enforce tenant/resource permissions and purpose-specific consent on every API and asynchronous job path.
- Keep sensitive audio and derived voice artifacts out of logs. Define retention, revocation, deletion and verification across source media, derived artifacts and provider systems.

## Consent, privacy and safety principles

- Only the speaker's own voice or a third-party voice with documented authorization may be used.
- Consent is purpose-specific and versioned; recording consent alone does not automatically authorize profile creation, synthesis, provider processing or video use.
- Revocation blocks new use and triggers defined handling for queued/in-flight jobs and derived assets.
- Profiles are private by default. Organization membership does not automatically grant access to every resource.
- Tenant isolation, least privilege, auditability and source-level authorization are mandatory.
- Never implement non-consensual cloning, impersonation, deceptive use or provider-safeguard bypasses.

## Current implementation status (not the full product scope)

The current `main` branch is an early recording/upload foundation. It includes:
- React/TypeScript guided recording, playback, retakes and review.
- Optional Cognito authentication and purpose-scoped recording consent.
- User-owned recording sessions and private S3 multipart uploads.
- Authenticated session status and upload cancellation.
- Resumable multipart upload and browser recovery.
- Preliminary browser-local audio signal advisories.
- Server-side bounded container-signature checks.
- Four-segment dataset completeness reporting.
- Frontend/backend tests and GitHub Actions CI.

The following remain unimplemented or incomplete:
- Full decoder-backed media inspection, malware scanning/quarantine and acoustic/speech-presence QA.
- Complete checksum/integrity verification.
- Complete consent revocation, retention, deletion verification and audit lifecycle.
- Organization membership, granular role/permission enforcement and delegated billing.
- Provider-backed Instant Voice Profile and Trained Custom Voice Model provisioning.
- RunPod worker integration and benchmark evidence.
- TTS and real-time conversational agent runtime, knowledge ingestion/retrieval and secure widget publishing.
- Talking-head video job lifecycle and provider integration.
- Subscription entitlements, credits, usage ledger, member/org budgets, approvals and billing reconciliation.
- Production observability, recovery, security hardening and controlled-pilot readiness.

Do not treat the current repository as a production voice-data platform. Do not upload real customer voice datasets until the required security, consent, media-safety and operational gates are satisfied.

## Acceptance criteria for first-release readiness

A release candidate is not ready until:
1. An authorized speaker can record or upload a dataset and complete server-side media and acoustic QA.
2. Consent is purpose-scoped, auditable, revocable and enforced across queued jobs, profiles, agents and video.
3. Users can create and manage both Instant Voice Profiles and Trained Custom Voice Models through provider-neutral contracts.
4. Personal and organization resources are isolated and permission-checked server-side, including cross-user and cross-organization negative tests.
5. TTS and browser conversational agents can use only authorized profiles and knowledge sources.
6. Users can privately test and publish secure embeddable web widgets.
7. Talking-head video jobs can be submitted, tracked and metered using approved assets.
8. Usage, credits, budgets, member limits and approvals are enforced server-side with auditable billing events.
9. Automated tests, security review, license review, performance/cost benchmarks and operational recovery checks pass.
10. Production or pilot deployment is explicitly approved after all release gates pass.
