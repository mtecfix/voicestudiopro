# Audio Processing and Quality Assurance

## Purpose
Screen a dataset for technical usability and provider-specific completeness. QA is coaching and validation, not a guarantee of voice model quality.

## Metrics
- Duration and required segment completeness.
- Codec, container, sample rate and channel count.
- Peak level and clipping.
- RMS/loudness consistency.
- Leading/trailing/internal silence.
- Noise floor and estimated speech-to-noise ratio.
- Speech activity/presence.
- Optional language/script coverage checks where lawful and appropriate.

## Pipeline
1. Verify object size, content type and S3 metadata at upload completion.
2. Read a bounded 64-byte S3 range and validate the declared container signature (WebM, MP4, MPEG or WAV). This is a format sanity check only.
3. Decode in a bounded, isolated worker.
4. Extract duration, codec, sample rate, channels and peak metrics.
5. Measure silence and speech activity.
6. Normalize only to a documented provider target.
7. Persist compact QA JSON.
8. Present actionable findings.
9. Delete temporary files under retention policy.

## Runtime selection
Browser Web Audio for live level meter and preview; Lambda for bounded inspection and short QA; MediaConvert or on-demand Fargate for heavier transcoding. GPU inference is not MVP. Lambda max runtime is 15 minutes and has no GPU; avoid loading long media entirely into memory.

## Example QA result
```json
{
  "assetId": "opaque-asset-id",
  "durationSeconds": 42.6,
  "sampleRateHz": 48000,
  "channels": 1,
  "peakDbfs": -1.8,
  "clippingDetected": true,
  "silenceRatio": 0.12,
  "speechDetected": true,
  "status": "RETAKE_RECOMMENDED",
  "findings": [{
    "code": "CLIPPING",
    "severity": "ERROR",
    "recommendation": "Lower input gain and re-record this segment."
  }]
}
```

Use opaque IDs. Do not log audio, transcripts, waveform data or personal details.


## Current implemented boundary

Upload completion now checks object size, content type, S3 metadata and the first 64 bytes of the file header. The same signature check is applied during stale completion reconciliation. Unsupported or mismatched signatures are marked REJECTED_FORMAT. This does not decode the stream, verify duration/sample rate/channels, scan for malware, or measure speech. Those remain part of the decoder-backed asynchronous worker and are not implemented yet.


## Dataset completeness report

The authenticated session QA endpoint currently reports only whether all four required guided segment IDs have an uploaded asset. It distinguishes uploaded, pending, missing, rejected/retake and duplicate segments and returns a deterministic coverage percentage. A status of READY_FOR_AUDIO_QA means the dataset is complete enough to enter deeper inspection; it is not a claim that the recordings are technically or acoustically suitable. Duration, codec, sample rate, channels, clipping, silence, speech presence and noise remain unevaluated until the decoder-backed worker is implemented.
