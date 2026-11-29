"""The rephelp.HTTPProxy squid harness starts and stops squid 7 cleanly."""
import http.server
import os
import socket
import threading
import urllib.error
import urllib.request

import pytest

from conary_test import rephelp

SQUID = '/usr/sbin/squid'

pytestmark = pytest.mark.skipif(not os.path.exists(SQUID),
        reason='squid is not installed')


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'hello via proxy'
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _squidProcs(marker):
    found = []
    for pid in os.listdir('/proc'):
        if not pid.isdigit():
            continue
        try:
            with open('/proc/%s/cmdline' % pid, 'rb') as f:
                cmd = f.read().replace(b'\0', b' ').decode('utf-8', 'replace')
        except OSError:
            continue
        if marker in cmd and 'pytest' not in cmd:
            found.append((pid, cmd))
    return found


@pytest.fixture
def origin():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


def _get(proxy, url):
    opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({'http': proxy}))
    try:
        with opener.open(url, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_squid_in_dev_container():
    # the skip above must not pass vacuously in the dev container
    if os.path.exists('/policy') or os.environ.get('CONARY_POLICY_PATH'):
        assert os.path.exists(SQUID)


def test_proxy_and_auth_proxy_roundtrip(tmp_path, origin):
    h = rephelp.HTTPProxy(str(tmp_path / 'proxy'))
    assert h.start()
    try:
        url = 'http://127.0.0.1:%d/x' % origin
        start = h.getAccessLogSize()
        status, body = _get('http://127.0.0.1:%d' % h.port, url)
        assert (status, body) == (200, b'hello via proxy')
        assert h.getAccessLogEntry(start)[5:7] == ['GET', url]

        authProxy = 'http://127.0.0.1:%d' % h.authPort
        assert _get(authProxy, url)[0] == 407
        status, body = _get('http://rpath:rpath@127.0.0.1:%d' % h.authPort,
                url)
        assert (status, body) == (200, b'hello via proxy')
    finally:
        h.stop()

    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(('127.0.0.1', h.port), timeout=2).close()
    # the topdir catches unlinkd and the auth helpers, not just squid
    assert _squidProcs(os.path.dirname(h.configFile)) == []
