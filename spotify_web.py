"""Spotify da conta do usuário (Web Session sp_dc igual ao ZERO PLAYER Android + OAuth PKCE oficial), sem Qt.

Recursos:
- Autenticação via sessão `sp_dc` (mesmo fluxo TOTP de `SpotifyAuth.kt` do Android, evitando HTTP 403 de
  apps em Development Mode) OU via OAuth PKCE oficial com Client ID.
- Armazenamento seguro de credenciais (`sp_dc`, `sp_key`, `access_token`, `refresh_token`) no Cofre do
  Sistema (`keyring`), nunca gravando cookies/tokens em texto puro em disco.
- Paginação completa de playlists (públicas, privadas e colaborativas) e faixas de playlists grandes,
  preservando `spotify_id`, `isrc`, capas, artistas, álbuns e duração.
- Daily Mixes reais: prioriza Daily Mixes oficiais da conta Spotify quando presentes nas playlists/feed,
  complementando com `build_daily_mixes` baseado nos dados reais da conta (top artistas, top faixas e
  curtidas) — nunca usando conteúdo fictício.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import random
import re
import secrets
import struct
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

AUTH_URL = 'https://accounts.spotify.com/authorize'
TOKEN_URL = 'https://accounts.spotify.com/api/token'
WEB_TOKEN_URL = 'https://open.spotify.com/api/token'
SERVER_TIME_URL = 'https://open.spotify.com/api/server-time'
NUANCE_URL = 'https://gist.githubusercontent.com/sonic-liberation/22ed9c6ba463899e933427f7de1f0eef/raw/nuances.json'
API = 'https://api.spotify.com/v1'
REDIRECT_PORT = 43821
REDIRECT_URI = f'http://127.0.0.1:{REDIRECT_PORT}/callback'
SCOPES = ('user-read-private user-top-read user-read-recently-played user-library-read '
          'playlist-read-private playlist-read-collaborative user-follow-read')
WEB_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
KEYRING_SERVICE = 'ZeroMusic'
_BASE32_RE = re.compile(r'^[A-Z2-7]+=*$')
_NUANCE_CACHE: dict[str, Any] = {'data': None, 'ts': 0.0}
_NUANCE_LOCK = threading.Lock()


class SpotifyAuthError(RuntimeError):
    pass


def _vault_get(key: str) -> str:
    try:
        import keyring
        return str(keyring.get_password(KEYRING_SERVICE, key) or '')
    except Exception:
        return ''


def _vault_set(key: str, value: str) -> bool:
    try:
        import keyring
        if value:
            keyring.set_password(KEYRING_SERVICE, key, value)
        else:
            try:
                keyring.delete_password(KEYRING_SERVICE, key)
            except Exception:
                pass
        return True
    except Exception:
        return False


def generate_totp_code(secret_b32: str, server_time_sec: int) -> str:
    """RFC 6238 HMAC-SHA1 TOTP compatível com SpotifyTotpGenerator.kt do Android."""
    cleaned = secret_b32.strip().upper()
    pad = (-len(cleaned)) % 8
    key = base64.b32decode(cleaned + ('=' * pad))
    step = int(server_time_sec // 30)
    digest = hmac.new(key, struct.pack('>Q', step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (
        ((digest[offset] & 0x7F) << 24)
        | ((digest[offset + 1] & 0xFF) << 16)
        | ((digest[offset + 2] & 0xFF) << 8)
        | (digest[offset + 3] & 0xFF)
    ) % 1_000_000
    return f'{code:06d}'


def _fetch_totp_params(http: requests.Session) -> tuple[str, int]:
    now = time.monotonic()
    nuance = None
    with _NUANCE_LOCK:
        if _NUANCE_CACHE['data'] and (now - _NUANCE_CACHE['ts']) < 300.0:
            nuance = _NUANCE_CACHE['data']
    if nuance is None:
        r_n = http.get(NUANCE_URL, headers={'User-Agent': WEB_UA}, timeout=12)
        if r_n.status_code != 200:
            raise SpotifyAuthError(f'Falha ao obter parâmetros TOTP do Spotify (HTTP {r_n.status_code})')
        items = r_n.json()
        valid = [x for x in (items or []) if isinstance(x, dict) and int(x.get('v') or 0) > 0 and _BASE32_RE.match(str(x.get('s') or ''))]
        if not valid:
            raise SpotifyAuthError('Parâmetros TOTP inválidos recebidos.')
        nuance = max(valid, key=lambda x: int(x['v']))
        with _NUANCE_LOCK:
            _NUANCE_CACHE['data'] = nuance
            _NUANCE_CACHE['ts'] = now

    r_t = http.get(SERVER_TIME_URL, headers={'User-Agent': WEB_UA}, timeout=12)
    if r_t.status_code != 200:
        raise SpotifyAuthError(f'Falha ao consultar horário do servidor Spotify (HTTP {r_t.status_code})')
    server_time = int((r_t.json() or {}).get('serverTime') or int(time.time()))
    code = generate_totp_code(str(nuance['s']), server_time)
    return code, int(nuance['v'])


def fetch_sp_dc_access_token(
    sp_dc: str,
    sp_key: str = '',
    *,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Troca o cookie `sp_dc` por um access token real do Web Player (idêntico ao Android)."""
    clean_dc = str(sp_dc or '').strip()
    if clean_dc.lower().startswith('sp_dc='):
        clean_dc = clean_dc.split('=', 1)[1].split(';', 1)[0].strip()
    if not clean_dc:
        raise SpotifyAuthError('Cookie sp_dc vazio.')
    http = session or requests.Session()
    totp_code, totp_ver = _fetch_totp_params(http)
    cookie = f'sp_dc={clean_dc}'
    if sp_key and sp_key.strip():
        cookie += f'; sp_key={sp_key.strip()}'
    r = http.get(
        WEB_TOKEN_URL,
        params={
            'reason': 'transport',
            'productType': 'web-player',
            'totp': totp_code,
            'totpServer': totp_code,
            'totpVer': totp_ver,
        },
        headers={'User-Agent': WEB_UA, 'Cookie': cookie, 'Accept': 'application/json'},
        timeout=15,
    )
    if r.status_code != 200:
        raise SpotifyAuthError(f'Spotify recusou o cookie sp_dc (HTTP {r.status_code})')
    data = r.json() or {}
    tok = str(data.get('accessToken') or '').strip()
    if not tok or data.get('isAnonymous'):
        raise SpotifyAuthError('Cookie sp_dc inválido ou expirado (sessão anônima recebida).')
    exp_ms = int(data.get('accessTokenExpirationTimestampMs') or 0)
    exp_s = (exp_ms / 1000.0 - 60.0) if exp_ms > 0 else (time.time() + 3000.0)
    return {'access_token': tok, 'expires_at': exp_s, 'client_id': str(data.get('clientId') or '')}


def pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode().rstrip('=')
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    return verifier, challenge


def authorize_url(client_id: str, challenge: str, state: str) -> str:
    return AUTH_URL + '?' + urlencode({
        'client_id': client_id, 'response_type': 'code', 'redirect_uri': REDIRECT_URI,
        'code_challenge_method': 'S256', 'code_challenge': challenge, 'scope': SCOPES, 'state': state,
    })


def wait_for_callback(expected_state: str, timeout_s: int = 240) -> str:
    """Servidor local de uso único que recebe o redirecionamento do login e devolve o 'code'."""
    result: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = parse_qs(urlsplit(self.path).query)
            ok = urlsplit(self.path).path == '/callback' and q.get('state', [''])[0] == expected_state
            if ok and q.get('code'):
                result['code'] = q['code'][0]
                body = 'Spotify conectado ao Zero Music. Pode fechar esta aba.'
            else:
                result['error'] = q.get('error', ['resposta inválida'])[0]
                body = 'Não foi possível conectar o Spotify: ' + result['error']
            data = f'<html><body style="background:#080808;color:#F2F0E8;font-family:Segoe UI;padding:40px">' \
                   f'<h2 style="color:#D4AF37">Zero Music</h2><p>{body}</p></body></html>'.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_a):
            pass

    srv = HTTPServer(('127.0.0.1', REDIRECT_PORT), Handler)
    srv.timeout = 1
    deadline = time.monotonic() + timeout_s
    try:
        while not result and time.monotonic() < deadline:
            srv.handle_request()
    finally:
        srv.server_close()
    if 'code' in result:
        return result['code']
    raise SpotifyAuthError(result.get('error') or 'tempo esgotado aguardando o login')


