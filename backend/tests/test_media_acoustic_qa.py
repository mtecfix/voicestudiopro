import subprocess
import tempfile
import unittest
from array import array
from pathlib import Path
from unittest import mock

import fakes  # Adds backend/ to sys.path for the repository's unittest harness.
from media_acoustic_qa import AcousticQaError, AcousticQaThresholds, inspect_acoustic_quality
from media_decoder import DecoderLimits


LIMITS = DecoderLimits(max_duration_seconds=5, max_file_bytes=1024 * 1024, timeout_seconds=10)


class FakeVad:
    def __init__(self, mode, classify_nonzero=True):
        self.mode = mode
        self.classify_nonzero = classify_nonzero

    def is_speech(self, frame, sample_rate):
        if sample_rate != 16000 or len(frame) != 640:
            raise ValueError("unexpected VAD frame")
        return self.classify_nonzero and any(frame)


def pcm(samples):
    return array("h", samples).tobytes()


def completed(data, returncode=0):
    return subprocess.CompletedProcess(["ffmpeg"], returncode, stdout=data, stderr=b"")


class AcousticQualityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "synthetic.wav"
        self.path.write_bytes(b"synthetic fixture")

    def analyze(self, data, thresholds=AcousticQaThresholds(), vad_factory=FakeVad, runner=None, duration=1.0):
        if runner is None:
            runner = mock.Mock(return_value=completed(data))
        result = inspect_acoustic_quality(
            self.path, duration, LIMITS, thresholds=thresholds,
            runner=runner, vad_factory=vad_factory,
        )
        return result, runner

    def test_speech_like_pcm_passes_and_returns_compact_metrics(self):
        result, runner = self.analyze(pcm([3000] * (320 * 50)))
        self.assertTrue(result.passed)
        self.assertIsNone(result.error_code)
        self.assertEqual(result.speech_ratio, 1.0)
        self.assertEqual(result.silence_ratio, 0.0)
        self.assertEqual(result.clipping_ratio, 0.0)
        self.assertGreater(result.peak_dbfs, -30)
        self.assertEqual(result.analyzed_duration_seconds, 1.0)
        command = runner.call_args.args[0]
        self.assertIn("-protocol_whitelist", command)
        self.assertIn("file", command)
        self.assertIn("-threads", command)
        self.assertIn("1", command)
        self.assertIn("s16le", command)
        self.assertNotIn("shell", runner.call_args.kwargs)

    def test_silence_fails_with_no_speech(self):
        result, _ = self.analyze(
            pcm([0] * (320 * 50)),
            vad_factory=lambda mode: FakeVad(mode, False),
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.error_code, "NO_SPEECH")
        self.assertEqual(result.silence_ratio, 1.0)
        self.assertEqual(result.speech_ratio, 0.0)

    def test_excessive_silence_fails_even_when_minimum_speech_is_present(self):
        samples = [3000] * 320 + [0] * (320 * 49)
        result, _ = self.analyze(pcm(samples))
        self.assertFalse(result.passed)
        self.assertEqual(result.error_code, "EXCESSIVE_SILENCE")
        self.assertEqual(result.speech_ratio, 0.02)
        self.assertEqual(result.silence_ratio, 0.98)

    def test_clipping_fails(self):
        result, _ = self.analyze(pcm([32767] * (320 * 50)))
        self.assertFalse(result.passed)
        self.assertEqual(result.error_code, "EXCESSIVE_CLIPPING")
        self.assertEqual(result.clipping_ratio, 1.0)

    def test_rejects_audio_shorter_than_one_vad_frame(self):
        with self.assertRaises(AcousticQaError) as raised:
            self.analyze(b"\x00" * 100)
        self.assertEqual(raised.exception.code, "ACOUSTIC_AUDIO_TOO_SHORT")

    def test_rejects_pcm_output_over_duration_bound(self):
        data = pcm([100] * (320 * 30))
        runner = mock.Mock(return_value=completed(data))
        with self.assertRaises(AcousticQaError) as raised:
            self.analyze(data, runner=runner, duration=0.5)
        self.assertEqual(raised.exception.code, "ACOUSTIC_OUTPUT_LIMIT")

    def test_normalizes_ffmpeg_timeout_and_decode_failure(self):
        runner = mock.Mock(side_effect=subprocess.TimeoutExpired(["ffmpeg"], 10))
        with self.assertRaises(AcousticQaError) as raised:
            self.analyze(pcm([100] * 320), runner=runner)
        self.assertEqual(raised.exception.code, "ACOUSTIC_TIMEOUT")

        runner = mock.Mock(return_value=completed(b"", returncode=1))
        with self.assertRaises(AcousticQaError) as raised:
            self.analyze(pcm([100] * 320), runner=runner)
        self.assertEqual(raised.exception.code, "ACOUSTIC_DECODE_FAILED")

    def test_normalizes_vad_failure(self):
        class BrokenVad:
            def __init__(self, mode):
                pass
            def is_speech(self, frame, sample_rate):
                raise RuntimeError("private VAD diagnostic")

        with self.assertRaises(AcousticQaError) as raised:
            self.analyze(pcm([1000] * 320), vad_factory=BrokenVad)
        self.assertEqual(raised.exception.code, "VAD_ERROR")
        self.assertNotIn("private VAD diagnostic", str(raised.exception))

    def test_rejects_invalid_duration_and_thresholds(self):
        with self.assertRaises(AcousticQaError):
            self.analyze(pcm([1000] * 320), duration=10)
        with self.assertRaises(ValueError):
            self.analyze(
                pcm([1000] * 320),
                thresholds=AcousticQaThresholds(min_speech_ratio=1.5),
            )

    def test_rejects_missing_or_symlink_input(self):
        missing = Path(self.temp_dir.name) / "missing.wav"
        with self.assertRaises(AcousticQaError):
            inspect_acoustic_quality(missing, 1.0, LIMITS, vad_factory=FakeVad)
        link = Path(self.temp_dir.name) / "link.wav"
        link.symlink_to(self.path)
        with self.assertRaises(AcousticQaError):
            inspect_acoustic_quality(link, 1.0, LIMITS, vad_factory=FakeVad)


if __name__ == "__main__":
    unittest.main()
