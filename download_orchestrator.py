"""Orquestrador unificado de downloads para o Zero Music Desktop.

Coordena os motores de download sem misturar responsabilidades:
- Motor principal: Qobuz (FLAC Hi-Res/CD ou MP3 320 kbps nativo via conta do usuário).
- Motor de reserva (preservado integralmente): TIDAL (fallback controlado quando Qobuz não está
  configurado ou não possui a faixa, respeitando correspondência estrita de versão/duração).
- Deduplicação antes do download: nunca baixa novamente faixas íntegras nem sobrescreve FLAC por MP3.
- Controle de fila em lote com concorrência configurável, pausa, retomada, cancelamento e telemetria real.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
import threading
import time
from typing import Callable, Optional

from qobuz_engine import (
    FORMAT_FLAC_HIRES_192,
    FORMAT_MP3_320,
    QobuzDownloadResult,
    QobuzEngine,
    TrackQuery,
    normalize_track_key,
    version_markers,
)


@dataclass
class TrackJobResult:
    title: str
    artist: str
    album: str = ''
    engine_used: str = ''          # 'Qobuz', 'TIDAL', 'Local', ''
    format_label: str = ''         # 'FLAC 24-bit/96kHz', 'MP3 320 kbps', etc.
    status: str = 'Pendente'       # 'Concluído', 'Já baixado', 'Falhou', 'Cancelado'
    path: Optional[Path] = None
    size_bytes: int = 0
    elapsed_ms: int = 0
    error: str = ''
    attempts: list[str] = field(default_factory=list)


@dataclass
class PlaylistBatchSnapshot:
    playlist_name: str
    format_requested: str
    total: int
    completed: int = 0
    skipped_existing: int = 0
    downloading: int = 0
    queued: int = 0
    failed: int = 0
    bytes_transferred: int = 0
    speed_bytes_per_sec: float = 0.0
    avg_speed_bytes_per_sec: float = 0.0
    eta_sec: Optional[float] = None
    status: str = 'Em processamento'
    results: list[TrackJobResult] = field(default_factory=list)

    @property
    def progress_pct(self) -> float:
        if self.total <= 0:
            return 0.0
        return min(100.0, ((self.completed + self.skipped_existing) / self.total) * 100.0)


# Callback de reserva do motor TIDAL: (TrackQuery, dest_root, cancel_event) -> QobuzDownloadResult
TidalFallbackFn = Callable[[TrackQuery, Path, Optional[threading.Event]], QobuzDownloadResult]


class DownloadOrchestrator:
    """Coordena Qobuz (principal) + TIDAL (reserva) com deduplicação, pausa, retomada e cancelamento."""

    def __init__(
        self,
        qobuz: Optional[QobuzEngine] = None,
        tidal_fallback: Optional[TidalFallbackFn] = None,
        max_workers: int = 4,
    ):
        self.qobuz = qobuz
        self.tidal_fallback = tidal_fallback
        self.max_workers = max(1, min(8, int(max_workers)))
        self._cancel = threading.Event()
        self._pause = threading.Event()
        self._lock = threading.Lock()

    def pause(self) -> None:
        self._pause.set()

    def resume(self) -> None:
        self._pause.clear()

    def cancel(self) -> None:
        self._cancel.set()
        self._pause.clear()

    def reset_controls(self) -> None:
        self._cancel.clear()
        self._pause.clear()

    @staticmethod
    def deduplicate_queries(queries: list[TrackQuery]) -> tuple[list[TrackQuery], int]:
        """Remove duplicatas da playlist preservando ordem (por ISRC e artista+título+versão)."""
        seen: set[str] = set()
        unique: list[TrackQuery] = []
        dups = 0
        for q in queries:
            isrc = (q.isrc or '').strip().upper()
            v = ','.join(sorted(version_markers(q.title)))
            txt_key = f'txt:{normalize_track_key(q.artist)}|{normalize_track_key(q.title)}|{v}'
            isrc_key = f'isrc:{isrc}' if isrc else ''
            if (isrc_key and isrc_key in seen) or (txt_key in seen):
                dups += 1
                continue
            if isrc_key:
                seen.add(isrc_key)
            seen.add(txt_key)
            unique.append(q)
        return unique, dups

    def download_single(
        self,
        query: TrackQuery,
        dest_root: Path,
        format_id: int = FORMAT_FLAC_HIRES_192,
        prefer_engine: str = 'qobuz',
        allow_tidal_fallback: bool = True,
    ) -> TrackJobResult:
        while self._pause.is_set() and not self._cancel.is_set():
            time.sleep(0.15)
        if self._cancel.is_set():
            return TrackJobResult(title=query.title, artist=query.artist, album=query.album, status='Cancelado')

        attempts: list[str] = []

        # 1) Motor Qobuz (principal quando configurado e selecionado)
        if prefer_engine != 'tidal' and self.qobuz and self.qobuz.is_configured():
            attempts.append('Qobuz')
            res = self.qobuz.download_track(query, dest_root, format_id=format_id, cancel_event=self._cancel)
            if res.ok:
                return TrackJobResult(
                    title=query.title,
                    artist=query.artist,
                    album=query.album,
                    engine_used='Local' if res.skipped_existing else 'Qobuz',
                    format_label=self._format_label(res),
                    status='Já baixado' if res.skipped_existing else 'Concluído',
                    path=res.path,
                    size_bytes=res.size_bytes,
                    elapsed_ms=res.elapsed_ms,
                    attempts=attempts,
                )
            qobuz_err = res.error
        else:
            qobuz_err = 'Qobuz não configurado'

        if self._cancel.is_set():
            return TrackJobResult(
                title=query.title, artist=query.artist, album=query.album,
                status='Cancelado', attempts=attempts,
            )

        # 2) Motor TIDAL (alternativa/reserva preservada — nunca removida)
        if (prefer_engine == 'tidal' or allow_tidal_fallback) and self.tidal_fallback is not None:
            attempts.append('TIDAL')
            res_t = self.tidal_fallback(query, dest_root, self._cancel)
            if res_t.ok:
                return TrackJobResult(
                    title=query.title,
                    artist=query.artist,
                    album=query.album,
                    engine_used='Local' if res_t.skipped_existing else 'TIDAL',
                    format_label=self._format_label(res_t),
                    status='Já baixado' if res_t.skipped_existing else 'Concluído',
                    path=res_t.path,
                    size_bytes=res_t.size_bytes,
                    elapsed_ms=res_t.elapsed_ms,
                    attempts=attempts,
                )
            err_msg = f'Qobuz: {qobuz_err} | TIDAL: {res_t.error}' if 'Qobuz' in attempts else res_t.error
        else:
            err_msg = qobuz_err

        return TrackJobResult(
            title=query.title,
            artist=query.artist,
            album=query.album,
            engine_used='',
            status='Falhou',
            error=err_msg,
            attempts=attempts,
        )

    def download_playlist(
        self,
        playlist_name: str,
        queries: list[TrackQuery],
        dest_root: Path,
        format_id: int = FORMAT_FLAC_HIRES_192,
        prefer_engine: str = 'qobuz',
        allow_tidal_fallback: bool = True,
        on_snapshot: Optional[Callable[[PlaylistBatchSnapshot], None]] = None,
    ) -> PlaylistBatchSnapshot:
        self.reset_controls()
        unique, _dups = self.deduplicate_queries(queries)
        total = len(unique)
        fmt_name = 'MP3 320 kbps' if format_id == FORMAT_MP3_320 else 'FLAC'
        t0 = time.perf_counter()

        snap = PlaylistBatchSnapshot(
            playlist_name=playlist_name,
            format_requested=fmt_name,
            total=total,
            queued=total,
            status='Baixando' if total else 'Completa',
        )
        if on_snapshot:
            on_snapshot(snap)
        if total == 0:
            return snap

        in_flight = 0
        results: list[TrackJobResult] = []

        def run_one(q: TrackQuery) -> TrackJobResult:
            nonlocal in_flight
            with self._lock:
                in_flight += 1
                snap.downloading = in_flight
                snap.queued = max(0, total - len(results) - in_flight)
            try:
                return self.download_single(
                    q,
                    dest_root,
                    format_id=format_id,
                    prefer_engine=prefer_engine,
                    allow_tidal_fallback=allow_tidal_fallback,
                )
            finally:
                with self._lock:
                    in_flight = max(0, in_flight - 1)

        with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix='zero-dl') as pool:
            futures = [pool.submit(run_one, q) for q in unique]
            for fut in as_completed(futures):
                r = fut.result()
                with self._lock:
                    results.append(r)
                    if r.status == 'Concluído':
                        snap.completed += 1
                        snap.bytes_transferred += r.size_bytes
                    elif r.status == 'Já baixado':
                        snap.skipped_existing += 1
                    elif r.status == 'Falhou':
                        snap.failed += 1
                    snap.downloading = in_flight
                    snap.queued = max(0, total - len(results) - in_flight)
                    elapsed = max(0.1, time.perf_counter() - t0)
                    snap.avg_speed_bytes_per_sec = snap.bytes_transferred / elapsed
                    snap.speed_bytes_per_sec = (
                        r.size_bytes / max(0.05, r.elapsed_ms / 1000.0)
                        if (r.status == 'Concluído' and r.elapsed_ms > 0)
                        else snap.avg_speed_bytes_per_sec
                    )
                    rem_tracks = snap.queued + snap.downloading
                    if snap.avg_speed_bytes_per_sec > 0 and rem_tracks > 0:
                        avg_bytes = (
                            snap.bytes_transferred / max(1, snap.completed)
                            if snap.completed > 0
                            else (9_000_000 if format_id == FORMAT_MP3_320 else 32_000_000)
                        )
                        snap.eta_sec = (rem_tracks * avg_bytes) / snap.avg_speed_bytes_per_sec
                    else:
                        snap.eta_sec = None
                    snap.results = list(results)
                    if on_snapshot:
                        on_snapshot(snap)

        snap.downloading = 0
        snap.queued = 0
        snap.eta_sec = None
        if self._cancel.is_set():
            snap.status = 'Cancelada'
        elif snap.failed == 0 and (snap.completed + snap.skipped_existing) >= total:
            snap.status = 'Completa'
        elif (snap.completed + snap.skipped_existing) > 0:
            snap.status = 'Parcialmente baixada'
        else:
            snap.status = 'Falhou'
        if on_snapshot:
            on_snapshot(snap)
        return snap

    @staticmethod
    def _format_label(res: QobuzDownloadResult) -> str:
        if res.codec == 'flac':
            khz = f'{res.sample_rate_hz / 1000:g} kHz' if res.sample_rate_hz else ''
            bits = f'{res.bit_depth}-bit' if res.bit_depth else ''
            detail = ' / '.join(x for x in (bits, khz) if x)
            return f'FLAC {detail}'.strip()
        if res.codec == 'mp3':
            return f'MP3 {res.bitrate_kbps or 320} kbps'
        return res.codec.upper() if res.codec else 'Áudio'
