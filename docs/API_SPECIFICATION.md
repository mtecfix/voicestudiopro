# Proposed HTTP API

Base path: /v1. All routes require a valid Cognito JWT unless explicitly documented otherwise. IDs are opaque. Enforce ownership on the backend.

## Recording sessions
| Method | Route | Purpose |
|---|---|---|
| POST | /recording-sessions | Create session and consent reference |
| GET | /recording-sessions/{sessionId} | Read status |
| PATCH | /recording-sessions/{sessionId} | Update allowed metadata |
| POST | /recording-sessions/{sessionId}/assets | Create upload intent |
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
