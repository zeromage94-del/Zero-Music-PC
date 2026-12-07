"""Testes de Daily Mixes, Auditoria Offline e Integridade Real de Áudio via FFmpeg (FLAC 16/24-bit 44.1-192kHz, MP3 320, AAC)."""
from __future__ import annotations

import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
import wave

from daily_mixes import (
    audit_local_library,
    build_daily_mixes,
    clean_stale_part_files,
    inspect_audio_file,
)


def _write_sine_wav(path: Path, sample_rate: int = 44100, duration_sec: float = 4.0) -> None:
    n_frames = int(sample_rate * duration_sec)
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            val = int(16000 * math.sin(2 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack('<hh', val, val))
        wf.writeframes(bytes(frames))


def _find_ffmpeg() -> str | None:
    ff = shutil.which('ffmpeg')
    if ff:
        return ff
    for c in (
        Path(__file__).parent / 'ffmpeg.exe',
        Path(__file__).parent / 'bin' / 'ffmpeg.exe',
        Path(__file__).parent / '.venv' / 'Scripts' / 'ffmpeg.exe',
    ):
        if c.is_file():
            return str(c)
    return None


class DailyMixesAndAudioIntegrityTests(unittest.TestCase):
    def test_daily_mixes_empty_history_labels_initial_suggestions(self):
        lib = [
            {'title': f'Song {i}', 'artist': f'Artist {i % 3}', 'album': 'Album A', 'path': f'/m/{i}.flac'}
            for i in range(1, 16)
        ]
        mixes = build_daily_mixes(lib, play_history=[], max_mixes=4)
        self.assertGreaterEqual(len(mixes), 1)
        self.assertTrue(all(not m.personalized for m in mixes))
        self.assertTrue(all('Sugest' in m.title or 'Sugest' in m.subtitle for m in mixes))

    def test_daily_mixes_personalized_from_real_play_history(self):
        lib = [
            {'title': 'Track A1', 'artist': 'Daft Punk', 'album': 'Discovery', 'path': '/m/a1.flac'},
            {'title': 'Track A2', 'artist': 'Daft Punk', 'album': 'RAM', 'path': '/m/a2.flac'},
            {'title': 'Track B1', 'artist': 'Pink Floyd', 'album': 'DSOTM', 'path': '/m/b1.flac'},
            {'title': 'Track C1', 'artist': 'Other Artist', 'album': 'Other', 'path': '/m/c1.flac'},
        ]
        history = [
            {'title': 'Track A1', 'artist': 'Daft Punk', 'played_at': time.time() - 60},
            {'title': 'Track A2', 'artist': 'Daft Punk', 'played_at': time.time() - 30},
            {'title': 'Track A1', 'artist': 'Daft Punk', 'played_at': time.time() - 10},
        ]
        mixes = build_daily_mixes(lib, play_history=history, max_mixes=3)
        self.assertGreaterEqual(len(mixes), 1)
        self.assertTrue(mixes[0].personalized)
        self.assertTrue('Daft Punk' in mixes[0].subtitle or any(t['artist'] == 'Daft Punk' for t in mixes[0].tracks))

    def test_audit_local_library_detects_corrupt_duplicates_and_cleans_stale_parts(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty = tmp_path / 'Artist - Empty.flac'
            empty.write_bytes(b'')

            stale_part = tmp_path / '.Artist - Interrupted.flac.part'
            stale_part.write_bytes(b'partial')
            old_ts = time.time() - 7200
            os.utime(stale_part, (old_ts, old_ts))

            fresh_part = tmp_path / '.Artist - Active.flac.part'
            fresh_part.write_bytes(b'active')

            report = audit_local_library(tmp_path)
            self.assertEqual(len(report.broken_files), 1)
            self.assertEqual(report.broken_files[0][0], empty)
            self.assertIn(stale_part, report.stale_part_files)
            self.assertNotIn(fresh_part, report.stale_part_files)

            removed = clean_stale_part_files(tmp_path)
            self.assertEqual(removed, 1)
            self.assertFalse(stale_part.exists())
            self.assertTrue(fresh_part.exists())

    def test_real_ffmpeg_audio_matrix_flac_hires_mp3_320_aac_and_corrupt(self):
        ffmpeg = _find_ffmpeg()
        if not ffmpeg:
            self.skipTest('ffmpeg não disponível no PATH')

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wav_p = tmp_path / 'source.wav'
            _write_sine_wav(wav_p, sample_rate=44100, duration_sec=6.0)

            # 1) FLAC 16-bit / 44.1 kHz, 24-bit / 48 kHz, 24-bit / 96 kHz, 24-bit / 192 kHz
            for bits, sr, sfmt in [
                (16, 44100, 's16'),
                (24, 48000, 's32'),
                (24, 96000, 's32'),
                (24, 192000, 's32'),
            ]:
                out_f = tmp_path / f'test_{bits}b_{sr}.flac'
                r = subprocess.run(
                    [ffmpeg, '-y', '-i', str(wav_p), '-ar', str(sr), '-sample_fmt', sfmt, '-c:a', 'flac', str(out_f)],
                    capture_output=True,
                )
                self.assertEqual(r.returncode, 0, f'FFmpeg falhou em {bits}-bit/{sr}Hz')
                info = inspect_audio_file(out_f)
                self.assertTrue(info.healthy, f'FLAC {bits}b/{sr} deveria ser saudável: {info.problem}')
                self.assertEqual(info.codec, 'flac')
                self.assertEqual(info.bit_depth, bits)
                self.assertEqual(info.sample_rate_hz, sr)
                self.assertEqual(info.channels, 2)

            # 2) MP3 320 kbps
            mp3_p = tmp_path / 'out_320.mp3'
            r_mp3 = subprocess.run(
                [ffmpeg, '-y', '-i', str(wav_p), '-c:a', 'libmp3lame', '-b:a', '320k', str(mp3_p)],
                capture_output=True,
            )
            self.assertEqual(r_mp3.returncode, 0)
            mp3_info = inspect_audio_file(mp3_p)
            self.assertEqual(mp3_info.codec, 'mp3')
            self.assertGreaterEqual(mp3_info.bitrate_kbps, 300)

            # 3) AAC (.m4a)
            aac_p = tmp_path / 'out.m4a'
            r_aac = subprocess.run(
                [ffmpeg, '-y', '-i', str(wav_p), '-c:a', 'aac', '-b:a', '256k', str(aac_p)],
                capture_output=True,
            )
            self.assertEqual(r_aac.returncode, 0)
            aac_info = inspect_audio_file(aac_p)
            self.assertEqual(aac_info.codec, 'm4a')

            # 4) FLAC corrompido / truncado
            corrupt_p = tmp_path / 'corrupt.flac'
            corrupt_p.write_bytes(b'fLaC' + b'\xFF' * 200)
            corrupt_info = inspect_audio_file(corrupt_p)
            self.assertFalse(corrupt_info.healthy)


if __name__ == '__main__':
    unittest.main()
