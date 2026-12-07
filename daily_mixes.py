"""Daily Mixes baseados em histórico real, auditoria offline e inspeção técnica de áudio (Desktop)."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import time
from typing import Any, Optional

from qobuz_engine import (
    MIN_AUDIO_BYTES,
    MIN_FLAC_BYTES,
    normalize_track_key,
    parse_flac_streaminfo,
    sniff_audio_container,
    version_markers,
)

AUDIO_EXTS = frozenset({'.flac', '.mp3', '.m4a', '.opus', '.ogg', '.wav'})


@dataclass
class DailyMix:
    mix_id: str
    title: str
    subtitle: str
    personalized: bool
    tracks: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class AudioTechInfo:
    path: Path
    codec: str
    bit_depth: int = 0
    sample_rate_hz: int = 0
    bitrate_kbps: int = 0
    channels: int = 0
    duration_sec: float = 0.0
    size_bytes: int = 0
    healthy: bool = True
    problem: str = ''

    def short_badge(self) -> str:
        if self.codec == 'flac':
            parts = ['FLAC']
            if self.bit_depth:
                parts.append(f'{self.bit_depth}-bit')
            if self.sample_rate_hz:
                parts.append(f'{self.sample_rate_hz / 1000:g} kHz')
            return ' · '.join(parts)
        if self.codec == 'mp3':
            return f'MP3 · {self.bitrate_kbps} kbps' if self.bitrate_kbps else 'MP3'
        return f'{self.codec.upper()} · {self.bitrate_kbps} kbps' if self.bitrate_kbps else self.codec.upper()


@dataclass
class LibraryAuditReport:
    total_files: int
    healthy_files: int
    broken_files: list[tuple[Path, str]]
    duplicate_groups: list[list[Path]]
    stale_part_files: list[Path]


def inspect_audio_file(path: Path) -> AudioTechInfo:
    """Lê dados técnicos REAIS do arquivo (nunca inventa 24-bit, Hi-Res ou 320 kbps)."""
    if not path.is_file():
        return AudioTechInfo(path=path, codec='unknown', healthy=False, problem='Arquivo ausente')
    size = path.stat().st_size
    if size <= 0:
        return AudioTechInfo(path=path, codec='unknown', size_bytes=0, healthy=False, problem='Arquivo vazio')
    header = path.read_bytes()[:42]
    container = sniff_audio_container(header)

    if container == 'flac':
        info = parse_flac_streaminfo(header)
        if not info or size < MIN_FLAC_BYTES:
            return AudioTechInfo(
                path=path, codec='flac', size_bytes=size, healthy=False,
                problem='Cabeçalho FLAC inválido ou arquivo truncado',
            )
        dur = info['duration_sec']
        br = int((size * 8) / (dur * 1000)) if dur > 0 else 0
        return AudioTechInfo(
            path=path,
            codec='flac',
            bit_depth=info['bit_depth'],
            sample_rate_hz=info['sample_rate_hz'],
            bitrate_kbps=br,
            channels=info['channels'],
            duration_sec=dur,
            size_bytes=size,
            healthy=True,
        )

    # Demais formatos via mutagen (real, nunca presumido)
    try:
        from mutagen import File as MutagenFile
        mf = MutagenFile(str(path))
        if mf is not None and mf.info is not None:
            dur = float(getattr(mf.info, 'length', 0.0) or 0.0)
            sr = int(getattr(mf.info, 'sample_rate', 0) or 0)
            ch = int(getattr(mf.info, 'channels', 0) or 0)
            br_raw = int(getattr(mf.info, 'bitrate', 0) or 0)
            br_kbps = br_raw // 1000 if br_raw > 2000 else br_raw
            bits = int(getattr(mf.info, 'bits_per_sample', 0) or 0)
            codec = container if container != 'unknown' else path.suffix.lstrip('.').lower()
            healthy = size >= MIN_AUDIO_BYTES if codec == 'mp3' else size >= 16_384
            return AudioTechInfo(
                path=path,
                codec=codec,
                bit_depth=bits,
                sample_rate_hz=sr,
                bitrate_kbps=br_kbps,
                channels=ch,
                duration_sec=round(dur, 2),
                size_bytes=size,
                healthy=healthy,
                problem='' if healthy else 'Arquivo muito pequeno (possível prévia/truncado)',
            )
    except Exception:
        pass

    codec = container if container != 'unknown' else path.suffix.lstrip('.').lower()
    healthy = container != 'unknown' and size >= MIN_AUDIO_BYTES
    return AudioTechInfo(
        path=path,
        codec=codec,
        size_bytes=size,
        healthy=healthy,
        problem='' if healthy else 'Contêiner não reconhecido ou truncado',
    )


def audit_local_library(root_dir: Path, stale_part_age_sec: float = 3600.0) -> LibraryAuditReport:
    """Varredura segura da biblioteca local: detecta corrompidos, duplicatas e .part antigos."""
    if not root_dir.is_dir():
        return LibraryAuditReport(0, 0, [], [], [])

    now = time.time()
    total = 0
    healthy = 0
    broken: list[tuple[Path, str]] = []
    stale_parts: list[Path] = []
    groups: dict[str, list[Path]] = defaultdict(list)

    for p in root_dir.rglob('*'):
        if not p.is_file():
            continue
        if p.name.endswith('.part'):
            if (now - p.stat().st_mtime) >= stale_part_age_sec:
                stale_parts.append(p)
            continue
        if p.suffix.lower() not in AUDIO_EXTS:
            continue
        total += 1
        info = inspect_audio_file(p)
        if info.healthy:
            healthy += 1
        else:
            broken.append((p, info.problem or 'Inválido'))
        stem = p.stem
        v = ','.join(sorted(version_markers(stem)))
        gkey = f'{p.parent.name.casefold()}|{normalize_track_key(stem)}|{v}'
        groups[gkey].append(p)

    duplicates = [paths for paths in groups.values() if len(paths) > 1]
    return LibraryAuditReport(
        total_files=total,
        healthy_files=healthy,
        broken_files=broken,
        duplicate_groups=duplicates,
        stale_part_files=stale_parts,
    )


def clean_stale_part_files(root_dir: Path, stale_part_age_sec: float = 3600.0) -> int:
    report = audit_local_library(root_dir, stale_part_age_sec=stale_part_age_sec)
    removed = 0
    for p in report.stale_part_files:
        try:
            p.unlink(missing_ok=True)
            removed += 1
        except OSError:
            pass
    return removed


def build_daily_mixes(
    library_tracks: list[dict[str, Any]],
    play_history: Optional[list[dict[str, Any]]] = None,
    favorites: Optional[set[str]] = None,
    max_mixes: int = 4,
    tracks_per_mix: int = 25,
) -> list[DailyMix]:
    """Gera Daily Mixes reais a partir do histórico de reprodução, favoritos e biblioteca local.

    Quando não há histórico suficiente, rotula claramente como 'Sugestões Iniciais da Biblioteca'
    (nunca apresenta recomendações aleatórias como se fossem personalizadas).
    """
    if not library_tracks:
        return []

    history = play_history or []
    favs = favorites or set()
    has_history = len(history) >= 3 or len(favs) >= 2

    by_artist: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in library_tracks:
        artist = str(t.get('artist') or 'Desconhecido').split(',')[0].strip() or 'Desconhecido'
        by_artist[artist].append(t)

    if not has_history:
        # Sem histórico suficiente: sugestões iniciais claramente identificadas
        top_artists = sorted(by_artist.keys(), key=lambda a: len(by_artist[a]), reverse=True)
        mixes: list[DailyMix] = []
        for idx in range(min(max_mixes, max(1, len(top_artists)))):
            seed_artists = top_artists[idx::max_mixes]
            picked: list[dict[str, Any]] = []
            for a in seed_artists:
                picked.extend(by_artist[a])
                if len(picked) >= tracks_per_mix:
                    break
            if not picked:
                continue
            names = ', '.join(seed_artists[:3])
            mixes.append(DailyMix(
                mix_id=f'starter_mix_{idx + 1}',
                title=f'Sugestão Inicial {idx + 1}',
                subtitle=f'Baseado na biblioteca local · {names}',
                personalized=False,
                tracks=picked[:tracks_per_mix],
            ))
        return mixes

    # Pontua artistas pelo histórico real + favoritos
    artist_score: Counter[str] = Counter()
    for h in history:
        a = str(h.get('artist') or '').split(',')[0].strip()
        if a:
            artist_score[a] += 2
    for t in library_tracks:
        tid = str(t.get('path') or t.get('id') or '')
        if tid in favs:
            a = str(t.get('artist') or '').split(',')[0].strip()
            if a:
                artist_score[a] += 3

    ranked_artists = [a for a, _ in artist_score.most_common() if a in by_artist]
    # Completa com outros artistas da biblioteca caso poucos tenham histórico
    for a in sorted(by_artist.keys(), key=lambda k: len(by_artist[k]), reverse=True):
        if a not in ranked_artists:
            ranked_artists.append(a)

    mixes = []
    for idx in range(min(max_mixes, len(ranked_artists))):
        primary = ranked_artists[idx]
        related = [a for i, a in enumerate(ranked_artists) if i != idx and i % max_mixes == idx]
        bucket_artists = [primary] + related[:3]
        picked = []
        for a in bucket_artists:
            tracks_a = sorted(
                by_artist[a],
                key=lambda x: (str(x.get('path') or x.get('id') or '') in favs),
                reverse=True,
            )
            picked.extend(tracks_a)
            if len(picked) >= tracks_per_mix:
                break
        if not picked:
            continue
        names = ', '.join(bucket_artists[:3])
        mixes.append(DailyMix(
            mix_id=f'daily_mix_{idx + 1}',
            title=f'Daily Mix {idx + 1}',
            subtitle=f'Personalizado pelo seu histórico · {names}',
            personalized=True,
            tracks=picked[:tracks_per_mix],
        ))
    return mixes
