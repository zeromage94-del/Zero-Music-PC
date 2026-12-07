"""Auditoria detalhada e auto-reparo com 1 clique para biblioteca local do Zero Music PC."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Callable

import library_tools

AUDIO_EXTS = {'.flac', '.mp3', '.m4a', '.opus', '.ogg', '.wav', '.aac'}
PART_EXTS = {'.part', '.tmp', '.crdownload'}


@dataclass
class LibraryRepairReport:
    scanned_audio: int = 0
    zero_byte_files: list[Path] = field(default_factory=list)
    corrupt_files: list[Path] = field(default_factory=list)
    orphan_part_files: list[Path] = field(default_factory=list)
    missing_cover_files: list[Path] = field(default_factory=list)

    @property
    def broken_audio_files(self) -> list[Path]:
        return list(self.zero_byte_files) + list(self.corrupt_files)

    @property
    def total_issues(self) -> int:
        return len(self.zero_byte_files) + len(self.corrupt_files) + len(self.orphan_part_files)


def scan_library_for_repair(
    root: Path,
    audit_fn: Callable[[Path], tuple[str, str, str, str]],
) -> LibraryRepairReport:
    report = LibraryRepairReport()
    if not root.exists() or not root.is_dir():
        return report
    for p in root.rglob('*'):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext in PART_EXTS or p.name.lower().endswith('.flac.part'):
            report.orphan_part_files.append(p)
            continue
        if ext not in AUDIO_EXTS:
            continue
        report.scanned_audio += 1
        try:
            size = p.stat().st_size
        except OSError:
            report.corrupt_files.append(p)
            continue
        if size <= 0:
            report.zero_byte_files.append(p)
            continue
        prob = library_tools.file_problem(p)
        if prob:
            report.corrupt_files.append(p)
            continue
        try:
            _title, _codec, _qual, cover = audit_fn(p)
            if str(cover).strip().lower() in ('não', 'nao', 'no', 'false', ''):
                report.missing_cover_files.append(p)
        except Exception:
            report.corrupt_files.append(p)
    return report


def remove_orphan_parts(files: list[Path]) -> int:
    removed = 0
    for p in files:
        if (p.suffix.lower() in PART_EXTS or p.name.lower().endswith('.flac.part')) and p.is_file():
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def extract_retry_tracks(paths: list[Path]) -> list[dict[str, str]]:
    """Extrai artista e título a partir do nome do arquivo para rebaixar com 1 clique."""
    tracks: list[dict[str, str]] = []
    seen: set[str] = set()
    for p in paths:
        stem = re.sub(r'^\s*\d{1,3}\s*[-._)]\s*', '', p.stem).strip()
        if not stem:
            continue
        if ' - ' in stem:
            artist, title = stem.split(' - ', 1)
            artist, title = artist.strip(), title.strip()
        else:
            artist = p.parent.name.strip() if p.parent and p.parent.name else ''
            title = stem
        key = f'{artist.casefold()}|{title.casefold()}'
        if not title or key in seen:
            continue
        seen.add(key)
        tracks.append({'title': title, 'artist': artist, 'url': ''})
    return tracks
