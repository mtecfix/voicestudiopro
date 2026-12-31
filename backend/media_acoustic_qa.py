"""Bounded speech-presence and recording-quality checks for decoded audio.

The metrics are technical heuristics, not a voice-quality score. Thresholds
must be tuned against a representative, consented evaluation corpus before
production use. No waveform or transcript content is returned or persisted.
"""
import math
import subprocess
import sys
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class AcousticQaError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class AcousticQaThresholds:
    min_speech_ratio: float = 0.02
    max_silence_ratio: float = 0.95
    max_clipping_ratio: float = 0.005
    silence_threshold_dbfs: float = -50.0
    vad_mode: int = 2


@dataclass(frozen=True)
class AcousticQaResult:
    schema_version: int
    passed: bool
    error_code: str | None
    speech_ratio: float
    silence_ratio: float
    clipping_ratio: float
    peak_dbfs: float
    rms_dbfs: float
    analyzed_duration_seconds: float
    vad_mode: int


def _validate_thresholds(thresholds: AcousticQaThresholds) -> None:
    for value in (
        thresholds.min_speech_ratio,
        thresholds.max_silence_ratio,
        thresholds.max_clipping_ratio,
    ):
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("Acoustic QA ratios must be between zero and one.")
    if not math.isfinite(thresholds.silence_threshold_dbfs) or not -120 <= thresholds.silence_threshold_dbfs <= 0:
        raise ValueError("Silence threshold must be a finite dBFS value.")
    if isinstance(thresholds.vad_mode, bool) or thresholds.vad_mode not in (0, 1, 2, 3):
        raise ValueError("WebRTC VAD mode must be between zero and three.")


def _dbfs(amplitude: float) -> float:
    if amplitude <= 0:
        return -120.0
    return max(-120.0, 20.0 * math.log10(amplitude / 32768.0))


