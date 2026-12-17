"""A proxy-only server forwards a PUT only to an upload URL it handed out.

Covers proxy.py (recording on prepareChangeSet, the allow check), the
WSGI putChangeset hook and the standalone server.py do_PUT.
"""
import base64
import http.client
import http.server
import io
import os
import threading
import types

import pytest
import webob

from conary.lib import util
from conary.lib.http import request as req_mod
from conary.repository import netclient
from conary.repository.netrepos import auth_tokens, proxy
from conary.server import wsgi_hooks

import test_server_upstream_tls as tls
from test_https_transport import HttpsServer, freePort

certs = tls.certs
serverCfg = tls.serverCfg

BODY = b'changeset-bytes'
UP_PATH = '/conary/?tmpabc123.ccs'


class FakeUpstream:
    """Plain-http upstream: XML-RPC prepareChangeSet answers with its own
    upload URL; PUTs are recorded."""

    def __init__(self, reply=None):
        self.requests = []
        self.putHeaders = []
        self.reply = reply
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get('Content-Length', 0))
                self.rfile.read(n)
                outer.requests.append(('POST', self.path, b''))
                url = outer.reply or outer.url(UP_PATH)
                out = util.xmlrpcDump(((False, [url, True]),),
                                      methodresponse=True)
                out = out.encode('utf-8') if isinstance(out, str) else out
                self.send_response(200)
                self.send_header('Content-Type', 'text/xml')
                self.send_header('Content-Length', str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def do_PUT(self):
                n = int(self.headers.get('Content-Length', 0))
                outer.requests.append(('PUT', self.path, self.rfile.read(n)))
                outer.putHeaders.append(dict(self.headers.items()))
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.end_headers()

        self.port = freePort()
        self.httpd = http.server.ThreadingHTTPServer(
            ('127.0.0.1', self.port), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)
        self.thread.start()

    def url(self, path='/x'):
        return 'http://127.0.0.1:%d%s' % (self.port, path)

    def puts(self):
        return [r for r in self.requests if r[0] == 'PUT']

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(10)


@pytest.fixture
def fake():
    srv = FakeUpstream()
    try:
        yield srv
    finally:
        srv.stop()


class FakeCaller:
    def __init__(self, rawUrl, reply):
        self.url = req_mod.URL.parse(rawUrl)
        self.reply = reply
        self.calls = []

    def prepareChangeSet(self, *args):
        self.calls.append(args)
        return self.reply


def makeProxy(tmp_path):
    # allow-all, so these tests exercise only the upload-URL record check
    cfg = serverCfg(tmp_path, allow=('*:*',))
    return proxy.ProxyRepositoryServer(cfg, 'http://proxy/conary'), cfg


# ------------------------------------------------------------- the helper

class TestNormalize:
    @pytest.mark.parametrize('a,b', [
        ('http://H.example/conary/?x.ccs', 'http://h.example:80/conary/?x.ccs'),
        ('https://h/conary/?x', 'https://h:443/conary/?x'),
        ('http://u:p@h/conary/?x', 'http://h/conary/?x#frag'),
    ])
    def test_equivalent(self, a, b):
        assert proxy.normalizeUploadUrl(a) is not None
        assert proxy.normalizeUploadUrl(a) == proxy.normalizeUploadUrl(b)

    @pytest.mark.parametrize('a,b', [
        ('http://h/conary/?x', 'https://h/conary/?x'),
        ('http://h/conary/?x', 'http://h:8080/conary/?x'),
        ('http://h/conary/?x', 'http://h/conary/?y'),
        ('http://h/conary/?x', 'http://h/other/?x'),
        ('http://h/conary/?x', 'http://h2/conary/?x'),
    ])
    def test_different(self, a, b):
        assert proxy.normalizeUploadUrl(a) != proxy.normalizeUploadUrl(b)

    @pytest.mark.parametrize('url', [
        'ftp://h/x', 'file:///etc/passwd', 'http:///x', '/conary/?x', '',
        'http://h:notaport/x', 'gopher://h/x', b'http://h/x', None,
    ])
    def test_unusable(self, url):
        assert proxy.normalizeUploadUrl(url) is None


class TestRecord:
    def test_roundtrip_and_equivalence(self, tmp_path):
        d = str(tmp_path)
        assert proxy.recordUploadUrl(d, 'http://H:80/conary/?a')
        assert proxy.isUploadUrlRecorded(d, 'http://h/conary/?a')
        assert not proxy.isUploadUrlRecorded(d, 'http://h/conary/?b')
        mode = os.stat(os.path.join(d, 'proxy-uploads')).st_mode & 0o777
        assert mode == 0o700

    def test_expired(self, tmp_path):
        d = str(tmp_path)
        proxy.recordUploadUrl(d, 'http://h/conary/?a', now=1000)
        assert proxy.isUploadUrlRecorded(d, 'http://h/conary/?a', now=1500)
        later = 1000 + proxy.UPLOAD_URL_TTL + 5
        assert not proxy.isUploadUrlRecorded(d, 'http://h/conary/?a', now=later)

    def test_expired_pruned_on_record(self, tmp_path):
        d = str(tmp_path)
        proxy.recordUploadUrl(d, 'http://h/conary/?old', now=1000)
        proxy.recordUploadUrl(d, 'http://h/conary/?new',
                              now=1000 + proxy.UPLOAD_URL_TTL + 5)
        assert len(os.listdir(os.path.join(d, 'proxy-uploads'))) == 1

    @pytest.mark.parametrize('url', ['ftp://h/x', 'file:///x', '/x'])
    def test_non_http_never_recorded(self, tmp_path, url):
        assert not proxy.recordUploadUrl(str(tmp_path), url)
        assert not proxy.isUploadUrlRecorded(str(tmp_path), url)

    def test_untrusted_directory_refused(self, tmp_path):
        d = tmp_path / 'proxy-uploads'
        d.mkdir(mode=0o755)
        os.chmod(str(d), 0o755)
        assert not proxy.recordUploadUrl(str(tmp_path), 'http://h/x')
        assert not proxy.isUploadUrlRecorded(str(tmp_path), 'http://h/x')


    def test_write_error_is_not_fatal(self, tmp_path, monkeypatch):
        url = 'http://up.example:8000/conary/?tmpX'

        def failOpen(*a, **k):
            raise OSError(28, 'No space left on device')
        monkeypatch.setattr(proxy.os, 'open', failOpen)
        assert proxy.recordUploadUrl(str(tmp_path), url) is False
        monkeypatch.undo()
        assert not proxy.isUploadUrlRecorded(str(tmp_path), url)


class TestPrepareChangeSet:
    @pytest.mark.parametrize('version,wrap', [
        (68, lambda u: u), (73, lambda u: [u, True]),
        (73, lambda u: (u, False)),
    ])
    def test_same_origin_recorded(self, tmp_path, version, wrap):
        prox, cfg = makeProxy(tmp_path)
        url = 'http://up.example/conary/?tmpa'
        reply = wrap(url)
        caller = FakeCaller('http://up.example/conary/', reply)
        assert prox.prepareChangeSet(caller, None, version, [], False) is reply
        assert caller.calls == [(version, [], False)]
        assert prox.isUploadUrlAllowed('http://up.example:80/conary/?tmpa')

    @pytest.mark.parametrize('version,wrap', [
        (68, lambda u: u), (73, lambda u: [u, True]),
    ])
    @pytest.mark.parametrize('evil', [
        'http://169.254.169.254/latest/meta-data/?x',
        'http://up.example:8080/conary/?x',
        'https://up.example/conary/?x',
        'ftp://up.example/conary/?x',
    ])
    def test_cross_origin_not_recorded(self, tmp_path, version, wrap, evil):
        prox, cfg = makeProxy(tmp_path)
        reply = wrap(evil)
        caller = FakeCaller('http://up.example/conary/', reply)
        assert prox.prepareChangeSet(caller, None, version, [], False) is reply
        assert not prox.isUploadUrlAllowed(evil)

    def test_no_caller_url_not_recorded(self, tmp_path):
        prox, cfg = makeProxy(tmp_path)
        caller = FakeCaller('http://up.example/conary/', 'http://up.example/x')
        caller.url = None
        prox.prepareChangeSet(caller, None, 68, [], False)
        assert not prox.isUploadUrlAllowed('http://up.example/x')

    def test_reached_through_callwrapper_hook(self):
        # callWrapper dispatches to a same-named method on the proxy
        assert hasattr(proxy.ProxyRepositoryServer, 'prepareChangeSet')
        assert not hasattr(proxy.SimpleRepositoryFilter, 'prepareChangeSet')


# ------------------------------------------------------------------- WSGI

class TestWsgiPutRelay:
    def put(self, tmp_path, url, record=(), spy=None):
        cfg = serverCfg(tmp_path)
        for r in record:
            assert proxy.recordUploadUrl(cfg.tmpDir, r)
        handler = wsgi_hooks.ConaryHandler(cfg)
        if url.partition(':')[0] in ('http', 'https'):
            handler.request = webob.Request.blank(url, method='PUT',
                                                  body=BODY)
        else:
            # webob cannot build such a request; the hook only reads .url
            handler.request = types.SimpleNamespace(
                url=url, headers={}, body_file=io.BytesIO(BODY))
        handler.repositoryServer = None
        handler.auth = auth_tokens.AuthToken()
        handler.proxyServer = proxy.ProxyRepositoryServer(
            cfg, 'http://proxy/conary')
        return handler.putChangeset()

    @pytest.fixture
    def spy(self, monkeypatch):
        calls = []

        def boom(*a, **kw):
            calls.append(a)
            raise AssertionError('httpPutFile must not be called')
        monkeypatch.setattr(netclient, 'httpPutFile', boom)
        return calls

    def test_arbitrary_listener_refused(self, tmp_path, fake):
        resp = self.put(tmp_path, fake.url('/x'))
        assert resp.status.startswith('403')
        assert fake.requests == []

    @pytest.mark.parametrize('url', [
        'http://169.254.169.254/latest/meta-data/?x',
        'http://[fd00:ec2::254]/latest/meta-data/?x',
        'ftp://127.0.0.1/x', 'file:///etc/passwd', 'gopher://h/x',
    ])
    def test_refused_without_connecting(self, tmp_path, spy, url):
        resp = self.put(tmp_path, url)
        assert resp.status.startswith('403')
        assert spy == []

    def test_upstream_host_non_upload_path(self, tmp_path, fake, spy):
        resp = self.put(tmp_path, fake.url('/admin/?x'),
                        record=[fake.url(UP_PATH)])
        assert resp.status.startswith('403')
        assert spy == []
        assert fake.requests == []

    def test_non_http_scheme_is_never_recordable(self, tmp_path, spy):
        assert not proxy.recordUploadUrl(str(tmp_path), 'ftp://h/x')
        resp = self.put(tmp_path, 'ftp://h/x')
        assert resp.status.startswith('403')

    def test_recorded_url_forwarded(self, tmp_path, fake):
        resp = self.put(tmp_path, fake.url(UP_PATH),
                        record=[fake.url(UP_PATH)])
        assert resp.status.startswith('200')
        assert fake.puts() == [('PUT', UP_PATH, BODY)]


# -------------------------------------------------------------- standalone

class Front:
    """A real server.py (proxy mode) subprocess."""

    def __init__(self, cert, tmp_path_factory, name, extra='',
                 allow=('127.0.0.1:*',)):
        pc = tmp_path_factory.mktemp(name + 'pc')
        allowLines = ''.join('proxyAllowedUpstreams %s\n' % a for a in allow)
        self.server = HttpsServer(
            tmp_path_factory.mktemp(name), *cert,
            extraConfig='proxyContentsDir %s\n%s%s' % (pc, allowLines, extra),
            withUser=False)
        self.tmpDir = str(self.server.dir / 'tmp')

    def conn(self, certs):
        ctx = tls.connection.makeClientContext([str(certs.ca)])
        return http.client.HTTPSConnection('localhost', self.server.port,
                                           context=ctx, timeout=30)

    def put(self, certs, url, headers=None):
        conn = self.conn(certs)
        try:
            conn.request('PUT', url, body=BODY, headers=headers or {})
            r = conn.getresponse()
            r.read()
            return r.status
        finally:
            conn.close()

    def prepare(self, certs, upstreamUrl):
        body = util.xmlrpcDump((73, [[], False], {}),
                               methodname='prepareChangeSet')
        body = body.encode('utf-8') if isinstance(body, str) else body
        conn = self.conn(certs)
        try:
            conn.request('POST', upstreamUrl, body=body,
                         headers={'Content-Type': 'text/xml',
                                  'X-Conary-Servername': 'localhost',
                                  'X-Conary-SystemId': 'sysid'})
            r = conn.getresponse()
            r.read()
            return r.status
        finally:
            conn.close()

    def stop(self):
        self.server.stop()

    def log(self):
        return self.server.logText()


class TestStandalonePutRelay:
    @pytest.fixture
    def front(self, certs, tmp_path_factory, request):
        f = Front(certs.good, tmp_path_factory, 'relay%d' % id(request))
        try:
            yield f
        finally:
            f.stop()

    def test_arbitrary_listener_refused(self, certs, front, fake):
        assert front.put(certs, fake.url('/x')) == 403
        assert fake.requests == []
        assert 'Traceback' not in front.log()

    @pytest.mark.parametrize('url', [
        'http://169.254.169.254/latest/meta-data/?x',
        'ftp://127.0.0.1/x', 'file:///etc/passwd',
    ])
    def test_refused_no_forwarding(self, certs, front, url):
        assert front.put(certs, url) == 403
        assert 'Traceback' not in front.log()

    def test_upstream_host_non_upload_path(self, certs, front, fake):
        assert front.prepare(certs, fake.url('/conary/')) == 200
        assert front.put(certs, fake.url('/admin/?x')) == 403
        assert fake.puts() == []
        assert 'Traceback' not in front.log()

    def test_legitimate_upload_through_prepare(self, certs, front, fake):
        # before the prepareChangeSet exchange the URL is refused
        assert front.put(certs, fake.url(UP_PATH)) == 403
        assert front.prepare(certs, fake.url('/conary/')) == 200
        assert front.put(certs, fake.url(UP_PATH)) == 200
        assert fake.puts() == [('PUT', UP_PATH, BODY)]
        assert 'Traceback' not in front.log()

    def test_cross_origin_reply_not_honoured(self, certs, front, fake):
        fake.reply = 'http://169.254.169.254/latest/meta-data/?x'
        assert front.prepare(certs, fake.url('/conary/')) == 200
        assert front.put(certs, fake.reply) == 403
        assert 'Traceback' not in front.log()

    def relayedHeaders(self, certs, front, fake, headers):
        assert front.prepare(certs, fake.url('/conary/')) == 200
        assert front.put(certs, fake.url(UP_PATH), headers) == 200
        assert fake.puts() == [('PUT', UP_PATH, BODY)]
        return {k.lower(): v for k, v in fake.putHeaders[0].items()}

    # a hosted repository picks the repository of an upload by these headers
    # (the WSGI hook relays the same two); without them the PUT is a 404
    @pytest.mark.parametrize('name,value', [
        ('X-Conary-Servername', 'localhost'),
        # entitlement class, then the base64 key (the front parses it)
        ('X-Conary-Entitlement',
         'localhost ' + base64.b64encode(b'ent-abc123').decode()),
    ])
    def test_repository_header_is_relayed(self, certs, front, fake, name,
                                          value):
        got = self.relayedHeaders(certs, front, fake, {name: value})
        assert got.get(name.lower()) == value

    def test_other_client_headers_are_not_relayed(self, certs, front, fake):
        got = self.relayedHeaders(certs, front, fake, {
            'X-Conary-Servername': 'localhost',
            'X-Unrelated': 'client-only',
            'Cookie': 'session=client-only',
        })
        assert got.get('x-conary-servername') == 'localhost'
        assert 'x-unrelated' not in got
        assert 'cookie' not in got
        assert 'client-only' not in ' '.join(got.values())
