# Security Policy

## Scope
This public repository contains architecture and operational documentation only. It must not contain user voice data, personal information, secrets, or account-specific infrastructure details.

## Reporting
Do not publish exploit details, credentials, private recordings or personal data in a public issue. Use GitHub private vulnerability reporting if enabled, or another private channel agreed with the maintainer.

## Never commit
- AWS keys, session tokens, private keys, certificates, passwords, OAuth tokens or provider API keys.
- AWS account IDs, real ARNs, actual resource names, private endpoints or production configuration.
- Voice recordings, generated voice samples, transcripts, embeddings or person-linked provider voice IDs.
- Consent forms, identity documents, customer exports or production logs.
- Unredacted screenshots or diagnostic bundles.

## Required controls
- Runtime secrets in AWS Secrets Manager or an equivalent managed secret store.
- Least-privilege IAM roles and short-lived credentials.
- Private media buckets with S3 Block Public Access.
- Authenticated and authorized profile/media operations.
- Secret scanning and push protection where available; run Gitleaks in CI.
- Dependency and infrastructure review.
- Rotate any exposed secret immediately; removing it from Git history alone is insufficient.

This project is not yet a production service.
