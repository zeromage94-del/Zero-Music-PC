"""Auditoria e leitura segura de metadados de arquivos de áudio (extraído de app.py)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Callable

AUDIO_DOWNLOAD_EXTS = {'.flac', '.mp3', '.m4a', '.ogg', '.opus', '.wav', '.aac', '.alac'}
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0


def ffprobe_audit(
    filepath: Path,
    executable_fn: Callable[[str], str | None],
) -> tuple[str, str, str, str] | None:
    ffp = executable_fn('ffprobe')
    try:
        if not ffp or not filepath.is_file() or filepath.stat().st_size <= 0:
            return None
    except OSError:
        return None
    try:
        res = subprocess.run(
            [ffp, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(filepath)],
            capture_output=True, text=True, timeout=8, errors='replace', creationflags=NO_WINDOW,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        info = json.loads(res.stdout)
    except Exception:
        return None
    streams = info.get('streams') or []
    fmt_info = info.get('format') or {}
    tags = {str(k).lower(): v for k, v in (fmt_info.get('tags') or {}).items()}
    audio_stream = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    if not audio_stream:
        return None
    has_pic = any(
        s.get('codec_type') == 'video' and ((s.get('disposition') or {}).get('attached_pic') == 1 or s.get('codec_name') in ('mjpeg', 'png'))
        for s in streams
    )
    codec = str(audio_stream.get('codec_name') or filepath.suffix.lstrip('.')).upper()
    title = str(tags.get('title') or filepath.stem)
    sr = int(audio_stream.get('sample_rate') or 0)
    bits = int(audio_stream.get('bits_per_raw_sample') or audio_stream.get('bits_per_sample') or 0)
    if bits <= 0:
        sfmt = str(audio_stream.get('sample_fmt') or '')
        if '32' in sfmt:
            bits = 24
        elif '16' in sfmt:
            bits = 16
    if codec == 'FLAC' and sr > 0:
        bits_label = f'{bits} bits' if bits > 0 else 'FLAC'
        return title, 'FLAC', f'{bits_label} / {sr / 1000:g} kHz', ('Sim' if has_pic else 'Não')
    br = int(audio_stream.get('bit_rate') or fmt_info.get('bit_rate') or 0)
    try:
        dur = float(audio_stream.get('duration') or fmt_info.get('duration') or 0)
    except (TypeError, ValueError):
        dur = 0.0
    if sr <= 0 and br <= 0 and dur <= 0:
        return None
    if br > 0:
        qual = f'~{round(br / 1000)} kbps' + (f' • {sr / 1000:g} kHz' if sr else '')
    elif sr > 0:
        qual = f'{sr / 1000:g} kHz'
    else:
        qual = 'Qualidade padrão'
    return title, codec, qual, ('Sim' if has_pic else 'Não')


def audit_audio_file(
    filepath: Path,
    executable_fn: Callable[[str], str | None],
    allowed_exts: set[str] | frozenset[str] = AUDIO_DOWNLOAD_EXTS,
) -> tuple[str, str, str, str]:
    """Return display title, format, actual signal parameters and cover flag (with ffprobe fallback)."""
    ext = filepath.suffix.lower()
    if ext not in allowed_exts:
        raise ValueError('Extensão não compatível')
    if not filepath.is_file() or filepath.stat().st_size <= 0:
        raise ValueError('Arquivo de áudio vazio (0 bytes)')
    if ext == '.flac':
        try:
            from mutagen.flac import FLAC
            data = FLAC(filepath)
            title = (data.get('title') or [filepath.stem])[0]
            return (
                str(title),
                'FLAC',
                f'{data.info.bits_per_sample} bits / {data.info.sample_rate / 1000:g} kHz',
                ('Sim' if data.pictures else 'Não'),
            )
        except Exception:
            probed = ffprobe_audit(filepath, executable_fn)
            if probed:
                return probed
            raise
    try:
        from mutagen import File
        data = File(filepath)
        easy = File(filepath, easy=True)
        codec = ext[1:].upper()
        rate = getattr(getattr(data, 'info', None), 'bitrate', 0)
        sr = getattr(getattr(data, 'info', None), 'sample_rate', 0)
        if rate:
            quality = f'~{round(rate / 1000)} kbps' + (f' • {sr / 1000:g} kHz' if sr else ' (lossy)')
        else:
            probed = ffprobe_audit(filepath, executable_fn)
            if probed:
                return probed
            if data is None:
                raise ValueError('Arquivo de áudio inválido ou corrompido')
            quality = 'Qualidade não verificada'
        cover = 'Não'
        title = filepath.stem
        if easy and easy.get('title'):
            title = str(easy['title'][0])
        elif data and data.tags and codec == 'M4A':
            raw_title = data.tags.get('©nam')
            if isinstance(raw_title, list) and raw_title:
                title = str(raw_title[0])
        if data and data.tags:
            cover = 'Sim' if ('covr' in data.tags or any(str(k).startswith(('APIC', 'metadata_block_picture')) for k in data.tags.keys())) else 'Não'
        return str(title), codec, quality, cover
    except Exception:
        probed = ffprobe_audit(filepath, executable_fn)
        if probed:
            return probed
        raise


def read_artist_album(filepath: Path) -> tuple[str, str]:
    """Read artist and album tags safely from any audio file."""
    try:
        from mutagen import File
        easy = File(filepath, easy=True)
        if easy:
            art = str((easy.get('artist') or easy.get('albumartist') or [''])[0]).strip()
            alb = str((easy.get('album') or [''])[0]).strip()
            if art or alb:
                return art, alb
    except Exception:
        pass
    return '', ''
