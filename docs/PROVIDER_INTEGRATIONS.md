# Provider Integration Design

## Principles
Keep vendor APIs in backend adapters. Never expose provider secrets to browsers. Normalize states/errors. Store provider job IDs and idempotency keys. Validate webhook signatures, timestamps and replay protection. Advertise capabilities explicitly.

## Voice adapter (proposed TypeScript contract)
```ts
interface VoiceProvider {
  getCapabilities(): Promise<VoiceCapabilities>;
  validateDataset(input: DatasetReference): Promise<ValidationResult>;
  createVoice(input: CreateVoiceInput): Promise<ProviderVoice>;
  getVoice(providerVoiceId: string): Promise<ProviderVoice>;
  deleteVoice(providerVoiceId: string): Promise<DeleteResult>;
}
```

## Video adapter
```ts
interface VideoProvider {
  getCapabilities(): Promise<VideoCapabilities>;
  createVideoJob(input: CreateVideoJobInput): Promise<ProviderVideoJob>;
  getVideoJob(providerJobId: string): Promise<ProviderVideoJob>;
  cancelVideoJob?(providerJobId: string): Promise<CancelResult>;
}
```

## Initial candidates
Voice: ElevenLabs. Evaluate cloning API access, consent/verification, languages, deletion, retention, commercial rights, quotas and rate limits.
Video: HeyGen. Evaluate digital-twin API, accepted voice references, output quality, webhook behavior, cost/minute and identity requirements.

## Checklist
Confirm API plan and terms; consent/identity rules; processing region and retention; deletion API; secret storage; schema validation; idempotency; timeouts; bounded retries; signed webhooks; synthetic-fixture contract tests; usage metering and recovery runbook.

Do not assume voice IDs are portable between providers or that any provider permits every intended use.
