# Cost Model

## Cost layers
1. AWS platform: storage, requests, Lambda duration, orchestration, logs, CDN egress and optional media processing.
2. External vendors: voice cloning/hosting, speech generation, avatar/video generation and usage credits.

For a small MVP, external provider usage is likely to exceed the AWS control-plane bill.

## AWS planning envelope
A low-volume development/personal deployment may fit roughly **US$3–$25/month** for the serverless application layer. This is a planning estimate, not a quote. It assumes low request volume, modest storage, no always-on compute, limited egress and no significant video transcoding. Region, free tier, logging, encryption, retention and traffic change the result.

Included categories: S3, Lambda, API Gateway HTTP API, DynamoDB on-demand, SQS, EventBridge, Step Functions, CloudFront, CloudWatch and Cognito.

## Provider examples from research snapshot
- ElevenLabs Creator around $22/month; Pro around $99/month, subject to plan limits and current terms.
- HeyGen API examples: approx. $3/min Avatar 6 Turbo 1080p; $6/min Avatar 6 1080p; $7.20/min Avatar V Digital Twin.

| Video duration | $3/min | $6/min | $7.20/min |
|---:|---:|---:|---:|
| 5 min | $15 | $30 | $36 |
| 10 min | $30 | $60 | $72 |
| 30 min | $90 | $180 | $216 |
| 60 min | $180 | $360 | $432 |

Simple rate multiplication only; excludes retries, premium options, taxes, credits, storage and other vendor charges.

## Planning envelopes
Light personal use: roughly $40–$80/month. Regular use: $75–$150/month. Heavy use: $200–$550/month. These are scenario envelopes, not guarantees.

## Storage arithmetic
48 kHz mono 24-bit PCM is 144,000 bytes/second. A 90-minute recording is about 778 MB before overhead or extra copies. Stereo doubles raw payload; compressed browser audio may be smaller. Generated video can dominate storage.

## Cost controls
Direct S3 upload; quota duration, retained bytes, profiles and generated minutes; expire abandoned multipart uploads; limit retries; require confirmation before billable jobs; use idempotency; track usage by user/provider; add budgets and anomaly alerts.

## Pricing references
AWS Lambda https://aws.amazon.com/lambda/pricing/
API Gateway https://aws.amazon.com/api-gateway/pricing/
S3 https://aws.amazon.com/s3/pricing/
DynamoDB https://aws.amazon.com/dynamodb/pricing/
Fargate https://aws.amazon.com/fargate/pricing/
MediaConvert https://aws.amazon.com/mediaconvert/pricing/
ElevenLabs https://elevenlabs.io/pricing
HeyGen API https://www.heygen.com/api-pricing
