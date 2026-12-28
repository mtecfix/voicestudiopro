# Market Research and Positioning

**Research snapshot:** December 2026. Vendor features, prices and API entitlements change; verify directly before purchase.

## Comparable products

| Product | Relevant overlap | Research notes |
|---|---|---|
| Descript | Voice cloning integrated into audio/video editing; prompted recording | Consumer creator workflow with editing and voice features |
| ElevenLabs | Instant/professional voice cloning, TTS and APIs | Candidate initial voice provider; researched Creator pricing around $22/month and Pro around $99/month |
| Captions | AI Twin/personalized video and voice/avatar workflow | Competes in end-to-end creator video production |
| HeyGen | AI avatars, digital twins, video generation and API | Researched API examples: approx. $3/min Avatar 6 Turbo 1080p, $6/min Avatar 6 1080p, $7.20/min Avatar V Digital Twin |

## Positioning
This is not an empty market. VoiceStudio Pro should not compete by claiming to invent voice cloning. Its potential differentiation is the control plane around voice assets:
- Guided recording curriculum with segment-level retakes.
- Objective quality and dataset completeness feedback.
- Speaker authorization and provenance records.
- Provider-neutral voice profile registry.
- Private AWS-controlled storage and retention.
- Reusable voice handoff to multiple video engines.
- Auditable lifecycle, usage and deletion management.

## Initial integration strategy
Evaluate ElevenLabs as the first voice adapter and HeyGen as the first video adapter. Keep each behind an interface so vendors can be replaced independently. Do not assume a provider accepts arbitrary third-party voices, permits every use, or allows cross-provider profile portability. Verify speaker verification, consent, commercial rights, data retention, deletion, rate limits and API plan entitlements.

## Vendor references
- Descript pricing: https://www.descript.com/pricing
- Descript AI voices: https://www.descript.com/ai-voices
- ElevenLabs pricing: https://elevenlabs.io/pricing
- ElevenLabs voice cloning: https://elevenlabs.io/voice-cloning
- Captions: https://www.captions.ai/
- HeyGen API pricing: https://www.heygen.com/api-pricing

## Caveats
Published prices may exclude taxes, overages, credits, retries, concurrency and enterprise terms. A consumer subscription feature does not necessarily imply API access. Review vendor terms and data processing agreements before sending user media.
