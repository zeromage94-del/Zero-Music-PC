"""Motor Qobuz Desktop para o Zero Music (portado e adaptado do ZERO PLAYER APK).

Recursos:
- Autenticação oficial com a conta Qobuz do próprio usuário (sem chaves embutidas, sem contorno de DRM).
- Rotação automática de App Secrets com lock e persistência do índice válido.
- QobuzCandidateMatcher fiel ao APK: prioriza ISRC exato, valida duração (<= 12% sem ISRC) e recusa
  versões incorretas (ao vivo, remix, acústica, instrumental/karaoke, sped up/slowed/nightcore,
  a cappella, demo), mantendo remaster e radio edit.
- Cache LRU de buscas em memória + disco (qobuz_match_cache.json) para evitar buscas repetidas.
- Suporte nativo a FLAC (format_id 27 / 7 / 6) e MP3 320 kbps (format_id 5) sem conversão enganosa,
  rejeitando prévias de 30s.
- Download resiliente com pool de conexões HTTP (requests.Session), retomada por HTTP Range,
  arquivo .part oculto na pasta de destino, rename atômico para MP3 e gravação de tags/capa FLAC.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Callable, Optional
import unicodedata

import requests
from requests.adapters import HTTPAdapter

QOBUZ_API_BASE = 'https://www.qobuz.com/api.json/0.2'
FORMAT_MP3_320 = 5
FORMAT_FLAC_CD = 6
FORMAT_FLAC_HIRES_96 = 7
FORMAT_FLAC_HIRES_192 = 27
MIN_AUDIO_BYTES = 200_000
MIN_FLAC_BYTES = 64 * 1024

_MARKS_RE = re.compile(r'[\u0300-\u036f]+')
_NON_WORD_RE = re.compile(r'[^\w]+', re.UNICODE)
_FEAT_RE = re.compile(
    r'[\(\[]\s*(?:feat\.?|ft\.?|featuring|com|part\.?)\s[^\)\]]*[\)\]]|\s+(?:feat\.?|ft\.?|featuring)\s.*$',
    re.IGNORECASE,
)
_BRACKETS_RE = re.compile(r'[\(\[][^\)\]]*[\)\]]')

# Marcadores de versão distintos — portado de QobuzCandidateMatcher.versionMarkers do APK.
# Remaster e radio edit NÃO entram aqui (são aceitos como equivalentes à faixa original).
VERSION_MARKERS: dict[str, re.Pattern[str]] = {
    'live': re.compile(r'\blive\b|ao vivo|en vivo|unplugged|mtv unplugged', re.IGNORECASE),
    'remix': re.compile(r'\bremix\b|\bdub mix\b|\bclub mix\b|\bextended mix\b|\bvip mix\b', re.IGNORECASE),
    'acoustic': re.compile(r'\bacoustic\b|ac[uú]stic[oa]', re.IGNORECASE),
    'instrumental': re.compile(r'\binstrumental\b|\bkaraoke\b', re.IGNORECASE),
    'speed': re.compile(r'\bsped\s*up\b|\bslowed\b|\bnightcore\b|\breverb\b', re.IGNORECASE),
    'acapella': re.compile(r'\ba\s*capp?ella\b', re.IGNORECASE),
    'demo': re.compile(r'\bdemo\b', re.IGNORECASE),
}

MIN_CONFIDENCE = 0.72
MAX_DURATION_RATIO_DIFF = 0.12


def _fold(text: str) -> str:
    nfkd = unicodedata.normalize('NFKD', str(text or ''))
    return _MARKS_RE.sub('', nfkd).casefold()


def normalize_track_key(title: str) -> str:
    base = _BRACKETS_RE.sub(' ', _FEAT_RE.sub('', str(title or '')))
    return _NON_WORD_RE.sub(' ', _fold(base)).strip()


def version_markers(title: str, version: str = '') -> frozenset[str]:
    combined = f'{title or ""} {version or ""}'
    return frozenset(name for name, pattern in VERSION_MARKERS.items() if pattern.search(combined))


def _token_jaccard(a: str, b: str) -> float:
    sa = set(normalize_track_key(a).split())
    sb = set(normalize_track_key(b).split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


@dataclass
class TrackQuery:
    title: str
    artist: str
    album: str = ''
    isrc: str = ''
    duration_sec: int = 0
    explicit: bool = False

    def search_terms(self) -> list[str]:
        terms: list[str] = []
        if self.isrc and self.isrc.strip():
            terms.append(self.isrc.strip().upper())
        full = f'{self.artist} {self.title}'.strip()
        if full:
            terms.append(full)
        primary = self.artist.split(',')[0].strip()
        if primary and primary.casefold() != self.artist.strip().casefold():
            terms.append(f'{primary} {self.title}'.strip())
        # Deduplicação preservando prioridade (ISRC primeiro!)
        seen: set[str] = set()
        out: list[str] = []
        for t in terms:
            k = t.casefold()
            if k not in seen:
                seen.add(k)
                out.append(t)
        return out


@dataclass
class QobuzTrack:
    track_id: int
    title: str
    artist: str
    album: str = ''
    version: str = ''
    isrc: str = ''
    duration_sec: int = 0
    streamable: bool = True
    maximum_bit_depth: int = 16
    maximum_sampling_rate: float = 44.1
    cover_url: str = ''
    year: str = ''
    album_artist: str = ''
    track_number: int = 0
    disc_number: int = 0
    genre: str = ''
    label: str = ''
    composer: str = ''


@dataclass
class QobuzAccountInfo:
    display_name: str
    plan: str
    country: str
    hires_eligible: bool
    lossless_eligible: bool


@dataclass
class QobuzDownloadResult:
    ok: bool
    path: Optional[Path] = None
    codec: str = ''
    bit_depth: int = 0
    sample_rate_hz: int = 0
    bitrate_kbps: int = 0
    size_bytes: int = 0
    elapsed_ms: int = 0
    confidence: float = 0.0
    error: str = ''
    skipped_existing: bool = False


class QobuzCandidateMatcher:
    """Pontua candidatos do Qobuz com as mesmas regras de segurança do APK."""

    @staticmethod
    def confidence(query: TrackQuery, cand: QobuzTrack) -> float:
        if not cand.streamable:
            return 0.0

        q_markers = version_markers(query.title)
        c_markers = version_markers(cand.title, cand.version)
        # Rejeita versão diferente (live, remix, acoustic, instrumental, sped up, acapella, demo)
        if q_markers != c_markers:
            return 0.0

        # ISRC exato = máxima confiança (após validar que não é outra versão)
        q_isrc = (query.isrc or '').strip().upper()
        c_isrc = (cand.isrc or '').strip().upper()
        if q_isrc and c_isrc and q_isrc == c_isrc:
            return 1.0

        # Validação estrita de duração quando ambos conhecidos (máximo 12% de diferença sem ISRC)
        if query.duration_sec > 0 and cand.duration_sec > 0:
            diff_ratio = abs(query.duration_sec - cand.duration_sec) / max(query.duration_sec, 1)
            if diff_ratio > MAX_DURATION_RATIO_DIFF:
                return 0.0

        title_sim = _token_jaccard(query.title, cand.title)
        if normalize_track_key(query.title) == normalize_track_key(cand.title) and normalize_track_key(query.title):
            title_sim = 1.0

        artist_sim = _token_jaccard(query.artist, cand.artist)
        q_primary = normalize_track_key(query.artist.split(',')[0])
        c_artist_norm = normalize_track_key(cand.artist)
        if q_primary and q_primary in c_artist_norm:
            artist_sim = max(artist_sim, 0.92)

        if title_sim < 0.65 or artist_sim < 0.50:
            return 0.0

        dur_bonus = 0.08
        if query.duration_sec > 0 and cand.duration_sec > 0:
            diff = abs(query.duration_sec - cand.duration_sec)
            dur_bonus = 0.10 if diff <= 3 else (0.05 if diff <= 8 else 0.0)

        return min(0.98, 0.58 * title_sim + 0.32 * artist_sim + dur_bonus)


class AdaptiveConcurrency:
    """Controle adaptativo de concorrência (portado de AdaptiveLimiter do APK)."""

    def __init__(self, minimum: int = 2, maximum: int = 4, initial: int = 4):
        self._min = max(1, minimum)
        self._max = max(self._min, maximum)
        self._limit = max(self._min, min(self._max, initial))
        self._in_flight = 0
        self._ok_streak = 0
        self._spacing_sec = 0.0
        self._cond = threading.Condition()

    @property
    def limit(self) -> int:
        with self._cond:
            return self._limit

    @property
    def spacing_sec(self) -> float:
        with self._cond:
            return self._spacing_sec

    def acquire(self) -> None:
        with self._cond:
            while self._in_flight >= self._limit:
                self._cond.wait(timeout=0.5)
            self._in_flight += 1

    def release(self) -> None:
        with self._cond:
            self._in_flight = max(0, self._in_flight - 1)
            self._cond.notify_all()

    def report(self, success: bool) -> None:
        with self._cond:
            if success:
                self._ok_streak += 1
                self._spacing_sec = max(0.0, self._spacing_sec * 0.6)
                if self._ok_streak >= 6 and self._limit < self._max:
                    self._limit += 1
                    self._ok_streak = 0
                    self._cond.notify_all()
            else:
                self._ok_streak = 0
                self._limit = max(self._min, self._limit - 1)
                self._spacing_sec = min(2.0, max(0.25, self._spacing_sec * 1.8 if self._spacing_sec else 0.35))


def parse_flac_streaminfo(header: bytes) -> Optional[dict]:
    """Lê cabeçalho fLaC + bloco STREAMINFO (42 bytes) sem decodificar o áudio."""
    if len(header) < 42 or header[:4] != b'fLaC':
        return None
    if (header[4] & 0x7F) != 0:
        return None
    o = 18
    sample_rate = (header[o] << 12) | (header[o + 1] << 4) | (header[o + 2] >> 4)
    channels = ((header[o + 2] >> 1) & 0x07) + 1
    bits = (((header[o + 2] & 0x01) << 4) | (header[o + 3] >> 4)) + 1
    total_samples = (
        ((header[o + 3] & 0x0F) << 32)
        | (header[o + 4] << 24)
        | (header[o + 5] << 16)
        | (header[o + 6] << 8)
        | header[o + 7]
    )
    if not (8000 <= sample_rate <= 768000 and 4 <= bits <= 32):
        return None
    return {
        'codec': 'flac',
        'sample_rate_hz': sample_rate,
        'bit_depth': bits,
        'channels': channels,
        'duration_sec': round(total_samples / sample_rate, 2) if sample_rate else 0.0,
    }


def sniff_audio_container(header: bytes) -> str:
    if len(header) >= 4 and header[:4] == b'fLaC':
        return 'flac'
    if len(header) >= 3 and header[:3] == b'ID3':
        return 'mp3'
    if len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0:
        return 'mp3'
    if len(header) >= 8 and header[4:8] == b'ftyp':
        return 'm4a'
    if len(header) >= 4 and header[:4] == b'OggS':
        return 'ogg'
    return 'unknown'


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '_', str(name or '').strip())
    cleaned = cleaned.strip('. ')
    return cleaned[:160] if cleaned else 'Unknown'


class QobuzEngine:
    """Cliente e motor de download Qobuz desktop usando exclusivamente a conta do usuário."""

    def __init__(
        self,
        app_id: str = '',
        user_auth_token: str = '',
        app_secrets: Optional[list[str]] = None,
        cache_path: Optional[Path] = None,
        session: Optional[requests.Session] = None,
    ):
        self.app_id = (app_id or '').strip()
        self.user_auth_token = (user_auth_token or '').strip()
        self.app_secrets = [s.strip() for s in (app_secrets or []) if s and s.strip()]
        self._secret_idx = 0
        self._secret_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._search_cache: OrderedDict[str, tuple[QobuzTrack, float]] = OrderedDict()
        self._cache_path = cache_path
        self._limiter = AdaptiveConcurrency(minimum=2, maximum=4, initial=4)
        self._session = session or self._build_session()
        if self._cache_path:
            self._load_disk_cache()

    @staticmethod
    def _build_session() -> requests.Session:
        sess = requests.Session()
        adapter = HTTPAdapter(pool_connections=10, pool_maxsize=12)
        sess.mount('https://', adapter)
        sess.mount('http://', adapter)
        sess.headers.update({'User-Agent': 'ZeroMusicDesktop/1.1'})
        return sess

    def is_configured(self) -> bool:
        return bool(self.app_id and self.user_auth_token and self.app_secrets)

    def _headers(self) -> dict[str, str]:
        return {
            'X-App-Id': self.app_id,
            'X-User-Auth-Token': self.user_auth_token,
        }

    def validate_account(self, timeout: float = 12.0) -> Optional[QobuzAccountInfo]:
        if not (self.app_id and self.user_auth_token):
            return None
        try:
            resp = self._session.get(
                f'{QOBUZ_API_BASE}/user/get',
                headers=self._headers(),
                timeout=timeout,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            sub = data.get('subscription') or {}
            creds = data.get('credential') or {}
            params = creds.get('parameters') or {}
            return QobuzAccountInfo(
                display_name=str(data.get('display_name') or data.get('login') or 'Conta Qobuz'),
                plan=str(sub.get('offer') or creds.get('label') or 'Qobuz'),
                country=str(data.get('country_code') or ''),
                hires_eligible=bool(params.get('hires_streaming') or params.get('hires_purchases_streaming')),
                lossless_eligible=bool(params.get('lossless_streaming', True)),
            )
        except Exception:
            return None

    def _cache_key(self, query: TrackQuery) -> str:
        if query.isrc and query.isrc.strip():
            return f'isrc:{query.isrc.strip().upper()}'
        return f'txt:{normalize_track_key(query.artist)}|{normalize_track_key(query.title)}|{query.duration_sec}'

    def _load_disk_cache(self) -> None:
        if not self._cache_path or not self._cache_path.is_file():
            return
        try:
            raw = json.loads(self._cache_path.read_text(encoding='utf-8'))
            for k, v in raw.items():
                track = QobuzTrack(**v['track'])
                self._search_cache[k] = (track, float(v['conf']))
        except Exception:
            pass

    def _save_disk_cache(self) -> None:
        if not self._cache_path:
            return
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            with self._cache_lock:
                payload = {
                    k: {'track': t.__dict__, 'conf': c}
                    for k, (t, c) in list(self._search_cache.items())[-1024:]
                }
            tmp = self._cache_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
            tmp.replace(self._cache_path)
        except Exception:
            pass

    def search_best_match(self, query: TrackQuery, timeout: float = 12.0) -> Optional[tuple[QobuzTrack, float]]:
        if not self.is_configured():
            return None
        ck = self._cache_key(query)
        with self._cache_lock:
            hit = self._search_cache.get(ck)
            if hit is not None:
                self._search_cache.move_to_end(ck)
                return hit

        for term in query.search_terms():
            try:
                resp = self._session.get(
                    f'{QOBUZ_API_BASE}/track/search',
                    params={'query': term, 'limit': 12},
                    headers=self._headers(),
                    timeout=timeout,
                )
                if resp.status_code != 200:
                    continue
                items = ((resp.json() or {}).get('tracks') or {}).get('items') or []
                best: Optional[tuple[QobuzTrack, float]] = None
                for item in items:
                    alb = item.get('album') or {}
                    img = alb.get('image') or {}
                    perf = item.get('performer') or alb.get('artist') or {}
                    alb_art = alb.get('artist') or {}
                    genre_obj = alb.get('genre') or {}
                    label_obj = alb.get('label') or {}
                    comp_obj = item.get('composer') or {}
                    cand = QobuzTrack(
                        track_id=int(item.get('id') or 0),
                        title=str(item.get('title') or ''),
                        artist=str(perf.get('name') or ''),
                        album=str(alb.get('title') or ''),
                        version=str(item.get('version') or ''),
                        isrc=str(item.get('isrc') or ''),
                        duration_sec=int(item.get('duration') or 0),
                        streamable=bool(item.get('streamable', True)),
                        maximum_bit_depth=int(item.get('maximum_bit_depth') or 16),
                        maximum_sampling_rate=float(item.get('maximum_sampling_rate') or 44.1),
                        cover_url=str(img.get('large') or img.get('thumbnail') or img.get('small') or ''),
                        year=str(alb.get('release_date_original') or '')[:4],
                        album_artist=str(alb_art.get('name') or perf.get('name') or ''),
                        track_number=int(item.get('track_number') or 0),
                        disc_number=int(item.get('media_number') or 0),
                        genre=str(genre_obj.get('name') or ''),
                        label=str(label_obj.get('name') or ''),
                        composer=str(comp_obj.get('name') or ''),
                    )
                    if cand.track_id <= 0:
                        continue
                    score = QobuzCandidateMatcher.confidence(query, cand)
                    if score >= MIN_CONFIDENCE and (best is None or score > best[1]):
                        best = (cand, score)
                if best is not None:
                    with self._cache_lock:
                        self._search_cache[ck] = best
                        if len(self._search_cache) > 1024:
                            self._search_cache.popitem(last=False)
                    self._save_disk_cache()
                    return best
            except Exception:
                continue
        return None

    def get_file_url(self, track_id: int, format_id: int = FORMAT_FLAC_HIRES_192, timeout: float = 12.0) -> Optional[dict]:
        """Obtém URL assinada do Qobuz com rotação segura de App Secrets. Nunca loga secrets ou URLs."""
        if not self.is_configured():
            return None
        with self._secret_lock:
            start_idx = self._secret_idx
            secrets_snapshot = list(self.app_secrets)
        total = len(secrets_snapshot)
        for offset in range(total):
            idx = (start_idx + offset) % total
            secret = secrets_snapshot[idx]
            ts = str(int(time.time()))
            raw = f'trackgetFileUrlformat_id{format_id}intentstreamtrack_id{track_id}{ts}{secret}'
            sig = hashlib.md5(raw.encode('utf-8')).hexdigest()
            try:
                resp = self._session.get(
                    f'{QOBUZ_API_BASE}/track/getFileUrl',
                    params={
                        'track_id': track_id,
                        'format_id': format_id,
                        'intent': 'stream',
                        'request_ts': ts,
                        'request_sig': sig,
                    },
                    headers=self._headers(),
                    timeout=timeout,
                )
                if resp.status_code == 400:
                    # Secret incorreto: rotaciona para o próximo
                    continue
                if resp.status_code != 200:
                    return None
                data = resp.json() or {}
                url = str(data.get('url') or '').strip()
                # Rejeita prévia de 30s (sample=True ou ausência de URL)
                if not url or data.get('sample') is True:
                    return None
                with self._secret_lock:
                    self._secret_idx = idx
                return {
                    'url': url,
                    'bit_depth': int(data.get('bit_depth') or 16),
                    'sample_rate_hz': int(round(float(data.get('sampling_rate') or 44.1) * 1000)),
                    'format_id': int(data.get('format_id') or format_id),
                }
            except Exception:
                continue
        return None

    def download_track(
        self,
        query: TrackQuery,
        dest_root: Path,
        format_id: int = FORMAT_FLAC_HIRES_192,
        on_progress: Optional[Callable[[int, int], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> QobuzDownloadResult:
        """Identifica, baixa com retomada por Range, valida cabeçalho real e grava tags/capa."""
        t0 = time.perf_counter()
        wants_mp3 = format_id == FORMAT_MP3_320

        match = self.search_best_match(query)
        if not match:
            return QobuzDownloadResult(ok=False, error='Sem correspondência confiável no Qobuz')
        track, conf = match

        artist_dir = sanitize_filename(track.artist or query.artist)
        album_dir = sanitize_filename(track.album or query.album or 'Singles')
        base_name = sanitize_filename(track.title or query.title)
        target_dir = dest_root / artist_dir / album_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        # Deduplicação em disco: preserva FLAC íntegro já existente (nunca substitui FLAC por MP3!)
        existing_flac = target_dir / f'{base_name}.flac'
        if existing_flac.is_file() and existing_flac.stat().st_size >= MIN_FLAC_BYTES:
            info = parse_flac_streaminfo(existing_flac.read_bytes()[:42])
            if info:
                return QobuzDownloadResult(
                    ok=True,
                    path=existing_flac,
                    codec='flac',
                    bit_depth=info['bit_depth'],
                    sample_rate_hz=info['sample_rate_hz'],
                    size_bytes=existing_flac.stat().st_size,
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    confidence=conf,
                    skipped_existing=True,
                )
        if wants_mp3:
            existing_mp3 = target_dir / f'{base_name}.mp3'
            if existing_mp3.is_file() and existing_mp3.stat().st_size >= MIN_AUDIO_BYTES:
                return QobuzDownloadResult(
                    ok=True,
                    path=existing_mp3,
                    codec='mp3',
                    bitrate_kbps=320,
                    sample_rate_hz=44100,
                    size_bytes=existing_mp3.stat().st_size,
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    confidence=conf,
                    skipped_existing=True,
                )

        self._limiter.acquire()
        tmp = target_dir / f'.{base_name}.{track.track_id}.part'
        try:
            file_info = self.get_file_url(track.track_id, format_id=format_id)
            if not file_info:
                self._limiter.report(False)
                return QobuzDownloadResult(ok=False, error='Qobuz não retornou stream autorizado')

            ok = self._download_resilient(file_info['url'], tmp, on_progress=on_progress, cancel_event=cancel_event)
            self._limiter.report(ok)
            if not ok:
                if tmp.exists():
                    tmp.unlink(missing_ok=True)
                return QobuzDownloadResult(ok=False, error='Falha ou cancelamento na transferência')
        finally:
            self._limiter.release()

        try:
            header = tmp.read_bytes()[:42]
            container = sniff_audio_container(header)
            size = tmp.stat().st_size
            if container == 'flac':
                info = parse_flac_streaminfo(header)
                if not info or size < MIN_FLAC_BYTES:
                    tmp.unlink(missing_ok=True)
                    return QobuzDownloadResult(ok=False, error='Arquivo FLAC inválido ou truncado')
                final_path = target_dir / f'{base_name}.flac'
                tmp.replace(final_path)
                self._embed_flac_tags(final_path, track)
                return QobuzDownloadResult(
                    ok=True,
                    path=final_path,
                    codec='flac',
                    bit_depth=info['bit_depth'],
                    sample_rate_hz=info['sample_rate_hz'],
                    size_bytes=final_path.stat().st_size,
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    confidence=conf,
                )
            elif container == 'mp3':
                if size < MIN_AUDIO_BYTES:
                    tmp.unlink(missing_ok=True)
                    return QobuzDownloadResult(ok=False, error='MP3 pequeno demais (prévia rejeitada)')
                final_path = target_dir / f'{base_name}.mp3'
                tmp.replace(final_path)
                self._embed_mp3_tags(final_path, track)
                return QobuzDownloadResult(
                    ok=True,
                    path=final_path,
                    codec='mp3',
                    bitrate_kbps=320,
                    sample_rate_hz=44100,
                    size_bytes=final_path.stat().st_size,
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    confidence=conf,
                )
            else:
                tmp.unlink(missing_ok=True)
                return QobuzDownloadResult(ok=False, error=f'Contêiner não reconhecido ({container})')
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            return QobuzDownloadResult(ok=False, error=str(exc))

    def _download_resilient(
        self,
        url: str,
        tmp: Path,
        on_progress: Optional[Callable[[int, int], None]] = None,
        cancel_event: Optional[threading.Event] = None,
        max_attempts: int = 4,
    ) -> bool:
        for attempt in range(max_attempts):
            if cancel_event and cancel_event.is_set():
                return False
            existing = tmp.stat().st_size if tmp.exists() else 0
            headers = {'Range': f'bytes={existing}-'} if existing > 0 else {}
            try:
                with self._session.get(url, headers=headers, stream=True, timeout=(10, 30)) as resp:
                    if resp.status_code in (408, 425, 429, 500, 502, 503, 504):
                        time.sleep(min(4.0, 0.4 * (2 ** attempt)))
                        continue
                    if resp.status_code == 416:
                        tmp.unlink(missing_ok=True)
                        continue
                    if resp.status_code not in (200, 206):
                        return False
                    append = resp.status_code == 206 and existing > 0
                    mode = 'ab' if append else 'wb'
                    done = existing if append else 0
                    cl = int(resp.headers.get('Content-Length') or 0)
                    total = (done + cl) if (append and cl > 0) else cl
                    with open(tmp, mode) as fh:
                        for chunk in resp.iter_content(chunk_size=64 * 1024):
                            if cancel_event and cancel_event.is_set():
                                return False
                            if chunk:
                                fh.write(chunk)
                                done += len(chunk)
                                if on_progress:
                                    on_progress(done, total)
                    if total > 0 and tmp.stat().st_size < total:
                        time.sleep(0.4 * (attempt + 1))
                        continue
                    return True
            except requests.RequestException:
                time.sleep(min(4.0, 0.4 * (2 ** attempt)))
        return False

    def _fetch_cover_bytes(self, track: QobuzTrack) -> tuple[bytes, str] | None:
        if track.cover_url:
            try:
                c_resp = self._session.get(track.cover_url, timeout=8)
                if c_resp.status_code == 200 and 100 < len(c_resp.content) <= 8 * 1024 * 1024:
                    mime = 'image/png' if c_resp.content[:8] == b'\x89PNG\r\n\x1a\n' else 'image/jpeg'
                    return c_resp.content, mime
            except Exception:
                pass
        return None

    def _embed_flac_tags(self, flac_path: Path, track: QobuzTrack) -> None:
        try:
            from mutagen.flac import FLAC, Picture
            audio = FLAC(str(flac_path))
            if track.title:
                audio['title'] = track.title
            if track.artist:
                audio['artist'] = track.artist
            if track.album_artist or track.artist:
                audio['albumartist'] = track.album_artist or track.artist
            if track.album:
                audio['album'] = track.album
            if track.track_number > 0:
                audio['tracknumber'] = str(track.track_number)
            if track.disc_number > 0:
                audio['discnumber'] = str(track.disc_number)
            if track.genre:
                audio['genre'] = track.genre
            if track.isrc:
                audio['isrc'] = track.isrc
            if track.year:
                audio['date'] = track.year
            if track.label:
                audio['organization'] = track.label
            if track.composer:
                audio['composer'] = track.composer
            if not audio.pictures:
                cov = self._fetch_cover_bytes(track)
                if cov:
                    pic = Picture()
                    pic.type = 3
                    pic.mime = cov[1]
                    pic.data = cov[0]
                    audio.add_picture(pic)
            audio.save()
        except Exception:
            pass

    def _embed_mp3_tags(self, mp3_path: Path, track: QobuzTrack) -> None:
        """Grava metadados ID3v2 completos (título, artista, álbum, ano, gênero, ISRC, capa) no MP3 320 kbps."""
        try:
            from mutagen.id3 import (
                APIC,
                ID3,
                ID3NoHeaderError,
                TALB,
                TCOM,
                TCON,
                TDRC,
                TIT2,
                TPE1,
                TPE2,
                TPOS,
                TPUB,
                TRCK,
                TSRC,
            )
            try:
                tags = ID3(str(mp3_path))
            except ID3NoHeaderError:
                tags = ID3()
            if track.title:
                tags.delall('TIT2')
                tags.add(TIT2(encoding=3, text=track.title))
            if track.artist:
                tags.delall('TPE1')
                tags.add(TPE1(encoding=3, text=track.artist))
            if track.album_artist or track.artist:
                tags.delall('TPE2')
                tags.add(TPE2(encoding=3, text=track.album_artist or track.artist))
            if track.album:
                tags.delall('TALB')
                tags.add(TALB(encoding=3, text=track.album))
            if track.track_number > 0:
                tags.delall('TRCK')
                tags.add(TRCK(encoding=3, text=str(track.track_number)))
            if track.disc_number > 0:
                tags.delall('TPOS')
                tags.add(TPOS(encoding=3, text=str(track.disc_number)))
            if track.genre:
                tags.delall('TCON')
                tags.add(TCON(encoding=3, text=track.genre))
            if track.year:
                tags.delall('TDRC')
                tags.add(TDRC(encoding=3, text=track.year))
            if track.isrc:
                tags.delall('TSRC')
                tags.add(TSRC(encoding=3, text=track.isrc))
            if track.label:
                tags.delall('TPUB')
                tags.add(TPUB(encoding=3, text=track.label))
            if track.composer:
                tags.delall('TCOM')
                tags.add(TCOM(encoding=3, text=track.composer))
            if not tags.getall('APIC'):
                cov = self._fetch_cover_bytes(track)
                if cov:
                    tags.add(APIC(encoding=3, mime=cov[1], type=3, desc='Cover', data=cov[0]))
            tags.save(str(mp3_path), v2_version=3)
        except Exception:
            pass
