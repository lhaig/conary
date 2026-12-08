"""Every outbound https connection the repository server or proxy makes
verifies the upstream against server-config trustedCerts (system store when
empty).

Each site gets a wrong-CA case (a second, independent CA, or no trustedCerts
with an emptied system store) that must fail with the exact verification
error, and a right-CA case that must succeed.  Sites covered:

  proxy.py ProxyCallFactory.createCaller      upstream XML-RPC transport
  proxy.py ChangesetFilter._cacheChangeSet    changeset URL fetch
  proxy.py ProxyRepositoryServer._saveFileContents
  proxy.py ProxyRepositoryServer.getFileContentsFromTrove
  server.py do_PUT                            upload forwarding (subprocess)
  wsgi_hooks.py putChangeset                  upload forwarding
  netauth.py externalPasswordURL / entitlementCheckURL
"""
import gzip
import http.client
import http.server
import os
import ssl
import threading

import pytest
import webob

from conary.lib import sha1helper
from conary.lib.http import connection
from conary.repository.netrepos import auth_tokens, netauth, netserver, proxy
from conary.server import wsgi_hooks
from testutils import sqlharness

import tlshelp
from test_https_transport import HttpsServer, freePort

SSLError = connection.SSLVerificationError


@pytest.fixture(scope='module')
def certs(tmp_path_factory):
    return tlshelp.buildCerts(tmp_path_factory.mktemp('certs'))


@pytest.fixture
def emptyStore(tmp_path, monkeypatch):
    monkeypatch.setenv('SSL_CERT_FILE', str(tmp_path / 'nope.pem'))
    monkeypatch.setenv('SSL_CERT_DIR', str(tmp_path / 'nodir'))


@pytest.fixture(params=['otherCa', 'noConfig'])
def wrongCa(request, certs, emptyStore):
    """trustedCerts values that must NOT verify a certs.good server."""
    return [str(certs.otherCa)] if request.param == 'otherCa' else []


class TlsUpstream:
    """A small https server (cert from the per-run CA) in a thread."""

    def __init__(self, cert, key, body=b'upstream-bytes', ctype='text/plain'):
        self.body = body
        self.ctype = ctype
        self.requests = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.requests.append(('GET', self.path, b''))
                self.send_response(200)
                self.send_header('Content-Type', outer.ctype)
                self.send_header('Content-Length', str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def do_PUT(self):
                n = int(self.headers.get('Content-Length', 0))
                outer.requests.append(('PUT', self.path, self.rfile.read(n)))
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.end_headers()

        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))
        self.port = freePort()
        self.httpd = http.server.ThreadingHTTPServer(
            ('127.0.0.1', self.port), Handler)
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket,
                                            server_side=True)
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)
        self.thread.start()

    def url(self, path='/x'):
        return 'https://127.0.0.1:%d%s' % (self.port, path)

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(10)


@pytest.fixture
def upstream(certs):
    srv = TlsUpstream(*certs.good)
    try:
        yield srv
    finally:
        srv.stop()


# The loopback upstreams these TLS tests talk to.  Tests about the allowlist
# itself (test_proxy_upstream_allowlist) build their own configs.
LOOPBACK_ALLOW = ('127.0.0.1:*', 'localhost:*')


def serverCfg(tmp_path, trusted=(), allow=LOOPBACK_ALLOW):
    cfg = netserver.ServerConfig()
    for a in allow:
        cfg.configLine('proxyAllowedUpstreams %s' % a)
    base = os.path.realpath(str(tmp_path))
    os.makedirs(base + '/tmp', exist_ok=True)
    cfg.configLine('serverName localhost')
    cfg.configLine('tmpDir %s/tmp' % base)
    cfg.configLine('proxyContentsDir %s/pcontents' % base)
    for t in trusted:
        cfg.configLine('trustedCerts %s' % t)
    return cfg


# ---------------------------------------------------------------- config

class TestConfigOption:
    def test_default_is_empty_and_documented(self):
        cfg = netserver.ServerConfig()
        assert list(cfg.trustedCerts) == []
        doc = cfg._options['trustedCerts'].doc
        assert 'CA certificates' in doc and 'system CA store' in doc

    def test_standalone_and_wsgi_configs_inherit_it(self):
        from conary.server import server
        assert list(server.ServerConfig().trustedCerts) == []
        assert list(wsgi_hooks.ConaryHandler(
            netserver.ServerConfig()).cfg.trustedCerts) == []

    def test_netserver_hands_it_to_authorization(self, tmp_path, certs):
        h = sqlharness.SqliteHarness()
        db = h.getDB('upauth')
        db.reset()
        try:
            cfg = serverCfg(tmp_path, [certs.ca])
            cfg.configLine('repositoryDB %s' % db.getDriver())
            cfg.configLine('contentsDir %s/contents' % tmp_path)
            srv = netserver.NetworkRepositoryServer(cfg, 'http://x/conary')
            try:
                assert [str(x) for x in srv.auth.userAuth.caCerts] \
                    == [str(certs.ca)]
                assert [str(x) for x in srv.auth.entitlementAuth.caCerts] \
                    == [str(certs.ca)]
            finally:
                srv.close()
        finally:
            h.cleanup()