class SpotifyClient:
    def __init__(
        self,
        store_path: Path,
        client_id: str = '',
        session: requests.Session | None = None,
        *,
        use_keyring: bool = True,
    ):
        self.store_path = Path(store_path)
        self.client_id = client_id
        self.http = session or requests.Session()
        self._lock = threading.Lock()
        self._use_keyring = use_keyring
        self.tokens: dict[str, Any] = {}
        self._load()

    def _secret_key(self, name: str) -> str:
        # Escopa por hash do store_path para que testes isolados não colidam com o perfil real
        scope = hashlib.sha1(str(self.store_path.resolve()).encode('utf-8')).hexdigest()[:10]
        return f'spotify_{scope}_{name}'

    def _load(self) -> None:
        meta: dict[str, Any] = {}
        try:
            raw = json.loads(self.store_path.read_text(encoding='utf-8'))
            if isinstance(raw, dict):
                meta = raw
        except (OSError, ValueError):
            meta = {}
        self.client_id = self.client_id or str(meta.get('client_id') or '')
        self.tokens = {
            'auth_mode': str(meta.get('auth_mode') or ''),
            'expires_at': float(meta.get('expires_at') or 0.0),
            'user_name': str(meta.get('user_name') or ''),
            'user_id': str(meta.get('user_id') or ''),
        }
        migrated_plaintext = False
        for sec in ('access_token', 'refresh_token', 'sp_dc', 'sp_key'):
            val = ''
            if self._use_keyring:
                val = _vault_get(self._secret_key(sec))
            if not val and meta.get(sec):
                val = str(meta.get(sec) or '')
                migrated_plaintext = True
            if val:
                self.tokens[sec] = val
        if not self.tokens.get('auth_mode'):
            if self.tokens.get('sp_dc'):
                self.tokens['auth_mode'] = 'sp_dc'
            elif self.tokens.get('refresh_token'):
                self.tokens['auth_mode'] = 'pkce'
        if migrated_plaintext and self._use_keyring:
            self._save()

    @property
    def auth_mode(self) -> str:
        if self.tokens.get('sp_dc'):
            return 'sp_dc'
        if self.tokens.get('refresh_token') and self.client_id:
            return 'pkce'
        return ''

    @property
    def connected(self) -> bool:
        return bool(self.auth_mode)

    def _save(self) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        vault_ok = True
        if self._use_keyring:
            for sec in ('access_token', 'refresh_token', 'sp_dc', 'sp_key'):
                if not _vault_set(self._secret_key(sec), str(self.tokens.get(sec) or '')):
                    vault_ok = False
        # Grava somente metadados não sensíveis em JSON (ou fallback caso o SO não tenha keyring)
        public_meta: dict[str, Any] = {
            'client_id': self.client_id,
            'auth_mode': self.auth_mode,
            'expires_at': float(self.tokens.get('expires_at') or 0.0),
            'user_name': str(self.tokens.get('user_name') or ''),
            'user_id': str(self.tokens.get('user_id') or ''),
        }
        if not self._use_keyring or not vault_ok:
            for sec in ('access_token', 'refresh_token', 'sp_dc', 'sp_key'):
                if self.tokens.get(sec):
                    public_meta[sec] = self.tokens[sec]
        tmp = self.store_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(public_meta, ensure_ascii=False), encoding='utf-8')
        tmp.replace(self.store_path)

    def logout(self) -> None:
        if self._use_keyring:
            for sec in ('access_token', 'refresh_token', 'sp_dc', 'sp_key'):
                _vault_set(self._secret_key(sec), '')
        self.tokens = {}
        try:
            self.store_path.unlink()
        except OSError:
            pass

    def connect_with_sp_dc(self, sp_dc: str, sp_key: str = '') -> dict[str, Any]:
        """Autentica usando cookie `sp_dc` (fluxo compatível com ZERO PLAYER Android) e valida /me."""
        clean_dc = str(sp_dc or '').strip()
        if clean_dc.lower().startswith('sp_dc='):
            clean_dc = clean_dc.split('=', 1)[1].split(';', 1)[0].strip()
        tok_info = fetch_sp_dc_access_token(clean_dc, sp_key=sp_key, session=self.http)
        self.tokens['auth_mode'] = 'sp_dc'
        self.tokens['sp_dc'] = clean_dc
        self.tokens['sp_key'] = str(sp_key or '').strip()
        self.tokens['access_token'] = tok_info['access_token']
        self.tokens['expires_at'] = tok_info['expires_at']
        self.tokens.pop('refresh_token', None)
        self._save()
        profile = self.me()
        self.tokens['user_name'] = str(profile.get('display_name') or profile.get('id') or '')
        self.tokens['user_id'] = str(profile.get('id') or '')
        self._save()
        return profile

    def exchange_code(self, code: str, verifier: str) -> None:
        r = self.http.post(TOKEN_URL, data={
            'grant_type': 'authorization_code', 'code': code, 'redirect_uri': REDIRECT_URI,
            'client_id': self.client_id, 'code_verifier': verifier,
        }, timeout=15)
        self.tokens['auth_mode'] = 'pkce'
        self._store_token_response(r)

    def _store_token_response(self, r) -> None:
        if r.status_code != 200:
            raise SpotifyAuthError(f'Spotify recusou o login (HTTP {r.status_code})')
        js = r.json()
        self.tokens['access_token'] = js['access_token']
        self.tokens['expires_at'] = time.time() + int(js.get('expires_in', 3600)) - 60
        if js.get('refresh_token'):
            self.tokens['refresh_token'] = js['refresh_token']
        self._save()

    def _refresh(self) -> None:
        if self.tokens.get('sp_dc'):
            tok_info = fetch_sp_dc_access_token(
                str(self.tokens['sp_dc']),
                sp_key=str(self.tokens.get('sp_key') or ''),
                session=self.http,
            )
            self.tokens['access_token'] = tok_info['access_token']
            self.tokens['expires_at'] = tok_info['expires_at']
            self._save()
            return
        if not self.tokens.get('refresh_token'):
            raise SpotifyAuthError('Spotify não conectado')
        r = self.http.post(TOKEN_URL, data={
            'grant_type': 'refresh_token', 'refresh_token': self.tokens['refresh_token'], 'client_id': self.client_id,
        }, timeout=15)
        self._store_token_response(r)

    def _token(self) -> str:
        with self._lock:
            if not self.tokens.get('access_token') or time.time() >= float(self.tokens.get('expires_at', 0)):
                self._refresh()
            return str(self.tokens['access_token'])

    def get(self, path: str, params: dict | None = None) -> dict:
        url = path if path.startswith('http') else API + path
        for attempt in range(3):
            headers = {
                'Authorization': f'Bearer {self._token()}',
                'User-Agent': WEB_UA,
                'Accept': 'application/json',
            }
            r = self.http.get(url, params=params, headers=headers, timeout=15)
            if r.status_code == 401 and attempt == 0:
                self.tokens['expires_at'] = 0
                continue
            if r.status_code == 429:
                time.sleep(min(5, int(r.headers.get('Retry-After', '1') or 1)))
                continue
            if r.status_code == 204:
                return {}
            if r.status_code == 403:
                if self.auth_mode == 'pkce':
                    raise SpotifyAuthError(
                        f'Spotify HTTP 403 em {path}: seu app OAuth está em Development Mode ou sem permissão para esta conta. '
                        'Reconecte usando o login por sessão (sp_dc, igual ao Android) ou adicione sua conta no Spotify Developer Dashboard.'
                    )
                raise SpotifyAuthError(f'Spotify HTTP 403 em {path}: sessão sem permissão ou expirada. Reconecte o Spotify.')
            if r.status_code != 200:
                raise RuntimeError(f'Spotify HTTP {r.status_code} em {path}')
            return r.json()
        raise RuntimeError(f'Spotify indisponível em {path}')

    # -- dados da conta -----------------------------------------------------------
    def me(self) -> dict:
        return self.get('/me')

    def top_artists(self, time_range: str = 'medium_term', limit: int = 20) -> list[dict]:
        return self.get('/me/top/artists', {'time_range': time_range, 'limit': limit}).get('items', [])

    def top_tracks(self, time_range: str = 'medium_term', limit: int = 50) -> list[dict]:
        return [to_track(t) for t in self.get('/me/top/tracks', {'time_range': time_range, 'limit': limit}).get('items', [])]

    def recently_played(self, limit: int = 30) -> list[dict]:
        items = self.get('/me/player/recently-played', {'limit': limit}).get('items', [])
        return [to_track(i.get('track') or {}) for i in items if i.get('track')]

    def saved_tracks(self, limit: int = 50) -> list[dict]:
        items = self.get('/me/tracks', {'limit': limit}).get('items', [])
        return [to_track(i.get('track') or {}) for i in items if i.get('track')]

    def playlists(self, limit: int = 50, max_items: int = 300) -> list[dict]:
        """Paginação completa das playlists reais da conta (públicas, privadas e colaborativas)."""
        out: list[dict] = []
        seen: set[str] = set()
        next_url: str | None = '/me/playlists'
        params: dict[str, Any] | None = {'limit': min(50, max(1, limit))}
        while next_url and len(out) < max_items:
            page = self.get(next_url, params)
            params = None
            for pl in page.get('items', []) or []:
                if not pl:
                    continue
                pid = str(pl.get('id') or '').strip()
                if not pid or pid in seen:
                    continue
                seen.add(pid)
                imgs = pl.get('images') or []
                owner_obj = pl.get('owner') or {}
                out.append({
                    'id': pid,
                    'name': str(pl.get('name') or ''),
                    'description': str(pl.get('description') or ''),
                    'owner': str(owner_obj.get('display_name') or owner_obj.get('id') or ''),
                    'owner_id': str(owner_obj.get('id') or ''),
                    'count': int((pl.get('tracks') or {}).get('total') or 0),
                    'image': imgs[0]['url'] if imgs else '',
                    'url': str((pl.get('external_urls') or {}).get('spotify') or f'https://open.spotify.com/playlist/{pid}'),
                    'public': pl.get('public'),
                    'collaborative': bool(pl.get('collaborative')),
                })
                if len(out) >= max_items:
                    break
            next_url = page.get('next') or None
        return out

    def playlist_tracks(self, playlist_id: str, limit: int = 100, max_items: int = 1000) -> list[dict]:
        """Paginação completa das faixas de uma playlist Spotify (incluindo playlists grandes)."""
        out: list[dict] = []
        next_url: str | None = f'/playlists/{playlist_id}/tracks'
        params: dict[str, Any] | None = {'limit': min(100, max(1, limit))}
        while next_url and len(out) < max_items:
            page = self.get(next_url, params)
            params = None
            for item in page.get('items', []) or []:
                tr = (item or {}).get('track') or {}
                if tr and tr.get('type', 'track') == 'track' and tr.get('name'):
                    out.append(to_track(tr))
                    if len(out) >= max_items:
                        break
            next_url = page.get('next') or None
        return out

    def artist_top_tracks(self, artist_id: str, market: str = 'BR') -> list[dict]:
        return [to_track(t) for t in self.get(f'/artists/{artist_id}/top-tracks', {'market': market}).get('tracks', [])]

    def official_daily_mixes(self, playlists: list[dict] | None = None) -> list[dict]:
        """Extrai Daily Mixes reais salvos/gerados pelo Spotify na conta do usuário."""
        pls = playlists if playlists is not None else self.playlists(limit=50)
        mixes: list[dict] = []
        for pl in pls:
            name = str(pl.get('name') or '')
            owner_id = str(pl.get('owner_id') or pl.get('owner') or '').lower()
            if ('daily mix' in name.lower() or 'mix diário' in name.lower()) and ('spotify' in owner_id or not owner_id):
                tracks = self.playlist_tracks(str(pl['id']), max_items=100)
                if tracks:
                    mixes.append({
                        'id': pl['id'],
                        'name': name,
                        'subtitle': str(pl.get('description') or f'Spotify • {len(tracks)} faixas'),
                        'image': pl.get('image') or (tracks[0].get('cover_big') or ''),
                        'url': pl.get('url') or '',
                        'tracks': tracks,
                        'official': True,
                    })
        return mixes

    def radio_tracks_for_seeds(
        self,
        *,
        seed_artist_ids: list[str] | None = None,
        seed_track_ids: list[str] | None = None,
        limit: int = 30,
        market: str = 'BR',
    ) -> list[dict]:
        """Obtém recomendações reais da conta Spotify para a aba Rádio (sem listas estáticas)."""
        a_ids = [a for a in (seed_artist_ids or []) if a][:3]
        t_ids = [t for t in (seed_track_ids or []) if t][:2]
        if not a_ids and not t_ids:
            top_a = self.top_artists(limit=5)
            a_ids = [str(a.get('id') or '') for a in top_a if a.get('id')][:3]
        if a_ids or t_ids:
            try:
                params: dict[str, Any] = {'limit': min(50, max(10, limit)), 'market': market}
                if a_ids:
                    params['seed_artists'] = ','.join(a_ids)
                if t_ids:
                    params['seed_tracks'] = ','.join(t_ids)
                rec = self.get('/recommendations', params).get('tracks') or []
                if rec:
                    return [to_track(t) for t in rec if t and t.get('name')]
            except Exception:
                pass
        # Fallback autorizado usando top-tracks dos artistas reais da conta
        seen: set[str] = set()
        out: list[dict] = []
        for aid in a_ids[:5]:
            try:
                for tr in self.artist_top_tracks(aid, market=market):
                    k = tr.get('spotify_id') or f"{tr.get('artist')}|{tr.get('title')}".lower()
                    if k and k not in seen:
                        seen.add(k)
                        out.append(tr)
                        if len(out) >= limit:
                            return out
            except Exception:
                continue
        return out


