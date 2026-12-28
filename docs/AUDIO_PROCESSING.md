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
1. Verify object integrity and metadata.
2. Decode in a bounded, isolated worker.
3. Extract duration, codec, sample rate, channels and peak metrics.
4. Measure silence and speech activity.
5. Normalize only to a documented provider target.
6. Persist compact QA JSON.
7. Present actionable findings.
8. Delete temporary files under retention policy.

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
