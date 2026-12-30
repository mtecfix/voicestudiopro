# Per-user Storage Isolation

## Purpose

Every authenticated account must have an isolated namespace for all user-owned records and media. A user must never be able to read, list, overwrite, delete, or obtain a presigned URL for another user's data by changing an identifier or request parameter.

## Current storage locations

The current AWS SAM foundation defines two persistent stores:

- **Amazon S3** stores recording media bytes in the private `MediaBucket` resource. Public ACLs and public bucket policies are blocked; bucket encryption and versioning are enabled. The upload plan identifies the object-key layout as `raw/{owner}/{session}/{asset}`, where owner is the verified Cognito subject. S3 presigned multipart URLs are issued by the backend and are short-lived bearer credentials.
- **Amazon DynamoDB** stores application metadata and workflow state in the `MetadataTable` resource. Records use `pk = USER#{cognitoSub}` and owner-scoped sort keys such as `SESSION#{sessionId}`, `CONSENT#{consentId}`, and `ASSET#{assetId}`. Media bytes do not belong in DynamoDB.

The bucket and table are provisioned by `template.yaml`; their actual AWS resource names are generated from the deployed SAM stack and exposed as `MediaBucketName` and `MetadataTableName` outputs. The repository does not establish that a live stack has been deployed, so no live AWS account, region, bucket name, or table name is asserted here.

## Isolation model

1. API Gateway validates the Cognito JWT.
2. Lambda derives the owner exclusively from the verified JWT `sub` claim. Never accept an owner/user ID from request JSON, query parameters, headers, or a client-generated path.
3. Every DynamoDB read, write, query, update, and delete uses the authenticated owner's partition key. A resource ID is not authorization.
4. Every S3 key is constructed server-side beneath `raw/{authenticatedSub}/`; validate the prefix again before every S3 operation and before returning a presigned URL.
5. An asset must be proven to belong to a session owned by the same authenticated subject before issuing, resuming, completing, cancelling, reading, or deleting its object.
6. Presigned URLs must be limited to one object and one operation, use short expirations, and never be logged or returned in broad list responses.
7. Administrative/background workers may cross user partitions only for explicitly defined system workflows. Their IAM permissions must be separate from request handlers, narrowly scoped, audited, and must not be reused for ordinary user requests.

## What the current implementation already does

- Cognito JWT authorization is the API's default authorizer.
- The backend obtains the owner from `requestContext.authorizer.jwt.claims.sub`.
- Consent, session, and asset DynamoDB keys are built with `USER#{uid}`.
- Recording object keys are owner-prefixed according to the implementation plan.
- The S3 bucket blocks public access and uses server-side encryption.
- Upload URLs are issued by backend handlers after ownership and consent checks.

These controls provide **application-level tenant isolation**. They do not create a separate S3 bucket or DynamoDB table for every user, and the shared Lambda execution role can technically access the resources allowed by its IAM policy. The per-user folder is a logical prefix, not a separate filesystem or independently administered storage account.

## Required hardening before production

- Add a single tested owner-scoped S3 key builder and reject keys outside the authenticated owner's exact prefix.
- Audit every route and background workflow for cross-tenant access, including resume, completion, cancellation, reconciliation, QA, profile, job, download, and deletion paths.
- Add negative tests using two distinct Cognito subjects: user A must receive a non-disclosing 404/403 when attempting user B's session, asset, consent, profile, job, or object.
- Test that no API route can accept an arbitrary S3 key or owner ID and that presigned URLs cannot be minted for another user's prefix.
- Separate request-handler and background-worker IAM roles. Keep request-handler permissions as narrow as feasible; restrict object actions to the required prefixes and operations. Do not claim IAM enforces per-user isolation when the role policy only permits a shared prefix.
- Consider S3 Access Points or a carefully designed session-tag/STS approach only if stronger storage-layer per-tenant IAM enforcement is required. Validate the exact AWS policy semantics in a non-production account before adopting it.
- Add owner-scoped query/index design for future profile and job records; avoid unscoped scans in user-facing handlers.
- Implement deletion and retention across S3 current versions, noncurrent versions, DynamoDB records, derived media, backups, and provider assets with verifiable outcomes.
- Add audit events for access denials and privileged cross-tenant worker actions without logging media, transcripts, tokens, or presigned URLs.

## Security invariants

- The authenticated Cognito `sub` is the sole tenant identity source.
- No user-facing API accepts a storage key as an authority-bearing input.
- All user-owned metadata is partitioned by the authenticated subject.
- All user media keys are beneath that subject's private prefix.
- A presigned URL is issued only after ownership is re-established server-side.
- Cross-tenant access tests must fail closed.
- A folder/prefix alone is not an authorization boundary; backend checks and IAM restrictions remain mandatory.

## Validation checklist

- [ ] SAM template validation and IAM policy review.
- [ ] Unit tests for key construction, prefix validation, and malformed/foreign owner identifiers.
- [ ] Two-user API isolation tests across every resource lifecycle.
- [ ] S3 tests for foreign-prefix URL issuance and object operations.
- [ ] DynamoDB tests for foreign-partition reads and writes.
- [ ] Background-worker scope and audit tests.
- [ ] Non-production Cognito + API Gateway + DynamoDB + S3 integration tests.
- [ ] Security review before production deployment.
