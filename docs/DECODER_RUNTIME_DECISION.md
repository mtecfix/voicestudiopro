# Decoder runtime decision

**Status:** recommended default for implementation planning; not deployed or approved for production. The current server-side 64-byte signature check and four-segment completeness report are not decoder-backed QA.

## Workload facts and open bounds

- The current upload API enforces a maximum object size of 200 MiB.
- Guided recording currently expects four required segments.
- The product scope is English-first and requires technical inspection before an asset is eligible for profile/model processing.
- Maximum segment duration, expected pilot concurrency/throughput, AWS region and monthly processing budget have not yet been established. Do not invent these values or silently treat the 200 MiB size limit as a duration limit.

## Options

| Runtime | Strengths | Constraints | Fit |
|---|---|---|---|
| Lambda container with pinned FFmpeg/ffprobe | Fits the existing SAM/serverless stack; scales to zero; simple SQS-triggered worker; isolated per invocation | 15-minute execution ceiling; image/package supply chain; CPU, memory and ephemeral storage must be bounded | Recommended initial option for short guided recording segments |
| On-demand ECS Fargate task | More CPU/memory/runtime flexibility; strong container isolation; suitable for longer files and heavier decode | More infrastructure, networking, image lifecycle and per-task startup/cost management | Fallback if representative 200 MiB workloads cannot reliably finish inside Lambda limits |
| AWS Elemental MediaConvert | Managed media processing and scaling | Conversion-oriented; less direct fit for custom speech/silence/clipping QA; adds service configuration and output storage | Consider only if transcoding becomes a product requirement |

## Recommended default

Use an SQS-triggered Lambda container with a pinned, patched FFmpeg/ffprobe build for the first decoder-backed QA implementation, subject to representative workload benchmarks. Keep the decoder in a separate worker, never in the public API Lambda.

The worker should:

- Download one asset to bounded ephemeral storage.
- Run ffprobe for container, codec, duration, sample rate and channel metadata.
- Run a full decode-to-null pass with strict wall-clock, output-size, stream-count, memory and CPU limits.
- Never execute shell text from object metadata or user input.
- Disable network access for the decoder process.
- Verify the exact owner/session/asset mapping, S3 object version, current asset state and consent before processing.
- Persist compact QA JSON and normalized failure codes only; never log audio, transcripts or waveform content.
- Treat malformed input, timeout, decoder crash, unsupported format and malware detection as distinct outcomes.
- Use idempotent state transitions, bounded retries, SQS redrive/DLQ and reconciliation.

If representative workload benchmarks show the Lambda limits cannot be met, use Fargate rather than weakening decode limits.

## Decisions required before deployment

1. Set a maximum guided-segment duration and verify it against the 200 MiB upload ceiling.
2. Estimate peak upload and inspection concurrency for the intended pilot.
3. Select the target AWS region and monthly cost ceiling.
4. Confirm the pinned FFmpeg/ffprobe distribution, licensing, patch process and image provenance.
5. Approve a non-production environment before provisioning or running cloud integration tests.

These values are not blockers to defining the event contract, state machine, pure validation logic or synthetic unit tests. They are deployment and capacity gates. No cloud resources or paid services are created by this decision note.
