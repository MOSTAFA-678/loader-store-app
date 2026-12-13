"""Activation-service and client coverage with temporary, independent keypairs."""
import datetime
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import license_server as remote
import licensing as lic
import server as app

ISSUER_SEED = os.urandom(32)
SESSION_SEED = os.urandom(32)
ISSUER_PUBLIC = lic.publickey(ISSUER_SEED).hex()
SESSION_PUBLIC = lic.publickey(SESSION_SEED).hex()
MID = 'AABB-CCDD-EEFF'
OTHER = 'FFFF-EEEE-DDDD'


def start_server(srv, add_cleanup):
    worker = threading.Thread(target=srv.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    def cleanup():
        srv.shutdown()
        srv.server_close()
        worker.join()
    worker.start()
    add_cleanup(cleanup)


class OnlineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = lic.make_key(ISSUER_SEED, 'صاحبي', MID)
        cls.service = remote.ActivationServer(('127.0.0.1', 0), ISSUER_PUBLIC, SESSION_SEED, per_ip=30)
        start_server(cls.service, cls.addClassCleanup)
        cls.url = 'http://127.0.0.1:{}'.format(cls.service.server_port)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.key_path = Path(temp.name) / 'license.key'
        self.client = self.new_client()

    def new_client(self, url=None):
        return lic.ActivationClient(url or self.url, SESSION_PUBLIC, self.key_path)

    def call(self, port, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
        try:
            conn.request(method, path, None if body is None else json.dumps(body),
                         {'Content-Type': 'application/json', **(headers or {})})
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read()), resp.getheader('Retry-After')
        finally:
            conn.close()

    def test_http_issuer_check_and_product(self):
        address = self.service.server_port
        def request(mid, key, **other):
            return self.call(address, 'POST', '/v1/activate', {'machine_id': mid, 'key': key, **other})
        code, data, _ = request(MID, self.key)
        self.assertEqual(code, 200)
        self.assertEqual(lic.check_session(data['token'], SESSION_PUBLIC, MID, self.key)['name'], 'صاحبي')
        self.assertEqual(request(OTHER, self.key)[0], 403)
        self.assertEqual(request(MID, lic.make_key(SESSION_SEED, 'x', MID))[0], 403)
        self.assertEqual(request(MID, lic.make_key(ISSUER_SEED, 'x', MID, '2000-01-01'))[0], 403)
        self.assertEqual(request(MID, self.key, product='other')[0], 400)
        self.assertEqual(request(MID, 'x' * lic.MAX_BODY)[0], 413)
        self.assertEqual(self.call(address, 'GET', '/healthz')[1], {'ok': True})

    def test_session_signature_and_bindings(self):
        now = int(time.time())
        token = lic.issue_session(SESSION_SEED, MID, self.key, {'name': 'x', 'expires': None}, now)
        check = lambda t, pk=SESSION_PUBLIC, mid=MID, key=self.key, when=now: lic.check_session(t, pk, mid, key, when)
        self.assertEqual(check(token)['session_until'], now + lic.TTL)
        self.assertIsNone(check(token, pk=ISSUER_PUBLIC))
        self.assertIsNone(check(token, mid=OTHER))
        self.assertIsNone(check(token, key='other'))
        self.assertIsNone(check(token, when=now + lic.TTL))
        tag, payload, sig = token.split('.')
        altered = json.loads(lic._unb64(payload)); altered['exp'] += 60
        self.assertIsNone(check('.'.join((tag, lic._b64(json.dumps(altered).encode()), sig))))
        altered = json.loads(lic._unb64(payload)); altered['p'] = 'other-product'
        data = json.dumps(altered).encode()
        self.assertIsNone(check('.'.join((tag, lic._b64(data), lic._b64(lic.sign(b'LSS1.' + data, SESSION_SEED))))))

    def test_session_cannot_extend_license_due_today(self):
        key = lic.make_key(ISSUER_SEED, 'x', MID, datetime.date.today().isoformat())
        result = self.client.activate(key, MID)
        due = datetime.datetime.combine(datetime.date.today()+datetime.timedelta(days=1), datetime.time.min).timestamp()
        self.assertEqual(result['session_until'], due)

    def test_legacy_migration_and_grace_without_unlimited_fallback(self):
        self.key_path.write_text(self.key, encoding='utf-8')
        result = self.client.status(MID)
        self.assertTrue(result['ok'])
        self.assertEqual(self.key_path.read_text(encoding='utf-8'), self.key)
        # A fresh client (simulating restart) can reuse the disk token, up to its signed deadline.
        client = self.new_client()
        with patch.object(client, '_exchange', return_value=(lic.bad(lic.UNAVAILABLE, 503), '')) as retry:
            with patch.object(lic.time, 'time', return_value=result['session_until']-lic.REFRESH_WINDOW-1):
                self.assertTrue(client.status(MID)['ok'])
                retry.assert_not_called()
            with patch.object(lic.time, 'time', return_value=result['session_until']-1800):
                self.assertTrue(client.status(MID)['grace'])
                self.assertTrue(client.status(MID)['grace'])
                retry.assert_called_once()
            with patch.object(lic.time, 'time', return_value=result['session_until']):
                self.assertEqual(client.status(MID)['reason'], lic.UNAVAILABLE)

    def test_outage_before_first_confirmation_never_accepts_legacy_license(self):
        self.key_path.write_text(self.key, encoding='utf-8')
        with patch.object(lic, 'build_opener') as opener:
            opener.return_value.open.side_effect = ConnectionRefusedError()
            result = self.client.status(MID)
        self.assertEqual((result['ok'], result['reason']), (False, lic.UNAVAILABLE))
        self.assertFalse(os.path.exists(self.client.state_path))

    def test_explicit_denial_clears_cached_token(self):
        status = self.client.activate(self.key, MID)
        with patch.object(lic.time, 'time', return_value=status['session_until']-1), patch.object(
                self.client, '_exchange', return_value=(lic.bad('denied'), '')):
            self.assertEqual(self.client.status(MID)['reason'], 'denied')
        self.assertEqual(json.loads(Path(self.client.state_path).read_text())['token'], '')

    def test_reject_insecure_non_local_url_and_incomplete_config(self):
        for url in ('', 'http://example.com', 'https://user:pw@example.com', 'https://example.com?secret=1'):
            self.assertEqual(lic.ActivationClient(url, SESSION_PUBLIC, self.key_path).status(MID)['reason'], lic.BAD_CONFIG)
        self.assertEqual(lic.ActivationClient(self.url, '', self.key_path).status(MID)['reason'], lic.BAD_CONFIG)

    def test_rate_limiting_does_not_trust_forwarded_headers(self):
        srv = remote.ActivationServer(('127.0.0.1', 0), ISSUER_PUBLIC, SESSION_SEED, per_ip=1, total=2)
        start_server(srv, self.addCleanup)
        with patch.object(remote.time, 'monotonic', return_value=150):
            def post(ip): return self.call(srv.server_port, 'POST', '/v1/activate', {}, {'X-Forwarded-For': ip})
            self.assertEqual(post('192.0.2.1')[0], 400)
            code, _, retry = post('192.0.2.2')
            self.assertEqual((code, retry), (429, '60'))
            self.assertTrue(srv.limiter.allow('192.0.2.3'))
            self.assertFalse(srv.limiter.allow('192.0.2.4'))
        with patch.object(remote.time, 'monotonic', return_value=240):
            self.assertTrue(srv.limiter.allow('192.0.2.4'))

    def test_store_api_with_online_activation(self):
        with patch.dict(os.environ, {'LS_ACTIVATION_URL': self.url, 'LS_SESSION_PUBLIC_KEY': SESSION_PUBLIC,
                                     'LS_LICENSE': 'off', 'LS_DEMO': '0'}), patch.object(
                app, 'DBP', str(self.key_path.parent/'loader.db')), patch.object(lic, 'machine_id', return_value=MID):
            app.init()
            with app.ThreadingHTTPServer(('127.0.0.1', 0), app.H) as srv:
                worker = threading.Thread(target=srv.serve_forever, daemon=True)
                worker.start()
                try:
                    port = srv.server_port
                    self.assertEqual(self.call(port, 'GET', '/api/products')[0], 402)
                    code, data, _ = self.call(port, 'POST', '/api/license', {'key': self.key})
                    self.assertEqual((code, data['ok'], data['machine_id']), (200, True, MID))
                    self.assertNotIn('token', data)
                    result = self.call(port, 'POST', '/api/login',
                                       {'email': 'admin@loader.com', 'pass': '123456', 'role': 'manager'})
                    self.assertEqual(result[0], 200)
                finally:
                    srv.shutdown()
                    worker.join()
