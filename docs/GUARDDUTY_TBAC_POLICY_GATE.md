# GuardDuty S3 tag-based access-control policy gate

**Status:** Design only. No bucket policy, GuardDuty plan, service role, or AWS resource is created by this change.

## Objective

Make the raw recording prefix unreadable to application roles until the exact S3 object version has the GuardDuty malware tag:

`GuardDutyMalwareScanStatus=NO_THREATS_FOUND`.

The application-side ordering is already designed so that the API and reconciler do not read object bytes, and the inspection worker checks the exact version's scan tag before downloading it. This document defines the additional S3 resource-policy gate. It is not deployment-ready until the non-production tests below pass.

## AWS-supported policy pattern

AWS's current GuardDuty TBAC guide documents a bucket-policy pattern with two explicit denies:

1. Deny `s3:GetObject` and `s3:GetObjectVersion` unless the existing object tag is `NO_THREATS_FOUND`, while exempting the GuardDuty Malware Protection assumed-role session and its dedicated configured IAM role.
2. Deny `s3:PutObjectTagging` when a request attempts to modify the GuardDuty scan-status tag, except for those same GuardDuty principals.

Reference implementation and exact principal ARN shape: [AWS GuardDuty TBAC guide](https://docs.aws.amazon.com/guardduty/latest/ug/tag-based-access-s3-malware-protection.html).

**Do not copy the example placeholders into the template.** Resolve the actual account ID, dedicated GuardDuty role ARN, and GuardDuty assumed-role session ARN from the authorized non-production setup. Validate the principal exception against the configured role and AWS documentation before deployment.

## Critical role separation

- **GuardDuty scan role:** dedicated to the Malware Protection for S3 plan. Trust only the GuardDuty service as documented. It must not be assumable by the application, users, or general-purpose workloads.
- **Recording API role:** must not be in the bucket-policy read exception. It has no raw-byte read permission.
- **Upload reconciler role:** must not be in the bucket-policy read exception. It lists versions, checks tags, aborts multipart uploads, and deletes exact versions only.
- **Inspection worker role:** must not be in the bucket-policy read exception. Its identity policy permits exact-version reads, but the bucket policy must deny those reads until the exact version is tagged clean.
- **Human incident-response role:** if access to quarantined objects is operationally required, define a separate, tightly controlled break-glass path with audit and approval. Do not silently exempt the application worker.

The GuardDuty role exception is necessary for scanning/tagging. It is also powerful: because the documented policy exempts that role from the read deny, its trust and permissions must remain isolated. Reusing the worker or API role as the GuardDuty role would defeat the intended pre-scan boundary.

## Policy scope and behavior

Apply the read and tag-integrity denies only to the raw recording object resource scope (the deployed bucket's `raw/*` object ARN pattern), not to unrelated bucket objects.

Expected behavior:

| Exact version tag | API / reconciler raw-byte read | Worker exact-version read | GuardDuty scan/tag |
|---|---|---|---|
| Missing / scan pending | Denied | Denied | Allowed through dedicated GuardDuty role |
| `NO_THREATS_FOUND` | Still denied by application IAM | Allowed only if worker IAM permits | Complete |
| `THREATS_FOUND` | Denied | Denied | Complete |
| `UNSUPPORTED`, `ACCESS_DENIED`, `FAILED` | Denied | Denied | Complete or failed status |
| Tag cannot be read / unknown | Fail closed in application | Fail closed in application | Investigate |

The worker's identity policy should grant `s3:GetObjectVersion` only on `raw/*`; the bucket policy supplies the scan-status condition. The application must continue to check the exact `VersionId` tag before download. A clean tag on a different version must never authorize a pending version.

Keep `s3:GetObjectVersionTagging` narrowly scoped to the API/reconciler only where the code actually checks dispatch state. This is metadata access, not raw object-body retrieval. Keep exact-version deletion separate from read authorization; revocation cleanup must continue to delete only the persisted or unambiguously discovered version.

## Tag integrity

GuardDuty's scan tag is an authorization input. Application roles and ordinary users must not be able to forge, replace, or remove it. Use the documented `s3:PutObjectTagging` deny pattern, and test both attempts to add a clean tag and attempts to overwrite/remove an existing scan-status tag.

Also review all other tag-writing paths, including `PutObjectTagging`, `PutObjectVersionTagging`, and any tagging operations available through multipart completion or administrative roles. Do not assume a single API action covers every S3 tag mutation without checking the current S3 service authorization reference.

If the bucket is ever placed under AWS Organizations tag controls, ensure the organization-level policy does not allow another principal to modify GuardDuty's status tag.

## Operational constraints

- GuardDuty object tagging is optional and has an associated usage cost; it must be enabled before the relevant objects are uploaded for the scan tag to be available.
- GuardDuty documents the possible tag values as `NO_THREATS_FOUND`, `THREATS_FOUND`, `UNSUPPORTED`, `ACCESS_DENIED`, and `FAILED`. Every value other than `NO_THREATS_FOUND` remains unreadable to the worker.
- S3 object tagging has a finite per-object tag limit. GuardDuty documents a default maximum of 10 tags; tag saturation can prevent the scan tag from being written. Treat a missing tag as pending/manual review, never as clean.
- Keep the GuardDuty service role, EventBridge/S3 notifications, optional KMS permissions (if encryption changes), and plan lifecycle in the deployment runbook. Do not hand-author an incomplete service role.
- The current SAM bucket uses versioning and SSE-S3. Any later move to SSE-KMS requires validating GuardDuty KMS decrypt/data-key permissions and key policy before enabling scanning.

References:
- [GuardDuty TBAC policy example](https://docs.aws.amazon.com/guardduty/latest/ug/tag-based-access-s3-malware-protection.html)
- [GuardDuty scan workflow and tag values](https://docs.aws.amazon.com/guardduty/latest/ug/how-malware-protection-for-s3-gdu-works.html)
- [GuardDuty role permissions](https://docs.aws.amazon.com/guardduty/latest/ug/malware-protection-s3-iam-policy-prerequisite.html)
- [S3 policy keys and ListBucketVersions prefix condition](https://docs.aws.amazon.com/AmazonS3/latest/userguide/amazon-s3-policy-keys.html)

## Required non-production integration tests

Run only after the owner authorizes a non-production AWS account/role, region, stack name, and spending ceiling.

1. Upload synthetic objects and prove missing/pending versions cannot be downloaded by API, reconciler, worker, or ordinary application principals.
2. Prove GuardDuty can scan and tag an uploaded object using only the dedicated service role.
3. Prove the worker can read the exact version only after that version receives `NO_THREATS_FOUND`.
4. Prove a clean older version does not authorize a newer untagged version, and a clean current version does not authorize a different pending version ID.
5. Prove threat, unsupported, access-denied, failed, and missing-tag versions remain unreadable.
6. Prove API and reconciler cannot read raw bytes even after a clean tag because their identity policies do not grant object reads.
7. Prove application roles cannot forge, overwrite, or remove the GuardDuty scan-status tag.
8. Prove revocation/cancellation can delete only the exact intended version without granting read access.
9. Prove GuardDuty scanning/tagging still works with the bucket policy in place; capture scan status and CloudTrail evidence.
10. Verify the policy does not unintentionally deny unrelated bucket operations or block multipart upload completion.

## Release gate

This remains a documentation-only proposal. Do not add the bucket policy to `template.yaml`, create a GuardDuty Malware Protection plan, enable object tagging, deploy, or incur GuardDuty/tagging costs without explicit owner approval and an agreed non-production spend ceiling.
