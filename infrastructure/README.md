# Infrastructure

This branch now includes an AWS SAM starter in `template.yaml` and a Python Lambda handler in `backend/app.py`.

## Resources

- Cognito User Pool and public SPA client (SRP sign-in; no client secret).
- API Gateway HTTP API with Cognito JWT authorizer.
- Lambda endpoints to create recording sessions, create S3 multipart upload intents, and complete multipart uploads.
- DynamoDB on-demand metadata table with server-side encryption and TTL for pending asset metadata.
- Private S3 media bucket with Block Public Access, bucket-owner-enforced ownership, default encryption, versioning, CORS restricted to the configured origin, and automatic abort of incomplete multipart uploads.

## Deploy

Requirements: AWS CLI, AWS SAM CLI, and an AWS account/role with permission to create the listed resources.

Use a dedicated non-production AWS account or isolated development environment. Choose the region and exact browser origin before deploying.

```bash
sam validate --lint
sam build
sam deploy --guided
```

Set `AllowedOrigin` to the exact HTTPS origin that will host the SPA. The default is for local Vite development only. Keep the generated stack outputs in private deployment configuration; do not commit them.

## API routes

The HTTP API stage is `v1` and all routes require a Cognito JWT.

- `POST /v1/recording-sessions`
- `POST /v1/recording-sessions/{sessionId}/assets`
- `POST /v1/recording-sessions/{sessionId}/assets/{assetId}/complete`

The Lambda derives the owner from the verified JWT subject and scopes all DynamoDB reads/writes to that subject. S3 keys are generated server-side. Upload part URLs expire after ten minutes. The current upload limit is 200 MiB per asset, using 8 MiB parts.

## Important production gaps

This is an infrastructure and API foundation, not a production-ready voice-data platform.

- The supplied consent reference is stored but is not yet resolved against an authoritative, versioned consent record. The request checkbox is not legal proof or provider approval.
- There is no upload-intent cancellation endpoint, quota enforcement, malware/media decoding inspection, duration validation, checksum validation, QA workflow, deletion workflow, audit-event stream, or provider integration yet.
- The browser UI is not connected to these endpoints and does not currently upload audio.
- Add alarms, budgets, WAF/rate controls where appropriate, access-log retention, KMS customer-managed keys if required, and automated security/IaC policy tests before production.
- Verify Cognito user lifecycle, email verification, account recovery, and authorization flows in the target environment.
- Never log presigned URLs, media, transcripts, consent content, tokens, or provider secrets.

Never commit actual AWS account IDs, ARNs, bucket names, deployment outputs, credentials, state files, recordings, transcripts, consent documents, or personal data.