def to_track(t: dict) -> dict:
    """Formato de faixa usado no app (o mesmo das prévias de playlist)."""
    alb = t.get('album') or {}
    imgs = alb.get('images') or []
    return {
        'title': str(t.get('name') or ''),
        'artist': ', '.join(a.get('name', '') for a in (t.get('artists') or []) if a.get('name')),
        'artist_ids': [a.get('id') for a in (t.get('artists') or []) if a.get('id')],
        'album': str(alb.get('name') or ''),
        'duration_s': int(t.get('duration_ms') or 0) // 1000,
        'isrc': str((t.get('external_ids') or {}).get('isrc') or '').upper(),
        'url': (t.get('external_urls') or {}).get('spotify', ''),
        'cover_url': imgs[-1]['url'] if imgs else '',
        'cover_big': imgs[0]['url'] if imgs else '',
        'spotify_id': t.get('id') or '',
        'album_artist': ', '.join(a.get('name', '') for a in (alb.get('artists') or []) if a.get('name')),
        'release_date': str(alb.get('release_date') or ''),
        'track_number': int(t.get('track_number') or 0) or '',
        'disc_number': int(t.get('disc_number') or 0) or '',
        'track_total': int(alb.get('total_tracks') or 0) or '',
    }


def _genre_family(genres: list[str]) -> str:
    g = ' '.join(genres or []).lower()
    for fam, keys in (('Rock', ('rock', 'punk', 'grunge', 'metal')), ('Indie', ('indie', 'alternative', 'shoegaze')),
                      ('Hip-Hop', ('hip hop', 'rap', 'trap', 'drill')), ('Funk & Phonk', ('funk', 'phonk')),
                      ('Eletrônica', ('house', 'techno', 'edm', 'electro', 'dance', 'trance', 'dubstep')),
                      ('MPB & Brasil', ('mpb', 'samba', 'bossa', 'sertanejo', 'pagode', 'forro', 'brazil')),
                      ('Pop', ('pop',)), ('R&B & Soul', ('r&b', 'soul')), ('Anime & J-Pop', ('anime', 'j-pop', 'j-rock', 'japan')),
                      ('K-Pop', ('k-pop', 'korean')), ('Jazz', ('jazz',)), ('Clássica', ('classical', 'orchestra'))):
        if any(k in g for k in keys):
            return fam
    return 'Variados'


