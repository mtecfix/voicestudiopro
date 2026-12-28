# VoiceStudio Pro

A consent-first, provider-neutral voice capture and profile-management platform for AI video workflows.

## Current implementation

The `feat/react-mvp-foundation` branch contains the first React + TypeScript browser prototype:
- Explicit speaker authorization screen.
- Microphone setup and permission handling.
- Guided segment-based recording.
- Local playback and retakes.
- Session review and responsive styling.

## Run the prototype

Requirements: Node.js 20+.

```bash
npm install
npm run dev
```

Open the Vite URL in a supported browser. Microphone capture requires HTTPS or localhost and explicit browser permission.

## Current backend foundation

The same branch now includes an AWS SAM starter (`template.yaml`) with Cognito JWT authorization, API Gateway HTTP API, a private encrypted S3 bucket, DynamoDB metadata, and Lambda routes for recording-session creation and multipart upload intent/completion. See [infrastructure deployment notes](infrastructure/README.md) and the [API specification](docs/API_SPECIFICATION.md).

## Important limitations

The React app now includes an optional Cognito sign-in/sign-up/verification flow when the Vite Cognito environment variables are configured. With Cognito and the API base URL configured, the authorization screen creates a user-scoped, versioned consent record for the recording_capture purpose before continuing. Local-only development remains available when Cognito is not configured. The review screen can now upload captured segments to the authenticated recording session through the multipart upload client and short-lived S3 presigned URLs. Upload is user-initiated; local-only mode remains available when Cognito is not configured. The app now runs first-pass browser-local audio signal checks after capture (duration, peak/RMS level, clipping estimate and quiet-span estimate) and shows advisory findings in session review. The checks do not upload audio or send it to a third-party service; they are not speech recognition, a trained voice-activity detector, media-safety inspection, or provider acceptance. Server-side media inspection, checksum validation, quotas, asynchronous QA, full audit-event workflows, deletion, voice-provider provisioning and video-provider integration remain unimplemented. Consent records are application-level evidence and do not establish identity, legal capacity, ownership or provider-specific authorization. Do not use this as a production voice-data platform or upload real customer voice datasets yet.

### Optional Cognito configuration

Copy .env.example to .env.local and set the deployment outputs for the Cognito user pool, public app client, AWS region and API base URL. Use placeholders in committed files; never commit .env.local. When Cognito variables are absent or retain REPLACE_ placeholders, the app stays in local prototype mode. Cognito sign-in uses email and password; the initial screen supports registration and email confirmation. Configure any additional MFA or account-recovery requirements in the user pool before production use.

## Product and architecture documentation

See [docs/](docs/PRODUCT_OVERVIEW.md) for the product overview, market research, AWS/serverless architecture, cost model, recording workflow, [browser audio quality checks](docs/AUDIO_QUALITY_CHECKS.md), provider adapters, data model, security/privacy, deployment and roadmap.

## Security

Never commit voice recordings, transcripts, consent documents, credentials, actual AWS account identifiers, ARNs or production resource names. See [SECURITY.md](SECURITY.md).