def inspect_acoustic_quality(
    file_path: str | Path,
    duration_seconds: float,
    limits,
    thresholds: AcousticQaThresholds = AcousticQaThresholds(),
    ffmpeg_path: str = "ffmpeg",
    runner: Callable = subprocess.run,
    vad_factory: Callable | None = None,
) -> AcousticQaResult:
    """Decode bounded mono 16 kHz PCM and compute speech/silence/clipping metrics."""
    _validate_thresholds(thresholds)
    if not math.isfinite(duration_seconds) or duration_seconds <= 0 or duration_seconds > limits.max_duration_seconds:
        raise AcousticQaError("ACOUSTIC_DURATION_INVALID", "Audio duration is outside the acoustic QA limit.")
    if limits.timeout_seconds <= 0:
        raise ValueError("Decoder timeout must be positive.")

    path = Path(file_path)
    if path.is_symlink() or not path.is_file():
        raise AcousticQaError("ACOUSTIC_FILE_UNAVAILABLE", "Audio file is missing or is not a regular file.")

    sample_rate = 16000
    frame_duration_ms = 20
    frame_samples = sample_rate * frame_duration_ms // 1000
    frame_bytes = frame_samples * 2
    max_pcm_bytes = int(math.ceil(duration_seconds * sample_rate * 2)) + frame_bytes
    if max_pcm_bytes > int(math.ceil(limits.max_duration_seconds * sample_rate * 2)) + frame_bytes:
        raise AcousticQaError("ACOUSTIC_OUTPUT_LIMIT", "PCM output exceeded the configured duration limit.")

    command = [
        ffmpeg_path, "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-protocol_whitelist", "file", "-i", str(path),
        "-map", "0:a:0", "-vn", "-sn", "-dn",
        "-ac", "1", "-ar", str(sample_rate), "-t", f"{duration_seconds:.6f}",
        "-f", "s16le", "pipe:1",
    ]
    try:
        result = runner(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=limits.timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AcousticQaError("ACOUSTIC_TIMEOUT", "Acoustic analysis exceeded its time limit.") from exc
    except OSError as exc:
        raise AcousticQaError("ACOUSTIC_DECODER_UNAVAILABLE", "The acoustic decoder could not be started.") from exc

    if getattr(result, "returncode", 1) != 0:
        raise AcousticQaError("ACOUSTIC_DECODE_FAILED", "Audio could not be decoded for acoustic analysis.")
    pcm = result.stdout or b""
    if isinstance(pcm, str):
        pcm = pcm.encode("latin1")
    if not isinstance(pcm, (bytes, bytearray)) or len(pcm) > max_pcm_bytes:
        raise AcousticQaError("ACOUSTIC_OUTPUT_LIMIT", "PCM output exceeded its size limit.")

    complete_bytes = len(pcm) - (len(pcm) % frame_bytes)
    if complete_bytes < frame_bytes:
        raise AcousticQaError("ACOUSTIC_AUDIO_TOO_SHORT", "Audio is too short for acoustic analysis.")
    pcm = bytes(pcm[:complete_bytes])

    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()

    if vad_factory is None:
        try:
            import webrtcvad
        except ImportError as exc:
            raise AcousticQaError("VAD_UNAVAILABLE", "WebRTC voice activity detection is unavailable.") from exc
        vad_factory = webrtcvad.Vad

    try:
        vad = vad_factory(thresholds.vad_mode)
    except Exception as exc:
        raise AcousticQaError("VAD_UNAVAILABLE", "WebRTC voice activity detection could not be initialized.") from exc

    total_frames = complete_bytes // frame_bytes
    voiced_frames = 0
    silent_frames = 0
    clipped_samples = 0
    peak = 0
    square_sum = 0
    total_samples = len(samples)
    silence_amplitude = 32768.0 * (10.0 ** (thresholds.silence_threshold_dbfs / 20.0))

    for frame_index in range(total_frames):
        start = frame_index * frame_samples
        frame_samples_view = samples[start:start + frame_samples]
        frame_bytes_view = pcm[frame_index * frame_bytes:(frame_index + 1) * frame_bytes]
        try:
            if vad.is_speech(frame_bytes_view, sample_rate):
                voiced_frames += 1
        except Exception as exc:
            raise AcousticQaError("VAD_ERROR", "WebRTC voice activity detection failed.") from exc

        frame_square_sum = 0
        for sample in frame_samples_view:
            magnitude = abs(sample)
            if magnitude > peak:
                peak = magnitude
            if magnitude >= 32760:
                clipped_samples += 1
            frame_square_sum += sample * sample
        square_sum += frame_square_sum
        frame_rms = math.sqrt(frame_square_sum / frame_samples)
        if frame_rms <= silence_amplitude:
            silent_frames += 1

    speech_ratio = voiced_frames / total_frames
    silence_ratio = silent_frames / total_frames
    clipping_ratio = clipped_samples / total_samples
    rms = math.sqrt(square_sum / total_samples)
    peak_dbfs = _dbfs(float(peak))
    rms_dbfs = _dbfs(rms)
    analyzed_duration = total_frames * frame_duration_ms / 1000.0

    error_code = None
    if speech_ratio < thresholds.min_speech_ratio:
        error_code = "NO_SPEECH"
    elif silence_ratio > thresholds.max_silence_ratio:
        error_code = "EXCESSIVE_SILENCE"
    elif clipping_ratio > thresholds.max_clipping_ratio:
        error_code = "EXCESSIVE_CLIPPING"

    return AcousticQaResult(
        schema_version=1,
        passed=error_code is None,
        error_code=error_code,
        speech_ratio=round(speech_ratio, 6),
        silence_ratio=round(silence_ratio, 6),
        clipping_ratio=round(clipping_ratio, 8),
        peak_dbfs=round(peak_dbfs, 2),
        rms_dbfs=round(rms_dbfs, 2),
        analyzed_duration_seconds=round(analyzed_duration, 3),
        vad_mode=thresholds.vad_mode,
    )
