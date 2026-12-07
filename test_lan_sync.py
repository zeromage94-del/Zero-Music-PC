"""Testes do servidor de sincronização Wi-Fi LAN (PC <-> Android)."""
from __future__ import annotations

import json
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lan_sync import DISCOVERY_PROBE_TOKEN, LanSyncServer
from library_sync import build_sync_payload
import socket


class LanSyncServerTests(unittest.TestCase):
    def test_get_post_roundtrip_and_rejects_bad_token(self):
        received: list[dict] = []

        def export_fn():
            return (
                [{'title': 'Around the World', 'artist': 'Daft Punk', 'isrc': 'GBDUW0000059'}],
                [{'name': 'Eletronica', 'tracks': [{'title': 'One More Time', 'artist': 'Daft Punk'}]}],
            )

        def import_fn(bundle: dict) -> dict:
            received.append(bundle)
            return {'added': len(bundle.get('favorites') or [])}

        srv = LanSyncServer(export_fn, import_fn, bind_host='127.0.0.1', port=0, token='654321', discovery_port=0)
        url = srv.start()
        try:
            # Descoberta UDP na rede local responde com a URL e token corretos
            disc_port = srv._disc_sock.getsockname()[1]
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as cli:
                cli.settimeout(2.0)
                cli.sendto(DISCOVERY_PROBE_TOKEN, ('127.0.0.1', disc_port))
                raw_reply, _ = cli.recvfrom(1024)
            disc = json.loads(raw_reply.decode('utf-8'))
            self.assertEqual(disc['app'], 'ZeroMusicSync')
            self.assertEqual(disc['url'], url)
            self.assertEqual(disc['token'], '654321')
            # Token inválido -> 403
            bad_url = url.replace('654321', '000000')
            with self.assertRaises(HTTPError) as ctx:
                urlopen(bad_url, timeout=5)
            self.assertEqual(ctx.exception.code, 403)

            # GET válido -> retorna ZeroMusicSync v1
            with urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            self.assertEqual(data['app'], 'ZeroMusicSync')
            self.assertEqual(data['favorites'][0]['title'], 'Around the World')
            self.assertEqual(len(data['playlists']), 1)

            # POST válido -> entrega ao consumidor
            incoming = build_sync_payload([{'title': 'Digital Love', 'artist': 'Daft Punk'}], source='android')
            req = Request(
                url,
                data=json.dumps(incoming).encode('utf-8'),
                headers={'Content-Type': 'application/json'},
                method='POST',
            )
            with urlopen(req, timeout=5) as resp:
                res = json.loads(resp.read().decode('utf-8'))
            self.assertTrue(res['ok'])
            self.assertEqual(res['added'], 1)
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]['favorites'][0]['title'], 'Digital Love')
        finally:
            srv.stop()


if __name__ == '__main__':
    unittest.main()
