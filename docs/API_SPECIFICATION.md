# Proposed HTTP API

Base path: /v1. All routes require a valid Cognito JWT unless explicitly documented otherwise. IDs are opaque. Enforce ownership on the backend.

## Recording sessions
| Method | Route | Purpose |
|---|---|---|
| POST | /recording-sessions | Create session and consent reference |
| GET | /recording-sessions/{sessionId} | Read status |
| PATCH | /recording-sessions/{sessionId} | Update allowed metadata |
| POST | /recording-sessions/{sessionId}/assets | Create upload intent |
| POST | /recording-sessions/{sessionId}/assets/{assetId}/resume | Refresh URLs for missing parts |
| POST | /recording-sessions/{sessionId}/assets/{assetId}/complete | Complete upload |
| POST | /recording-sessions/{sessionId}/qa | Start/re-run QA |
| GET | /recording-sessions/{sessionId}/qa | Read QA report |

## Voice profiles
| Method | Route | Purpose |
|---|---|---|
| POST | /voice-profiles | Provision from approved dataset |
| GET | /voice-profiles | List caller profiles |
| GET | /voice-profiles/{profileId} | Read profile |
| POST | /voice-profiles/{profileId}/disable | Block new use |
| DELETE | /voice-profiles/{profileId} | Start deletion |

## Video jobs
| Method | Route | Purpose |
|---|---|---|
| POST | /video-jobs | Submit generation request |
| GET | /video-jobs/{jobId} | Read job status |
| POST | /video-jobs/{jobId}/cancel | Request cancellation |

## Upload intent
Request:
```json
{"contentType":"audio/webm","expectedSizeBytes":4200000,"segmentId":"opaque-segment-id"}
```
Response:
```json
{"assetId":"opaque-asset-id","uploadId":"opaque-upload-id","parts":[{"partNumber":1,"url":"SHORT_LIVED_PRESIGNED_URL"}],"expiresAt":"2026-12-28T12:00:00Z"}
```

## Video job request
```json
{"voiceProfileId":"opaque-profile-id","provider":"configured-video-provider","script":"Approved user-supplied script","options":{"resolution":"1080p","aspectRatio":"16:9"}}
```

## Error shape
```json
{"error":{"code":"PROFILE_NOT_AVAILABLE","message":"The selected profile cannot be used.","requestId":"opaque-request-id","retryable":false}}
```
Never return stack traces, provider secrets, raw vendor payloads, private S3 keys or internal account identifiers.


## Implemented AWS foundation routes

The SAM starter currently implements these authenticated routes. The HTTP API stage is `v1`; route paths below include the stage prefix in the public URL.

### Read recording session status

`GET /v1/recording-sessions/{sessionId}`

Returns the authenticated caller's session state and a list of its assets, including asset and segment IDs, lifecycle state, media type, declared/actual byte sizes and timestamps. Asset records are queried within the caller's DynamoDB partition and filtered by the requested session. The response deliberately omits S3 object keys, multipart upload IDs, presigned URLs, consent references and other internal storage details. Unknown or non-owned sessions return `404 SESSION_NOT_FOUND`. Asset listing follows DynamoDB pagination.

### Create consent record

`POST /v1/consent-records`

```json
{
  "speakerType": "own_voice",
  "termsVersion": "voice-consent-1",
  "purposes": ["recording_capture"],
  "authorizationConfirmed": true
}
```

Returns a generated opaque `consentId`, schema version and creation time. Supported purposes are `recording_capture`, `voice_profile_creation`, `ai_video_generation` and `third_party_provider_processing`. Only explicitly selected purposes are recorded. The record is stored under the authenticated user's partition and is not overwritten.

### Revoke consent record

`POST /v1/consent-records/{consentId}/revoke`

Creates a separate revocation item; the original record is retained. Repeated revocation requests return a conflict from the conditional write. Session creation checks the revocation item using a strongly consistent read.

### Create recording session

`POST /v1/recording-sessions`

```json
{
  "consentId": "opaque-consent-reference",
  "speakerType": "own_voice",
  "authorizationConfirmed": true
}
```

Returns `201` with `sessionId`, `state` and `createdAt`. `speakerType` must be `own_voice` or `explicitly_authorized_speaker`.

### Read dataset segment-completeness report

`GET /v1/recording-sessions/{sessionId}/qa`

Returns a caller-owned, deterministic completeness report for the four required capture segments (`segment-01` through `segment-04`). Only assets in `UPLOADED` count toward coverage. Pending uploads, rejected/canceled assets, missing segments and duplicate uploaded segments are reported separately.

Example response:

```json
{
  "sessionId": "opaque-session-id",
  "reportVersion": 1,
  "scope": "SEGMENT_COMPLETENESS_ONLY",
  "status": "INCOMPLETE",
  "coveragePercent": 50,
  "completedSegmentCount": 2,
  "requiredSegmentCount": 4,
  "segments": [
    { "segmentId": "segment-01", "state": "UPLOADED", "assetId": "opaque-asset-id" },
    { "segmentId": "segment-02", "state": "PENDING", "assetId": "opaque-asset-id" },
    { "segmentId": "segment-03", "state": "MISSING", "assetId": null },
    { "segmentId": "segment-04", "state": "UPLOADED", "assetId": "opaque-asset-id" }
  ],
  "missingSegmentIds": ["segment-03"],
  "pendingSegmentIds": ["segment-02"],
  "retakeSegmentIds": [],
  "duplicateSegmentIds": [],
  "notEvaluated": ["duration", "codec", "sample_rate", "channels", "clipping", "silence", "speech_presence", "noise_floor"],
  "generatedAt": "2026-12-29T00:00:00+00:00"
}
```