# ------------------------------------------------- upstream XML-RPC transport

@pytest.fixture(scope='module')
def xmlrpcUpstream(certs, tmp_path_factory):
    srv = HttpsServer(tmp_path_factory.mktemp('xmlrpc'), *certs.good)
    try:
        yield srv
    finally:
        srv.stop()


def makeCaller(srv, trusted):
    cfg = netserver.ServerConfig()
    cfg.configLine('proxyAllowedUpstreams localhost:*')
    for t in trusted:
        cfg.configLine('trustedCerts %s' % t)
    rawUrl = 'https://localhost:%d/conary/' % srv.port
    return proxy.ProxyCallFactory.createCaller(
        'https', srv.port, rawUrl, None, auth_tokens.AuthToken('smoke', 'smokepw'), None, None,
        {}, cfg, 'localhost', None, True, 'https://proxy/conary', 'sysid')


class TestUpstreamXmlRpc:
    def test_wrong_ca(self, xmlrpcUpstream, wrongCa):
        caller = makeCaller(xmlrpcUpstream, wrongCa)
        with pytest.raises(SSLError, match='certificate verify failed'):
            caller.checkVersion(50)

    def test_right_ca(self, xmlrpcUpstream, certs):
        caller = makeCaller(xmlrpcUpstream, [certs.ca])
        assert caller.checkVersion(50)

    def test_system_store_when_unconfigured(self, xmlrpcUpstream, certs,
                                            emptyStore, monkeypatch):
        monkeypatch.setenv('SSL_CERT_FILE', str(certs.ca))
        assert makeCaller(xmlrpcUpstream, []).checkVersion(50)


# ----------------------------------------------- ConaryURLOpener fetch sites

class TestUrlOpenerSites:
    @pytest.fixture
    def prox(self, tmp_path, certs, wrongCa, request):
        return self.build(tmp_path, wrongCa)

    @staticmethod
    def build(tmp_path, trusted):
        cfg = serverCfg(tmp_path, trusted)
        prox = proxy.ProxyRepositoryServer(cfg, 'https://proxy/conary')
        prox._serverName = 'localhost'
        prox._baseUrlOverride = None
        prox._port, prox._protocol = 0, 'https'
        return prox

    def good(self, tmp_path, certs):
        return self.build(tmp_path, [certs.ca])

    def test_changeset_fetch_wrong_ca(self, prox, upstream):
        assert upstream.url().startswith('https://')
        with pytest.raises(SSLError, match='certificate verify failed'):
            prox._cacheChangeSet(upstream.url(), [], [], [], None)
        assert upstream.requests == []

    def test_changeset_fetch_right_ca(self, tmp_path, certs, upstream):
        self.good(tmp_path, certs)._cacheChangeSet(
            upstream.url(), [], [], [], None)
        assert [r[:2] for r in upstream.requests] == [('GET', '/x')]

    def test_file_contents_wrong_ca(self, prox, upstream):
        with pytest.raises(SSLError, match='certificate verify failed'):
            prox._saveFileContents([], upstream.url(), [], None)
        assert upstream.requests == []

    def test_file_contents_right_ca(self, tmp_path, certs):
        upstream = TlsUpstream(*certs.good, body=gzip.compress(b'contents'))
        try:
            self.fileContents(tmp_path, certs, upstream)
        finally:
            upstream.stop()

    def fileContents(self, tmp_path, certs, upstream):
        prox = self.good(tmp_path, certs)
        fileId = sha1helper.sha1String(b'file-contents')
        enc = prox.fromFileId(fileId)
        prox._saveFileContents([(enc, None)], upstream.url(),
                               [len(upstream.body)], None)
        assert [r[:2] for r in upstream.requests] == [('GET', '/x')]
        assert prox.contents.hasFile(sha1helper.sha1ToString(fileId) + '-c')

    class Caller:
        _lastProxy = None

        def __init__(self, url):
            self.url = url

        def getFileContentsFromTrove(self, *args):
            return self.url, ['%d' % len(b'upstream-bytes')]

    def test_contents_from_trove_wrong_ca(self, prox, upstream):
        with pytest.raises(SSLError, match='certificate verify failed'):
            prox.getFileContentsFromTrove(
                self.Caller(upstream.url()), None, 50, 'foo', None, None, [])
        assert upstream.requests == []

    def test_contents_from_trove_right_ca(self, tmp_path, certs, upstream):
        prox = self.good(tmp_path, certs)
        url, sizes = prox.getFileContentsFromTrove(
            self.Caller(upstream.url()), None, 50, 'foo', None, None, [])
        assert [r[:2] for r in upstream.requests] == [('GET', '/x')]
        assert sizes == [str(len(upstream.body))]


# ------------------------------------------------------- upload forwarding

