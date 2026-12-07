"""Servidor HTTP local leve (Wi-Fi LAN) para sincronizar favoritos e playlists com o Zero Player Android.

Protocolo aberto ZeroMusicSync v1:
- GET  /sync?token=<6-digitos>  -> exporta favoritos e playlists do PC (zero credenciais)
- POST /sync?token=<6-digitos>  -> recebe pacote do Android e faz mesclagem não destrutiva
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
import socket
import threading
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from library_sync import build_sync_payload, parse_portable_library


DISCOVERY_UDP_PORT = 47821
DISCOVERY_PROBE_TOKEN = b'ZERO_SYNC_DISCOVER'


def detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('8.8.8.8', 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith('127.'):
                return ip
    except OSError:
        pass
    return '127.0.0.1'


class LanSyncServer:
    def __init__(
        self,
        export_provider: Callable[[], tuple[list[dict[str, Any]], list[dict[str, Any]]]],
        import_consumer: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        bind_host: str = '0.0.0.0',
        port: int = 0,
        token: str | None = None,
        enable_discovery: bool = True,
        discovery_port: int = DISCOVERY_UDP_PORT,
    ) -> None:
        self._export_provider = export_provider
        self._import_consumer = import_consumer
        self.bind_host = bind_host
        self.token = str(token or f'{secrets.randbelow(900000) + 100000}')
        self.sync_events = 0
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port = port
        self._enable_discovery = enable_discovery
        self._discovery_port = discovery_port
        self._disc_stop = threading.Event()
        self._disc_sock: socket.socket | None = None
        self._disc_thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        if self._httpd is not None:
            return int(self._httpd.server_address[1])
        return self._port

    @property
    def url(self) -> str:
        host = '127.0.0.1' if self.bind_host == '127.0.0.1' else detect_lan_ip()
        return f'http://{host}:{self.port}/sync?token={self.token}'

    def start(self) -> str:
        if self._httpd is not None:
            return self.url
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, code: int, obj: dict[str, Any]) -> None:
                body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _is_authorized(self) -> bool:
                parsed = urlparse(self.path)
                if parsed.path != '/sync':
                    return False
                q = parse_qs(parsed.query)
                given = (q.get('token') or [''])[0].strip()
                return bool(given) and secrets.compare_digest(given, parent.token)

            def do_GET(self) -> None:
                if not self._is_authorized():
                    self._send_json(403, {'ok': False, 'error': 'Token inválido ou ausente'})
                    return
                try:
                    favs, pls = parent._export_provider()
                    payload = build_sync_payload(favs, pls, source='pc')
                    parent.sync_events += 1
                    self._send_json(200, payload)
                except Exception as exc:
                    self._send_json(500, {'ok': False, 'error': str(exc)})

            def do_POST(self) -> None:
                if not self._is_authorized():
                    self._send_json(403, {'ok': False, 'error': 'Token inválido ou ausente'})
                    return
                try:
                    length = int(self.headers.get('Content-Length') or 0)
                    if length <= 0 or length > 10 * 1024 * 1024:
                        self._send_json(400, {'ok': False, 'error': 'Payload inválido ou muito grande'})
                        return
                    raw = self.rfile.read(length).decode('utf-8', errors='replace')
                    bundle = parse_portable_library(raw)
                    res = parent._import_consumer(bundle) or {}
                    parent.sync_events += 1
                    self._send_json(200, {'ok': True, **res})
                except ValueError as exc:
                    self._send_json(400, {'ok': False, 'error': str(exc)})
                except Exception as exc:
                    self._send_json(500, {'ok': False, 'error': str(exc)})

        self._httpd = ThreadingHTTPServer((self.bind_host, self._port), Handler)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, name='ZeroLanSync', daemon=True)
        self._thread.start()
        if self._enable_discovery:
            self._start_discovery_responder()
        return self.url

    def _start_discovery_responder(self) -> None:
        self._disc_stop.clear()
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.bind_host, self._discovery_port))
            sock.settimeout(0.5)
            self._disc_sock = sock
        except OSError:
            self._disc_sock = None
            return

        def loop() -> None:
            while not self._disc_stop.is_set() and self._disc_sock is not None:
                try:
                    data, addr = self._disc_sock.recvfrom(512)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if DISCOVERY_PROBE_TOKEN not in data:
                    continue
                reply = json.dumps({
                    'app': 'ZeroMusicSync',
                    'version': 1,
                    'host': '127.0.0.1' if self.bind_host == '127.0.0.1' else detect_lan_ip(),
                    'port': self.port,
                    'token': self.token,
                    'url': self.url,
                    'deviceName': socket.gethostname(),
                }, ensure_ascii=False).encode('utf-8')
                try:
                    self._disc_sock.sendto(reply, addr)
                except OSError:
                    pass

        self._disc_thread = threading.Thread(target=loop, name='ZeroLanSyncDiscover', daemon=True)
        self._disc_thread.start()

    def stop(self) -> None:
        self._disc_stop.set()
        if self._disc_sock is not None:
            try:
                self._disc_sock.close()
            except OSError:
                pass
            self._disc_sock = None
        if self._disc_thread is not None:
            self._disc_thread.join(timeout=1.5)
            self._disc_thread = None
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