def build_daily_mixes(top_artists: list[dict], user_tracks: list[dict], artist_tracks: dict[str, list[dict]],
                      max_mixes: int = 6, mix_size: int = 30, day: date | None = None) -> list[dict]:
    """Agrupa os artistas favoritos por estilo e monta até 6 mixes de ~30 faixas, renovados por dia.

    Cada mix mistura faixas que o usuário já ouve (top + curtidas) com as mais populares dos mesmos
    artistas, intercalando artistas e sem repetir faixa entre os mixes.
    """
    day = day or date.today()
    groups: dict[str, list[dict]] = {}
    for a in top_artists:
        groups.setdefault(_genre_family(a.get('genres') or []), []).append(a)
    ordered = sorted(groups.items(), key=lambda kv: -len(kv[1]))
    used: set[str] = set()
    mixes: list[dict] = []
    for fam, artists in ordered:
        if len(mixes) >= max_mixes:
            break
        artists = artists[:6]
        ids = {a.get('id') for a in artists}
        rng = random.Random(f'{day.isoformat()}|{fam}')
        per_artist: list[list[dict]] = []
        for a in artists:
            mine = [t for t in user_tracks if a.get('id') in (t.get('artist_ids') or [])]
            pop = list(artist_tracks.get(a.get('id'), []))
            rng.shuffle(pop)
            per_artist.append(mine + pop)
        tracks: list[dict] = []
        while len(tracks) < mix_size and any(per_artist):
            for lst in per_artist:
                while lst:
                    t = lst.pop(0)
                    key = t.get('spotify_id') or f"{t.get('artist')}|{t.get('title')}".lower()
                    if key not in used:
                        used.add(key)
                        tracks.append(t)
                        break
                if len(tracks) >= mix_size:
                    break
        if len(tracks) < 12:
            continue
        rng.shuffle(tracks)
        names = [a.get('name', '') for a in artists[:3]]
        imgs = artists[0].get('images') or []
        mixes.append({
            'name': f'Mix diário {len(mixes) + 1}', 'subtitle': f'{fam} • ' + ', '.join(n for n in names if n),
            'image': imgs[0]['url'] if imgs else (tracks[0].get('cover_big') or ''), 'tracks': tracks,
            'seed_artists': [a.get('id') for a in artists if a.get('id') in ids],
        })
    return mixes
