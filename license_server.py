#!/usr/bin/env python3
"""Loader Store activation service. Run behind an HTTPS reverse proxy."""
import argparse
import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import secrets
import threading
import time

import licensing as lic


class Limiter:
    """Fixed one-minute windows, bounded by the global request limit."""
    def __init__(self, per_ip=12, total=120):
        self.per_ip, self.total = per_ip, total
        self.lock = threading.Lock()
        self.window, self.count, self.ips = None, 0, {}

    def allow(self, ip):
        with self.lock:
            window = int(time.monotonic() // 60)
            if window != self.window:
                self.window, self.count, self.ips = window, 0, {}
            used = self.ips.get(ip, 0)
            if self.count >= self.total or used >= self.per_ip:
                return False
            self.count += 1
            self.ips[ip] = used + 1
            return True


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, *args):
        pass  # Do not log activation data, request paths or bearer tokens.

    def out(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        if status == 429:
            self.send_header('Retry-After', '60')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/healthz':
            return self.out(200, {'ok': True})
        self.out(404, {'error': 'غير موجود'})

    def do_POST(self):
        if self.path != '/v1/activate':
            return self.out(404, {'error': 'غير موجود'})
        if not self.server.limiter.allow(self.client_address[0]):
            return self.out(429, {'error': 'محاولات كتير. استنى دقيقة وجرّب تاني.'})
        lengths = self.headers.get_all('Content-Length') or []
        if self.headers.get('Transfer-Encoding') or len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,8}', lengths[0]):
            return self.out(400, {'error': lic.BAD_KEY})
        size = int(lengths[0])
        if size > lic.MAX_BODY:
            return self.out(413, {'error': lic.BAD_KEY})
        if self.headers.get_content_type() != 'application/json':
            return self.out(415, {'error': lic.BAD_KEY})
        try:
            body = json.loads(self.rfile.read(size))
        except (ValueError, OSError, RecursionError):
            return self.out(400, {'error': lic.BAD_KEY})
        if not isinstance(body, dict) or body.get('product', lic.PRODUCT) != lic.PRODUCT:
            return self.out(400, {'error': lic.BAD_KEY})
        mid = body.get('machine_id')
        key = lic.normalize_key(body.get('key'))
        if not isinstance(mid, str) or not re.fullmatch(r'[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}', mid) or not key:
            return self.out(400, {'error': lic.BAD_KEY})
        checked = lic.check_key(key, mid, datetime.date.today(), self.server.issuer_public_key)
        if not checked['ok']:
            return self.out(403, {'error': checked['reason']})
        try:
            token = lic.issue_session(self.server.seed, mid, key, checked)
        except (ValueError, OverflowError, OSError):
            return self.out(403, {'error': lic.BAD_KEY})
        self.out(200, {'token': token})


class ActivationServer(ThreadingHTTPServer):
    def __init__(self, address, issuer_public_key, seed, per_ip=12, total=120):
        lic.public_bytes(issuer_public_key)
        if len(seed) != 32 or lic.publickey(seed).hex() == issuer_public_key.lower():
            raise ValueError('Session and license issuer keys must be separate 32-byte keys')
        self.issuer_public_key, self.seed = issuer_public_key, seed
        self.limiter = Limiter(per_ip, total)
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(address, Handler)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument('--generate-secret', action='store_true', help='Print a new random signing seed. Save privately.')
    flags.add_argument('--print-public-key', action='store_true', help='Derive the client public key from the configured session seed.')
    args = parser.parse_args()
    if args.generate_secret:
        print(secrets.token_hex(32))
        return
    raw = os.environ.get('LS_SESSION_SIGNING_SECRET', '')
    if not re.fullmatch(r'[0-9a-fA-F]{64}', raw):
        parser.error('LS_SESSION_SIGNING_SECRET must contain exactly 64 hex digits')
    seed = bytes.fromhex(raw)
    if args.print_public_key:
        print(lic.publickey(seed).hex())
        return
    try:
        address = (os.environ.get('LS_ACTIVATION_HOST', '127.0.0.1'),
                   int(os.environ.get('LS_ACTIVATION_PORT', os.environ.get('PORT', '8765'))))
        issuer = os.environ.get('LS_LICENSE_PUBLIC_KEY', lic.PUBKEY)
        per_ip, total = (int(os.environ.get(n, d)) for n, d in
                         (('LS_ACTIVATION_PER_IP', '12'), ('LS_ACTIVATION_TOTAL', '120')))
        if not 0 < per_ip <= total <= 10000:
            raise ValueError('Rate limits must satisfy 0 < LS_ACTIVATION_PER_IP <= LS_ACTIVATION_TOTAL <= 10000')
        service = ActivationServer(address, issuer, seed, per_ip, total)
    except (ValueError, OverflowError, OSError) as exc:
        parser.error(str(exc))
    with service:
        print('Loader Store activation listening on {}:{}'.format(*service.server_address), flush=True)
        try:
            service.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
