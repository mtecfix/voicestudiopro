# Database Schema

## Strategy
DynamoDB stores application metadata and workflow state. S3 stores media bytes. Use opaque IDs; avoid personal data in partition/sort keys.

## Logical entities
| Entity | Partition key | Sort key | Attributes |
|---|---|---|---|
| User | USER#{userId} | PROFILE | status, createdAt, preferences |
| Consent | USER#{userId} | CONSENT#{consentId} | version, purpose, providerScope, acceptedAt, revokedAt |
| Session | USER#{userId} | SESSION#{sessionId} | state, scriptVersion, timestamps |
| Asset | SESSION#{sessionId} | ASSET#{assetId} | objectKey, contentType, duration, checksum, qaState |
| Voice profile | USER#{userId} | VOICE#{profileId} | provider, providerVoiceRef, state, consentId |
| Video job | USER#{userId} | JOB#{jobId} | provider, providerJobRef, state, estimatedCost |
| Audit | USER#{userId} | AUDIT#{timestamp}#{eventId} | action, resource, outcome |

This is a logical model. Validate access patterns before choosing single-table or multi-table implementation.

## Indexes
Potential GSIs: state/updatedAt for admin queues; provider job reference for webhook correlation; tenant/createdAt for usage reporting. Avoid scans in user-facing paths.

## TTL
Use TTL for expired upload intents, temporary processing state and safe idempotency records. TTL is not a deletion strategy for S3 media or provider voice assets.

## Consistency
Use conditional writes for state transitions; idempotency keys for billable jobs; record provider request IDs before retrying uncertain submissions; use transactions when consent and submission state must change atomically; keep audit events append-only where practical.
