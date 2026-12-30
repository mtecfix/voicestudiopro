import shutil
import tempfile
import unittest
import wave
from pathlib import Path

from fakes import ASSET  # Initializes the backend test import path.
from media_decoder import DecoderLimits, inspect_audio_file


@unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "FFmpeg tools are not installed")
class MediaDecoderIntegrationTests(unittest.TestCase):
    def test_synthetic_wav_is_probed_and_fully_decoded(self):
        with tempfile.TemporaryDirectory() as directory:
            media_path = Path(directory) / "synthetic.wav"
            with wave.open(str(media_path), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(16000)
                output.writeframes(b"\x00\x00" * 16000)

            result = inspect_audio_file(
                media_path,
                DecoderLimits(
                    max_duration_seconds=5,
                    max_file_bytes=1_000_000,
                    timeout_seconds=30,
                ),
            )

        self.assertEqual(result.channels, 1)
        self.assertEqual(result.sample_rate_hz, 16000)
        self.assertEqual(result.codec, "pcm_s16le")
        self.assertAlmostEqual(result.duration_seconds, 1.0, places=2)


if __name__ == "__main__":
    unittest.main()
