# Security and Privacy

## Classification
Voice recordings and generated samples are highly sensitive identity-linked media. Provider voice references and consent records are sensitive metadata. Scripts/transcripts may contain personal or confidential content. Keep all of these private.

## Consent and authorized use
Obtain informed affirmative speaker authorization. State synthetic speech/video uses, provider recipients, commercial scope and retention. Version consent. Re-check provider verification and policies. Do not enable non-consensual cloning, impersonation, deception or identity-check bypass. Provide disable and deletion processes.

## Identity and access
Cognito authentication; server-side ownership checks on every request; tenant isolation; least-privilege IAM; separate execution roles; short-lived, object-scoped presigned URLs; MFA options for privileged users.

## Encryption and secrets
TLS in transit; encryption at rest for S3 and DynamoDB; Secrets Manager for provider credentials; no secrets in frontend bundles, logs, source control or CI output. Rotate credentials after suspected exposure.

## Threats and controls
| Threat | Control |
|---|---|
| Account takeover | MFA options, secure sessions, rate limits |
| Cross-tenant access | Ownership checks and negative tests |
| URL leakage | Short expiry, narrow scope, never log URLs |
| Malicious upload | Size/type/duration validation and isolated decoding |
| Spoofed webhook | Signature, timestamp and replay validation |
| Duplicate billable job | Idempotency and provider reconciliation |
| Insider access | Least privilege, audit and access reviews |
| Public media exposure | Block Public Access and policy tests |
| Secret exposure | Secret scanning, push protection, rotation |
| Over-retention | Lifecycle rules and deletion audits |

## Logging
Log request IDs, opaque resource IDs, transitions, durations and error categories. Never log audio, transcripts, presigned URLs, credentials, identity documents or complete provider request bodies.

## Deletion
Deletion spans app metadata, S3 objects, derived files, backups and provider systems. Track each stage and provider confirmation. Explain unavoidable provider/backup retention. Do not mark complete prematurely.

## Public repository boundary
Only generic docs, placeholder variables and non-account-specific templates belong here. All real deployment values and user data stay private.
