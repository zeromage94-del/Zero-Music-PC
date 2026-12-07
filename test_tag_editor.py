"""Testes do editor rápido de tags e capa embutida (FLAC e MP3)."""
from __future__ import annotations

import math
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import wave

import app as mlm
import tag_editor

# PNG 1x1 válido mínimo
TINY_PNG = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0'
    b'\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82'
)


def _make_wav(path: Path) -> None:
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        frames = bytearray()
        for i in range(4410):
            v = int(8000 * math.sin(2 * math.pi * 440.0 * i / 44100))
            frames.extend(struct.pack('<hh', v, v))
        wf.writeframes(bytes(frames))


class TagEditorTests(unittest.TestCase):
    def test_write_and_read_flac_tags_and_cover(self):
        ff = mlm.executable('ffmpeg')
        if not ff:
            self.skipTest('ffmpeg indisponível')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            wav = root / 't.wav'
            _make_wav(wav)
            flac = root / 'song.flac'
            subprocess.run([ff, '-y', '-i', str(wav), '-c:a', 'flac', str(flac)], capture_output=True, check=True)

            updated = tag_editor.write_track_tags(
                flac,
                title='Digital Love',
                artist='Daft Punk',
                album='Discovery',
                cover_bytes=TINY_PNG,
            )
            self.assertEqual(updated.title, 'Digital Love')
            self.assertEqual(updated.artist, 'Daft Punk')
            self.assertEqual(updated.album, 'Discovery')
            self.assertTrue(updated.has_cover)

            title, codec, _qual, cov = mlm.flac_audit(flac)
            self.assertEqual(title, 'Digital Love')
            self.assertEqual(codec, 'FLAC')
            self.assertEqual(cov, 'Sim')

    def test_rejects_invalid_cover_image(self):
        ff = mlm.executable('ffmpeg')
        if not ff:
            self.skipTest('ffmpeg indisponível')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            wav = root / 't.wav'
            _make_wav(wav)
            flac = root / 'song.flac'
            subprocess.run([ff, '-y', '-i', str(wav), '-c:a', 'flac', str(flac)], capture_output=True, check=True)
            with self.assertRaises(ValueError):
                tag_editor.write_track_tags(flac, cover_bytes=b'not-an-image')


if __name__ == '__main__':
    unittest.main()
