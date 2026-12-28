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

## Important limitations

This is a front-end prototype only. Recordings remain in browser memory as temporary object URLs. Authentication, durable persistence, AWS upload, server-side audio QA, voice-provider provisioning and video-provider integration are not yet implemented. Do not use this prototype for production or real customer voice datasets.

## Product and architecture documentation

See [docs/](docs/PRODUCT_OVERVIEW.md) for the product overview, market research, AWS/serverless architecture, cost model, recording workflow, audio QA, provider adapters, data model, security/privacy, deployment and roadmap.

## Security

Never commit voice recordings, transcripts, consent documents, credentials, actual AWS account identifiers, ARNs or production resource names. See [SECURITY.md](SECURITY.md).
