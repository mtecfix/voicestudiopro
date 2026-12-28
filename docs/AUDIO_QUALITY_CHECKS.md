# Browser Audio Quality Checks

VoiceStudio Pro performs first-pass signal checks in the browser after a segment is captured. The decoded audio is analyzed locally with the Web Audio API; this check does not upload audio or send it to a third-party service.

## Metrics

- **Duration:** decoded audio duration in seconds.
- **Peak level:** maximum absolute sample amplitude, expressed in dBFS.
- **RMS level:** root-mean-square sample level, expressed in dBFS. This is a signal-level indicator, not a standards-compliant integrated loudness measurement.
- **Clipping estimate:** percentage of frames with at least one channel sample at or above 0.999 full scale.
- **Silence estimate:** percentage of frames whose across-channel RMS is below 0.01 (approximately -40 dBFS).
- **Longest quiet span:** longest continuous span below the silence threshold.

## Current feedback heuristics

The review screen flags segments shorter than three seconds, peaks above -1 dBFS or clipping above 0.1%, RMS below -35 dBFS, and silence above 55% or a quiet span longer than 2.5 seconds. These are advisory heuristics, not acceptance criteria or a speech-recognition result.

A segment can have reasonable signal metrics and still contain noise, reverberation, distortion, poor articulation, an incorrect speaker, or unsuitable performance. Always listen to the recording. Silence detection may classify pauses or quiet speech as silence; clipping detection is an estimate and does not reconstruct clipped audio.

## Privacy and limitations

- Analysis runs in the browser against the locally captured Blob.
- No waveform, audio sample, transcript, or metric is sent to an external QA service.
- Metrics are held in page state and are not included in the metadata-only session manifest.
- The analysis requires browser support for Web Audio decoding and may fail for a codec the browser cannot decode.
- This is not a trained voice-activity detector, speech intelligibility assessment, identity check, consent check, or provider approval.