`READY_FOR_AUDIO_QA` means all required segment IDs have an uploaded asset; it does not mean the audio has passed acoustic or provider-specific QA. This report does not decode media or evaluate duration, codec, sample rate, channels, clipping, silence, speech presence or noise. Those checks require the separate decoder-backed inspection workflow.

### Create multipart upload intent

`POST /v1/recording-sessions/{sessionId}/assets`

```json
{
  "contentType": "audio/webm",
  "expectedSizeBytes": 4200000,
  "segmentId": "segment-01"
}
```

Returns `assetId`, `uploadId`, `partSizeBytes`, an ordered list of short-lived presigned part URLs and `expiresInSeconds`. Current supported media types are WebM, MP4, MPEG and WAV audio. Maximum declared size is 200 MiB per asset.

Upload each part to its corresponding URL using HTTP PUT. Capture each response's `ETag` header exactly, including quotes.

### Complete multipart upload

`POST /v1/recording-sessions/{sessionId}/assets/{assetId}/complete`

The request body may be empty. The backend obtains the authoritative ordered part list directly from S3 `ListParts`; client-supplied ETags are not trusted. If one or more parts are missing, the API returns `409 UPLOAD_PARTS_INCOMPLETE` and a `missingPartNumbers` array without attempting completion. A missing multipart upload returns `409 UPLOAD_EXPIRED`.

Returns `200` with asset state and actual byte size after S3 completion. The backend verifies actual byte size, normalized content type, and S3 object metadata (`session-id` and `asset-id`) against the upload intent. It also reads at most the first 64 bytes from S3 and checks that the file signature is consistent with the declared WebM, MP4, MPEG or WAV container. A size mismatch is marked `REJECTED_SIZE`; a content-type or object-metadata mismatch is marked `REJECTED_METADATA`; a file-signature mismatch is marked `REJECTED_FORMAT` and returns `400 MEDIA_SIGNATURE_MISMATCH`. Rejected objects remain private in S3 and require an explicit retention/deletion workflow. Header validation is only a format sanity check: it does not decode the media, establish that every frame is valid, scan for malware, detect speech, or replace asynchronous QA.

### Resume multipart upload

`POST /v1/recording-sessions/{sessionId}/assets/{assetId}/resume`

The request body may be empty. The authenticated backend checks session and asset ownership, pending state, and consent revocation, then calls S3 `ListParts`. It returns the part numbers and ETags already accepted by S3, plus fresh short-lived presigned URLs for missing parts only:

```json
{
  "assetId": "opaque-asset-id",
  "partSizeBytes": 8388608,
  "uploadedParts": [{ "partNumber": 1, "etag": "\"etag-from-s3\"" }],
  "missingParts": [{ "partNumber": 2, "url": "SHORT_LIVED_PRESIGNED_URL" }],
  "expiresInSeconds": 600
}
```

The response never exposes the S3 object key or multipart upload ID. Only `UPLOAD_PENDING` assets can be resumed. A revoked consent returns `403 CONSENT_REVOKED`; an expired/aborted multipart upload returns `409 UPLOAD_EXPIRED`. The browser must retain or reacquire the original audio Blob before it can upload missing parts; this API does not persist raw audio in the browser or server.

### Authorization and limitations

API Gateway validates the Cognito JWT. The Lambda derives the owner from the verified JWT subject and checks that the session and asset belong to that subject. Session creation now requires an owned active consent record whose speaker type matches and whose purposes include `recording_capture`; it also checks for a separately stored revocation item. Upload-intent creation and multipart completion also check revocation; completion aborts a pending multipart upload when consent has been revoked. Consent records carry a schema version, terms version, selected purpose list and explicit confirmation. This is an application-level record, not proof of identity, legal capacity, ownership, or provider authorization. The current API does not yet implement provider-specific terms, a legally reviewed consent artifact, a full audit-event stream, or automatic deletion of already uploaded assets after revocation. Do not treat it as a complete legal or production consent program.


### Cancel pending multipart upload

`POST /v1/recording-sessions/{sessionId}/assets/{assetId}/cancel`

Cancels only an upload whose asset state is `UPLOAD_PENDING`. The backend verifies that the session and asset are in the caller's authenticated DynamoDB partition and that the asset belongs to the requested session. It conditionally moves the asset to `CANCELING` before calling S3 `AbortMultipartUpload`, then records the terminal `CANCELED` state. A retry while the asset is `CANCELING` resumes the abort; a repeated request after `CANCELED` returns the same successful state. The API response contains only the asset ID and state.

Requests for uploaded, rejected, completing, or otherwise non-pending assets return `409 UPLOAD_NOT_PENDING`; completed objects are not deleted by this route. Cancellation and completion both claim the asset with conditional DynamoDB state transitions (`UPLOAD_PENDING` to `CANCELING` or `COMPLETING`) before performing the S3 operation, so only one operation can claim a pending upload. S3 `NoSuchUpload` during a cancellation retry is treated as an already-aborted upload.

A scheduled reconciliation process recovers stale `COMPLETING` and `CANCELING` assets. The resume API does not restore a missing browser Blob; persistent browser-side audio retention and user-controlled resume UI remain separate work. The route does not delete completed S3 object versions, change consent records, or replace the bucket's one-day incomplete-multipart lifecycle rule.
