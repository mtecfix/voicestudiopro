# Decoder runtime decision

PR #15 cannot safely add full audio decoding until the runtime and workload envelope are selected. The current server-side 64-byte signature check and four-segment completeness report are not decoder-backed QA.

## Options

| Runtime | Strengths | Constraints | Fit |
|---|---|---|---|
| Lambda container with pinned FFmpeg/ffprobe | Fits the existing SAM/serverless stack; scale-to-zero; simple SQS-triggered worker; isolated per invocation | 15-minute execution ceiling; package/image supply chain; CPU and temporary storage must be bounded | Best initial option for short, low-volume guided recording segments |
| On-demand ECS Fargate task | More CPU/memory/runtime flexibility; strong container isolation; good for longer files and heavier decode | More infrastructure, networking, image lifecycle and per-task startup/cost management | Better if segments are long, files are large, or decode routinely exceeds Lambda limits |
| AWS Elemental MediaConvert | Managed media processing and scaling | Conversion-oriented; less direct fit for custom speech/silence/clipping QA; adds service configuration and output storage | Consider only if transcoding becomes a product requirement |

## Recommended default

Use an SQS-triggered Lambda container with a pinned, patched FFmpeg/ffprobe build for the first decoder-backed QA implementation, provided the workload is bounded to short guided segments and each asset remains within the existing 200 MiB upload limit.

The worker should:
- Download one asset to bounded ephemeral storage.
- Run ffprobe for container, codec, duration, sample rate and channel metadata.
- Run a full decode-to-null pass with strict wall-clock, output-size, stream-count and resource limits.
- Never execute shell text from object metadata or user input.
- Avoid network access from the decoder process.
- Persist only compact QA JSON and state transitions; never log audio or transcript content.
- Treat malformed input, timeout, decoder crash and unsupported format as distinct outcomes.
- Use SQS redrive/DLQ and idempotent DynamoDB state transitions.

If the expected workload exceeds Lambda's runtime/resource envelope, use Fargate rather than weakening decode limits.

## Inputs needed before PR #15

1. Maximum expected duration per recording segment (for example, 2, 5, 10 or 30 minutes).
2. Expected upload volume/concurrency for the first pilot.
3. Preferred runtime: Lambda container (recommended for short segments) or Fargate (for longer/heavier work).
4. Target AWS region and monthly compute budget ceiling before any deployment.

No cloud resources or paid services are created by this decision note.
