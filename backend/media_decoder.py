"""Bounded, shell-free FFmpeg/ffprobe inspection for untrusted audio files.

This module performs technical container/stream validation and a full decode
pass. It does not perform malware scanning, speech-presence analysis, acoustic
QA, or tenant/consent authorization; those belong to the isolated worker.
"""
import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class MediaDecodeError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DecoderLimits:
    max_duration_seconds: float
    max_file_bytes: int = 200 * 1024 * 1024
    timeout_seconds: int = 120
    max_probe_output_bytes: int = 64 * 1024
    max_streams: int = 4
    min_sample_rate_hz: int = 8000
    max_sample_rate_hz: int = 96000
    max_channels: int = 2


@dataclass(frozen=True)
class MediaInspection:
    file_size_bytes: int
    duration_seconds: float
    container: str
    codec: str
    sample_rate_hz: int
    channels: int


def _validate_limits(limits: DecoderLimits) -> None:
    if (
        not math.isfinite(limits.max_duration_seconds)
        or limits.max_duration_seconds <= 0
        or limits.max_file_bytes <= 0
        or limits.timeout_seconds <= 0
        or limits.max_probe_output_bytes <= 0
        or limits.max_streams <= 0
        or limits.min_sample_rate_hz <= 0
        or limits.max_sample_rate_hz < limits.min_sample_rate_hz
        or limits.max_channels <= 0
    ):
        raise ValueError("Decoder limits must be positive and internally consistent.")


def _run_probe(
    command: list[str],
    runner: Callable = subprocess.run,
    timeout_seconds: int = 30,
    max_output_bytes: int = 64 * 1024,
) -> bytes:
    try:
        result = runner(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaDecodeError("DECODER_TIMEOUT", "Media probing exceeded its time limit.") from exc
    except OSError as exc:
        raise MediaDecodeError("DECODER_UNAVAILABLE", "The media probe executable could not be started.") from exc

    if getattr(result, "returncode", 1) != 0:
        raise MediaDecodeError("PROBE_FAILED", "Media metadata could not be read.")
    output = result.stdout or b""
    if isinstance(output, str):
        output = output.encode("utf-8")
    if not isinstance(output, (bytes, bytearray)) or len(output) > max_output_bytes:
        raise MediaDecodeError("PROBE_OUTPUT_LIMIT", "Media metadata output exceeded its size limit.")
    return bytes(output)


def _parse_probe_output(output: bytes, file_size: int, limits: DecoderLimits) -> MediaInspection:
    try:
        document = json.loads(output.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise MediaDecodeError("PROBE_INVALID_JSON", "Media probe returned invalid metadata.") from exc

    if not isinstance(document, dict):
        raise MediaDecodeError("PROBE_INVALID_JSON", "Media probe metadata has an invalid shape.")
    streams = document.get("streams")
    format_info = document.get("format")
    if not isinstance(streams, list) or not isinstance(format_info, dict):
        raise MediaDecodeError("PROBE_INVALID_METADATA", "Media probe omitted required stream or container metadata.")
    if len(streams) > limits.max_streams:
        raise MediaDecodeError("STREAM_LIMIT", "Media contains too many streams.")
    if len(streams) != 1 or not isinstance(streams[0], dict) or streams[0].get("codec_type") != "audio":
        raise MediaDecodeError("UNSUPPORTED_STREAM_LAYOUT", "Media must contain exactly one audio stream.")

    try:
        duration = float(format_info["duration"])
        sample_rate = int(streams[0]["sample_rate"])
        channels = int(streams[0]["channels"])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise MediaDecodeError("PROBE_INVALID_METADATA", "Media duration or audio stream metadata is invalid.") from exc

    container = format_info.get("format_name")
    codec = streams[0].get("codec_name")
    if not isinstance(container, str) or not container or not isinstance(codec, str) or not codec:
        raise MediaDecodeError("PROBE_INVALID_METADATA", "Media container or codec is missing.")
    if not math.isfinite(duration) or duration <= 0 or duration > limits.max_duration_seconds:
        raise MediaDecodeError("DURATION_LIMIT", "Media duration is outside the allowed range.")
    if not limits.min_sample_rate_hz <= sample_rate <= limits.max_sample_rate_hz:
        raise MediaDecodeError("SAMPLE_RATE_LIMIT", "Media sample rate is outside the allowed range.")
    if not 1 <= channels <= limits.max_channels:
        raise MediaDecodeError("CHANNEL_LIMIT", "Media channel count is outside the allowed range.")

    return MediaInspection(
        file_size_bytes=file_size,
        duration_seconds=duration,
        container=container,
        codec=codec,
        sample_rate_hz=sample_rate,
        channels=channels,
    )


def inspect_audio_file(
    file_path: str | Path,
    limits: DecoderLimits,
    ffprobe_path: str = "ffprobe",
    ffmpeg_path: str = "ffmpeg",
    runner: Callable = subprocess.run,
) -> MediaInspection:
    """Probe then fully decode one local file using bounded, shell-free commands."""
    _validate_limits(limits)
    if not isinstance(ffprobe_path, str) or not ffprobe_path or not isinstance(ffmpeg_path, str) or not ffmpeg_path:
        raise ValueError("FFmpeg executable paths must be non-empty strings.")

    path = Path(file_path)
    if path.is_symlink() or not path.is_file():
        raise MediaDecodeError("MEDIA_FILE_UNAVAILABLE", "Media file is missing or is not a regular file.")
    try:
        file_size = path.stat().st_size
    except OSError as exc:
        raise MediaDecodeError("MEDIA_FILE_UNAVAILABLE", "Media file metadata could not be read.") from exc
    if file_size < 1 or file_size > limits.max_file_bytes:
        raise MediaDecodeError("FILE_SIZE_LIMIT", "Media file size is outside the allowed range.")

    input_limits = [
        "-max_alloc", "33554432",
        "-probesize", "5000000",
        "-analyzeduration", "5000000",
        "-max_probe_packets", "1000",
        "-max_streams", str(limits.max_streams),
        "-protocol_whitelist", "file",
    ]
    probe_command = [
        ffprobe_path, "-v", "error", *input_limits,
        "-show_entries", "format=format_name,duration:stream=codec_type,codec_name,sample_rate,channels",
        "-of", "json", str(path),
    ]
    output = _run_probe(
        probe_command,
        runner=runner,
        timeout_seconds=min(limits.timeout_seconds, 30),
        max_output_bytes=limits.max_probe_output_bytes,
    )
    inspection = _parse_probe_output(output, file_size, limits)

    decode_command = [
        ffmpeg_path, "-nostdin", "-v", "error", "-xerror", "-threads", "1", *input_limits,
        "-i", str(path),
        "-map", "0:a:0", "-vn", "-sn", "-dn",
        "-f", "null", "-",
    ]
    try:
        result = runner(
            decode_command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=limits.timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaDecodeError("DECODER_TIMEOUT", "Full media decoding exceeded its time limit.") from exc
    except OSError as exc:
        raise MediaDecodeError("DECODER_UNAVAILABLE", "The media decoder executable could not be started.") from exc
    if getattr(result, "returncode", 1) != 0:
        raise MediaDecodeError("DECODE_FAILED", "The complete audio stream could not be decoded.")

    return inspection
