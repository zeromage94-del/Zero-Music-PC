"""Testes de Daily Mixes, Auditoria Offline e Integridade Real de Conversão FFmpeg (FLAC/MP3)."""
from __future__ import annotations

import math
from pathlib import Path
import shutil
import struct
import subprocess
import time
import wave

import pytest

from daily_mixes import (
    audit_local_library,
    build_daily_mixes,
    clean_stale_part_files,
    inspect_audio_file,
)


def _write_sine_wav(path: Path, sample_rate: int = 44100, duration_sec: float = 3.0) -> None:
    """Gera um WAV estéreo 16-bit PCM real (onda senoidal 440 Hz)."""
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


def test_daily_mixes_empty_history_labels_initial_suggestions():
    lib = [
        {'title': f'Song {i}', 'artist': f'Artist {i % 3}', 'album': 'Album A', 'path': f'/m/{i}.flac'}
        for i in range(1, 16)
    ]
    mixes = build_daily_mixes(lib, play_history=[], max_mixes=4)
    assert len(mixes) >= 1
    assert all(not m.personalized for m in mixes)
    assert all('Sugest' in m.title or 'Sugest' in m.subtitle for m in mixes)


def test_daily_mixes_personalized_from_real_play_history():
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
    assert len(mixes) >= 1
    assert mixes[0].personalized is True
    assert 'Daft Punk' in mixes[0].subtitle or any(t['artist'] == 'Daft Punk' for t in mixes[0].tracks)


def test_audit_local_library_detects_corrupt_duplicates_and_cleans_stale_parts(tmp_path: Path):
    # Arquivo vazio (corrompido)
    empty = tmp_path / 'Artist - Empty.flac'
    empty.write_bytes(b'')

    # Arquivo .part antigo (> 1h)
    stale_part = tmp_path / '.Artist - Interrupted.flac.part'
    stale_part.write_bytes(b'partial')
    old_ts = time.time() - 7200
    import os
    os.utime(stale_part, (old_ts, old_ts))

    # Arquivo .part recente (< 1h) — NÃO deve ser removido
    fresh_part = tmp_path / '.Artist - Active.flac.part'
    fresh_part.write_bytes(b'active')

    report = audit_local_library(tmp_path)
    assert len(report.broken_files) == 1
    assert report.broken_files[0][0] == empty
    assert stale_part in report.stale_part_files
    assert fresh_part not in report.stale_part_files

    removed = clean_stale_part_files(tmp_path)
    assert removed == 1
    assert not stale_part.exists()
    assert fresh_part.exists()


def test_real_ffmpeg_flac_and_mp3_320_integrity(tmp_path: Path):
    """Teste REAL de ponta a ponta com FFmpeg: WAV -> FLAC (lossless) e FLAC -> MP3 320 kbps."""
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        # Tenta localizar o ffmpeg embutido no projeto ou venv
        candidates = [
            Path(__file__).parent / 'ffmpeg.exe',
            Path(__file__).parent / 'bin' / 'ffmpeg.exe',
            Path(__file__).parent / '.venv' / 'Scripts' / 'ffmpeg.exe',
        ]
        ffmpeg = next((str(c) for c in candidates if c.is_file()), None)
    if not ffmpeg:
        pytest.skip('ffmpeg não disponível no PATH para teste real de conversão')

    wav_p = tmp_path / 'source.wav'
    flac_p = tmp_path / 'out.flac'
    mp3_p = tmp_path / 'out_320.mp3'
    _write_sine_wav(wav_p, sample_rate=44100, duration_sec=6.0)

    # 1) WAV -> FLAC real
    r1 = subprocess.run([ffmpeg, '-y', '-i', str(wav_p), '-c:a', 'flac', str(flac_p)], capture_output=True)
    assert r1.returncode == 0
    assert flac_p.is_file()

    flac_info = inspect_audio_file(flac_p)
    assert flac_info.codec == 'flac'
    assert flac_info.sample_rate_hz == 44100
    assert flac_info.bit_depth == 16
    assert flac_info.channels == 2
    assert 5.5 <= flac_info.duration_sec <= 6.5
    assert 'FLAC' in flac_info.short_badge()
    assert '16-bit' in flac_info.short_badge()

    # 2) FLAC -> MP3 320 kbps real
    r2 = subprocess.run(
        [ffmpeg, '-y', '-i', str(flac_p), '-c:a', 'libmp3lame', '-b:a', '320k', str(mp3_p)],
        capture_output=True,
    )
    assert r2.returncode == 0
    assert mp3_p.is_file()

    mp3_info = inspect_audio_file(mp3_p)
    assert mp3_info.codec == 'mp3'
    assert mp3_info.bitrate_kbps >= 300
    assert 'MP3' in mp3_info.short_badge()
