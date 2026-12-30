import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes  # Adds backend/ to sys.path for the test runner.
from media_decoder import DecoderLimits, MediaDecodeError, inspect_audio_file


LIMITS = DecoderLimits(max_duration_seconds=300)
PROBE_DOCUMENT = {
    "format": {"format_name": "matroska,webm", "duration": "42.5"},
    "streams": [{
        "codec_type": "audio",
        "codec_name": "opus",
        "sample_rate": "48000",
        "channels": 1,
    }],
}


class MediaDecoderTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.media_path = Path(self.temp_dir.name) / "synthetic-audio.webm"
        self.media_path.write_bytes(b"synthetic fixture")

    def probe_result(self, document=None, returncode=0, stdout=None):
        if stdout is None:
            stdout = json.dumps(document if document is not None else PROBE_DOCUMENT).encode()
        return subprocess.CompletedProcess(["ffprobe"], returncode, stdout=stdout)

    def successful_runner(self):
        return mock.Mock(side_effect=[
            self.probe_result(),
            subprocess.CompletedProcess(["ffmpeg"], 0, stdout=b"", stderr=b""),
        ])

    def test_probes_and_fully_decodes_with_shell_free_bounded_commands(self):
        runner = self.successful_runner()
        result = inspect_audio_file(self.media_path, LIMITS, runner=runner)

        self.assertEqual(result.duration_seconds, 42.5)
        self.assertEqual(result.codec, "opus")
        self.assertEqual(result.sample_rate_hz, 48000)
        self.assertEqual(result.channels, 1)
        self.assertEqual(runner.call_count, 2)

        probe_command = runner.call_args_list[0].args[0]
        decode_command = runner.call_args_list[1].args[0]
        for command in (probe_command, decode_command):
            self.assertIsInstance(command, list)
            self.assertIn("-protocol_whitelist", command)
            self.assertIn("file", command)
            self.assertIn("-max_streams", command)
            self.assertNotIn("shell", runner.call_args.kwargs)
        self.assertEqual(runner.call_args_list[1].kwargs["stdout"], subprocess.DEVNULL)

    def test_rejects_oversized_file_before_running_decoder(self):
        runner = self.successful_runner()
        with self.assertRaisesRegex(MediaDecodeError, "size"):
            inspect_audio_file(
                self.media_path,
                DecoderLimits(max_duration_seconds=300, max_file_bytes=2),
                runner=runner,
            )
        runner.assert_not_called()

    def test_rejects_symlink_and_missing_file(self):
        missing = Path(self.temp_dir.name) / "missing.webm"
        with self.assertRaises(MediaDecodeError):
            inspect_audio_file(missing, LIMITS)

        link = Path(self.temp_dir.name) / "link.webm"
        link.symlink_to(self.media_path)
        with self.assertRaises(MediaDecodeError):
            inspect_audio_file(link, LIMITS)

    def test_rejects_invalid_probe_json_and_excessive_probe_output(self):
        runner = mock.Mock(return_value=self.probe_result(stdout=b"not-json"))
        with self.assertRaisesRegex(MediaDecodeError, "invalid metadata"):
            inspect_audio_file(self.media_path, LIMITS, runner=runner)

        runner = mock.Mock(return_value=self.probe_result(stdout=b"x" * 100))
        with self.assertRaises(MediaDecodeError) as raised:
            inspect_audio_file(
                self.media_path,
                DecoderLimits(max_duration_seconds=300, max_probe_output_bytes=32),
                runner=runner,
            )
        self.assertEqual(raised.exception.code, "PROBE_OUTPUT_LIMIT")

    def test_rejects_missing_or_multiple_audio_streams(self):
        for streams in ([], [PROBE_DOCUMENT["streams"][0], PROBE_DOCUMENT["streams"][0]]):
            document = {**PROBE_DOCUMENT, "streams": streams}
            runner = mock.Mock(return_value=self.probe_result(document))
            with self.subTest(stream_count=len(streams)):
                with self.assertRaises(MediaDecodeError):
                    inspect_audio_file(self.media_path, LIMITS, runner=runner)

    def test_rejects_duration_sample_rate_and_channel_limits(self):
        cases = [
            ({**PROBE_DOCUMENT, "format": {"format_name": "wav", "duration": "301"}}, "DURATION_LIMIT"),
            ({**PROBE_DOCUMENT, "streams": [{**PROBE_DOCUMENT["streams"][0], "sample_rate": "192000"}]}, "SAMPLE_RATE_LIMIT"),
            ({**PROBE_DOCUMENT, "streams": [{**PROBE_DOCUMENT["streams"][0], "channels": 8}]}, "CHANNEL_LIMIT"),
        ]
        for document, expected_code in cases:
            runner = mock.Mock(return_value=self.probe_result(document))
            with self.subTest(code=expected_code):
                with self.assertRaises(MediaDecodeError) as raised:
                    inspect_audio_file(self.media_path, LIMITS, runner=runner)
                self.assertEqual(raised.exception.code, expected_code)
                self.assertEqual(runner.call_count, 1)

    def test_probe_timeout_is_normalized(self):
        runner = mock.Mock(side_effect=subprocess.TimeoutExpired(["ffprobe"], 30))
        with self.assertRaises(MediaDecodeError) as raised:
            inspect_audio_file(self.media_path, LIMITS, runner=runner)
        self.assertEqual(raised.exception.code, "DECODER_TIMEOUT")

    def test_probe_failure_is_distinct_from_decode_failure(self):
        runner = mock.Mock(return_value=self.probe_result(returncode=1))
        with self.assertRaises(MediaDecodeError) as raised:
            inspect_audio_file(self.media_path, LIMITS, runner=runner)
        self.assertEqual(raised.exception.code, "PROBE_FAILED")

        runner = mock.Mock(side_effect=[
            self.probe_result(),
            subprocess.CompletedProcess(["ffmpeg"], 1, stdout=b"", stderr=b""),
        ])
        with self.assertRaises(MediaDecodeError) as raised:
            inspect_audio_file(self.media_path, LIMITS, runner=runner)
        self.assertEqual(raised.exception.code, "DECODE_FAILED")

    def test_decode_timeout_is_normalized(self):
        runner = mock.Mock(side_effect=[
            self.probe_result(),
            subprocess.TimeoutExpired(["ffmpeg"], 120),
        ])
        with self.assertRaises(MediaDecodeError) as raised:
            inspect_audio_file(self.media_path, LIMITS, runner=runner)
        self.assertEqual(raised.exception.code, "DECODER_TIMEOUT")

    def test_rejects_invalid_limits(self):
        with self.assertRaises(ValueError):
            inspect_audio_file(
                self.media_path,
                DecoderLimits(max_duration_seconds=0),
                runner=self.successful_runner(),
            )


if __name__ == "__main__":
    unittest.main()