class TestWsgiPutForwarding:
    def put(self, tmp_path, trusted, url):
        cfg = serverCfg(tmp_path, trusted)
        proxy.recordUploadUrl(cfg.tmpDir, url)
        handler = wsgi_hooks.ConaryHandler(cfg)
        handler.request = webob.Request.blank(
            url, method='PUT', body=b'changeset-bytes')
        handler.repositoryServer = None
        handler.proxyServer = proxy.ProxyRepositoryServer(
            cfg, 'https://proxy/conary')
        return handler.putChangeset()

    def test_wrong_ca(self, tmp_path, upstream, wrongCa):
        with pytest.raises(SSLError, match='certificate verify failed'):
            self.put(tmp_path, wrongCa, upstream.url('/up'))
        assert upstream.requests == []

    def test_right_ca(self, tmp_path, certs, upstream):
        resp = self.put(tmp_path, [certs.ca], upstream.url('/up'))
        assert resp.status.startswith('200')
        assert upstream.requests == [('PUT', '/up', b'changeset-bytes')]


class TestStandalonePutForwarding:
    """server.py do_PUT, driven through a real server.py subprocess."""

    def sendPut(self, front, certs, url):
        ctx = connection.makeClientContext([str(certs.ca)])
        conn = http.client.HTTPSConnection('localhost', front.port,
                                           context=ctx, timeout=30)
        try:
            conn.request('PUT', url, body=b'changeset-bytes')
            return conn.getresponse().status
        except (http.client.HTTPException, OSError):
            return None
        finally:
            conn.close()

    def front(self, certs, tmp_path_factory, name, trusted, record=None):
        extra = 'proxyContentsDir %s\nproxyAllowedUpstreams 127.0.0.1:*\n' % (
            tmp_path_factory.mktemp(name + 'pc'))
        for t in trusted:
            extra += 'trustedCerts %s\n' % t
        srv = HttpsServer(tmp_path_factory.mktemp(name), *certs.good,
                          extraConfig=extra, withUser=False)
        if record:
            # the proxy only forwards to upload URLs it handed out
            assert proxy.recordUploadUrl(str(srv.dir / 'tmp'), record)
        return srv

    @pytest.mark.parametrize('which', ['otherCa', 'noConfig'])
    def test_wrong_ca(self, certs, tmp_path_factory, upstream, emptyStore,
                      which):
        trusted = [certs.otherCa] if which == 'otherCa' else []
        front = self.front(certs, tmp_path_factory, 'putbad' + which,
                           trusted, record=upstream.url('/up'))
        try:
            status = self.sendPut(front, certs, upstream.url('/up'))
        finally:
            front.stop()
        assert status is None or status >= 400
        assert 'SSLVerificationError' in front.logText()
        assert upstream.requests == []

    def test_right_ca(self, certs, tmp_path_factory, upstream):
        front = self.front(certs, tmp_path_factory, 'putgood', [certs.ca],
                           record=upstream.url('/up'))
        try:
            status = self.sendPut(front, certs, upstream.url('/up'))
        finally:
            front.stop()
        assert status == 200
        assert '/up HTTP/1.1" 200' in front.logText()
        assert upstream.requests == [('PUT', '/up', b'changeset-bytes')]
        assert 'Traceback' not in front.logText()


# ------------------------------------------------------------------ netauth

AUTH_OK = b'<auth valid="true" />'
ENT_OK = (b'<entitlement><server>localhost</server><class>cls</class>'
          b'<key>thekey</key><timeout retry="True" val="5"/></entitlement>')


class FakeCursor:
    def execute(self, *a, **kw):
        return self

    def __iter__(self):
        return iter([(7, '')])


class TestNetauth:
    def user(self, url, trusted):
        return netauth.UserAuthorization(None, url, caCerts=trusted)

    def check(self, ua):
        return ua._checkPassword('u', b'salt', 'pw', 'pw')

    def test_password_wrong_ca(self, certs, wrongCa):
        up = TlsUpstream(*certs.good, body=AUTH_OK)
        try:
            assert self.check(self.user(up.url('/pw'), wrongCa)) is False
            assert up.requests == []
        finally:
            up.stop()

    def test_password_right_ca(self, certs):
        up = TlsUpstream(*certs.good, body=AUTH_OK)
        try:
            assert self.check(self.user(up.url('/pw'), [certs.ca])) is True
            assert up.requests
        finally:
            up.stop()

    def ent(self, url, trusted):
        ea = netauth.EntitlementAuthorization(url, caCerts=trusted)
        return ea.getAuthorizedRoles(FakeCursor(), 'localhost', None, 'cls',
                                     'thekey-%s' % id(ea))

    def test_entitlement_wrong_ca(self, certs, wrongCa):
        up = TlsUpstream(*certs.good, body=ENT_OK)
        try:
            assert self.ent(up.url('/ent'), wrongCa) == set()
            assert up.requests == []
        finally:
            up.stop()

    def test_entitlement_right_ca(self, certs):
        up = TlsUpstream(*certs.good, body=ENT_OK)
        try:
            assert list(self.ent(up.url('/ent'), [certs.ca])) == [7]
            assert up.requests
        finally:
            up.stop()
