"""A proxy contacts only the upstream hosts listed in proxyAllowedUpstreams.

Every outbound proxy path is covered: the XML-RPC caller (createCaller, via
callWrapper), the three changeset/file URL fetch sites, and the PUT forward
(WSGI putChangeset and standalone server.py do_PUT).  For each, a host that
is not listed is refused before any DNS lookup or connection, the client
gets a marshalled UpstreamNotAllowed naming host:port and the option, and
the server log holds no traceback.
"""
import http.client
import http.server
import socket
import threading
import types
import xmlrpc.client

import pytest
import webob

import conary.errors

from conary.lib import util
from conary.lib.http import http_error
from conary.repository import errors, netclient, xmlshims
from conary.repository.netrepos import auth_tokens, netserver, proxy
from conary.server import wsgi_hooks

import test_server_upstream_tls as tls
from test_https_transport import freePort
from test_proxy_put_relay import BODY, UP_PATH, FakeUpstream, Front

certs = tls.certs
serverCfg = tls.serverCfg

METADATA = 'http://169.254.169.254/latest/meta-data/'


class Listener:
    """Plain-http listener that counts every request it receives.

    GET serves `body`; POST answers an XML-RPC result of `result`; PUT is
    recorded.  `redirectTo` makes GET answer 302 instead.
    """

    def __init__(self, body=b'upstream-bytes', result=None, redirectTo=None):
        self.body = body
        self.result = result
        self.redirectTo = redirectTo
        self.requests = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def reply(self, data, ctype='text/plain', status=200):
                self.send_response(status)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.requests.append(('GET', self.path))
                if outer.redirectTo:
                    self.send_response(302)
                    self.send_header('Location', outer.redirectTo)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                self.reply(outer.body)

            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length', 0)))
                outer.requests.append(('POST', self.path))
                out = util.xmlrpcDump(((False, outer.result),),
                                      methodresponse=True)
                self.reply(out.encode('utf-8') if isinstance(out, str)
                           else out, 'text/xml')

            def do_PUT(self):
                n = int(self.headers.get('Content-Length', 0))
                outer.requests.append(('PUT', self.path, self.rfile.read(n)))
                self.reply(b'')

        self.port = freePort()
        self.httpd = http.server.ThreadingHTTPServer(
            ('127.0.0.1', self.port), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)
        self.thread.start()

    def url(self, path='/x'):
        return 'http://127.0.0.1:%d%s' % (self.port, path)

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(10)


@pytest.fixture
def listed():
    srv = Listener()
    try:
        yield srv
    finally:
        srv.stop()


@pytest.fixture
def other():
    """A listener the test controls on a port that is never listed."""
    srv = Listener()
    try:
        yield srv
    finally:
        srv.stop()


@pytest.fixture
def network(monkeypatch):
    """Record every DNS lookup and connection attempt."""
    calls = []
    realGai, realConnect = socket.getaddrinfo, socket.socket.connect
    realCc = socket.create_connection

    def gai(host, *a, **kw):
        calls.append(('getaddrinfo', host))
        return realGai(host, *a, **kw)

    def connect(self, addr):
        calls.append(('connect', addr))
        return realConnect(self, addr)

    def cc(addr, *a, **kw):
        calls.append(('create_connection', addr))
        return realCc(addr, *a, **kw)
    monkeypatch.setattr(socket, 'getaddrinfo', gai)
    monkeypatch.setattr(socket.socket, 'connect', connect)
    monkeypatch.setattr(socket, 'create_connection', cc)
    return calls


def allowOnly(srv):
    return ('127.0.0.1:%d' % srv.port,)


def build(tmp_path, allow):
    """A proxy whose config lists exactly `allow` (never the fixture
    wildcard)."""
    cfg = serverCfg(tmp_path, allow=allow)
    prox = proxy.ProxyRepositoryServer(cfg, 'http://proxy/conary')
    prox._serverName = 'localhost'
    prox._baseUrlOverride = None
    prox._port, prox._protocol = 0, 'http'
    return prox


def clientSees(response, version=73):
    """What netclient does with a response: wire round trip, then
    unmarshalException."""
    wire, headers = response.toWire(version)
    wire = xmlrpc.client.loads(
        xmlrpc.client.dumps((wire,), methodresponse=True))[0][0]
    back = xmlshims.ResponseArgs.fromWire(version, tuple(wire), headers)
    assert back.isException, back
    # unmarshalException raises for classes with demarshall, returns otherwise
    try:
        return netclient.unmarshalException(back.excName, back.excArgs,
                                            back.excKwargs)
    except errors.RepositoryError as err:
        return err


def call(prox, rawUrl, method, args=(), version=73):
    headers = {'X-Conary-Servername': 'localhost',
               'X-Conary-SystemId': 'sysid'}
    return prox.callWrapper(
        'http', 80, method, auth_tokens.AuthToken('u', 'p'),
        xmlshims.RequestArgs(version, tuple(args), {}),
        rawUrl=rawUrl, headers=headers, systemId='sysid')


def assertRefusal(exc, host, port):
    assert type(exc) is errors.UpstreamNotAllowed
    assert isinstance(exc, errors.ProxyError)
    msg = str(exc)
    assert '%s:%d' % (host, port) in msg
    assert 'proxyAllowedUpstreams' in msg
    assert 'Traceback' not in msg


# ------------------------------------------------------------- matching

class TestPatternMatching:
    @pytest.mark.parametrize('patterns,url,ok', [
        # exact host, default port only
        (['up.example'], 'http://up.example/conary/', True),
        (['up.example'], 'https://up.example/conary/', True),
        (['up.example'], 'http://up.example:8080/conary/', False),
        (['up.example'], 'https://up.example:80/conary/', False),
        (['up.example'], 'http://other.example/conary/', False),
        (['up.example'], 'http://evil-up.example/', False),
        (['up.example'], 'http://up.example.evil/', False),
        # explicit ports
        (['up.example:8080'], 'http://up.example:8080/x', True),
        (['up.example:8080'], 'http://up.example/x', False),
        (['up.example:8080'], 'http://up.example:8081/x', False),
        (['up.example:*'], 'http://up.example:1234/x', True),
        (['up.example:*'], 'https://up.example/x', True),
        (['up.example:*'], 'http://other.example:1234/x', False),
        # case and trailing dot
        (['UP.Example'], 'http://up.EXAMPLE/x', True),
        (['up.example'], 'http://up.example./x', True),
        (['up.example.'], 'http://up.example/x', True),
        # userinfo never decides the host
        (['up.example'], 'http://up.example@evil.example/x', False),
        (['evil.example'], 'http://up.example@evil.example/x', True),
        (['up.example'], 'http://evil.example@up.example/x', True),
        (['up.example'], 'http://up.example:pw@evil.example/x', False),
        (['up.example'], 'http://evil.example/@up.example/', False),
        (['up.example'], 'http://evil.example/?@up.example', False),
        (['up.example'], 'http://evil.example#@up.example', False),
        # leading-label glob
        (['*.example.com'], 'http://a.example.com/x', True),
        (['*.example.com'], 'http://a.b.example.com/x', True),
        (['*.example.com'], 'http://example.com/x', False),
        (['*.example.com'], 'http://evilexample.com/x', False),
        (['*.example.com'], 'http://a.example.com.evil/x', False),
        (['*.example.com:*'], 'http://a.example.com:99/x', True),
        # IP literals
        (['127.0.0.1:*'], 'http://127.0.0.1:99/x', True),
        (['127.0.0.1'], 'http://127.0.0.1:99/x', False),
        (['[::1]:8080'], 'http://[::1]:8080/x', True),
        (['[::1]:8080'], 'http://[0:0:0:0:0:0:0:1]:8080/x', True),
        (['[::1]'], 'http://[::1]/x', True),
        (['[::1]:*'], 'http://[::2]:5/x', False),
        (['127.0.0.1:*'], 'http://localhost:80/x', False),
        (['127.0.0.1:*'], 'http://2130706433:80/x', False),
        (['127.0.0.1:*'], 'http://127.1:80/x', False),
        # the metadata address
        (['up.example:*', '127.0.0.1:*'], METADATA, False),
        (['169.254.169.254'], METADATA, True),
        # empty and invalid lists refuse everything
        ([], 'http://up.example/x', False),
        ([], 'http://127.0.0.1:80/x', False),
        ([''], 'http://up.example/x', False),
        (['up.example:abc'], 'http://up.example/x', False),
        (['up.example:99999'], 'http://up.example:99999/x', False),
        (['a*b.example'], 'http://aXb.example/x', False),
        (['*example.com'], 'http://evilexample.com/x', False),
        # a glob is for DNS names, never IP addresses
        (['*.1:*'], 'http://10.0.0.1:80/x', False),
        (['*.254:*'], 'http://169.254.169.254/x', False),
        (['*.0.1:*'], 'http://127.0.0.1:8000/x', False),
        (['*.ff:*'], 'http://[fe80::ff]:80/x', False),
        (['*.example.com:*'], 'http://a.example.com:81/x', True),
        (['*.'], 'http://a./x', False),
        (['[::1'], 'http://[::1]/x', False),
        # '*' alone is allow-all (default ports), '*:*' any port
        (['*'], 'http://anything.example/x', True),
        (['*'], 'http://anything.example:81/x', False),
        (['*:*'], 'http://anything.example:81/x', True),
        # only http and https are ever contacted
        (['*:*'], 'file://localhost/etc/passwd', False),
        (['*:*'], 'file:///etc/passwd', False),
        (['*:*'], 'ftp://up.example/x', False),
        (['*:*'], 'gopher://up.example/x', False),
        (['*:*'], 'conary://up.example/x', False),
        (['*:*'], '//up.example/x', False),
        (['*:*'], '/conary/', False),
        (['*:*'], 'up.example/x', False),
        (['*:*'], '', False),
        (['*:*'], 'http:///x', False),
        (['*:*'], 'http://:80/x', False),
        (['*:*'], b'http://up.example/x', False),
        (['*:*'], None, False),
    ])
    def test_table(self, patterns, url, ok):
        assert proxy.isUpstreamAllowed(patterns, url) is ok

    def test_parsed_url_object_is_accepted(self):
        from conary.lib.http import request as req_mod
        u = req_mod.URL.parse('https://up.example/conary/')
        assert proxy.isUpstreamAllowed(['up.example'], u)
        assert proxy.checkUpstreamUrl(['up.example'], u) is u

    def test_check_returns_the_parsed_url_it_approved(self):
        u = proxy.checkUpstreamUrl(['up.example'], 'http://u:p@up.example/x')
        assert str(u.hostport.host) == 'up.example'

    def test_refusal_message(self):
        with pytest.raises(errors.UpstreamNotAllowed) as e:
            proxy.checkUpstreamUrl([], 'http://user:secret@up.example:81/x')
        assert 'up.example:81' in str(e.value)
        assert 'proxyAllowedUpstreams' in str(e.value)
        assert 'secret' not in str(e.value)

    @pytest.mark.parametrize('url,text', [
        ('file:///etc/passwd', 'file://'),
        ('ftp://h/x', 'ftp://'),
        ('', 'unusable'),
    ])
    def test_refusal_message_for_unusable_urls(self, url, text):
        with pytest.raises(errors.UpstreamNotAllowed, match=text):
            proxy.checkUpstreamUrl(['*:*'], url)

    def test_hostile_host_is_not_echoed(self):
        with pytest.raises(errors.UpstreamNotAllowed) as e:
            proxy.checkUpstreamUrl([], 'http://a<script>b/x')
        assert '<script>' not in str(e.value)


class TestOption:
    def test_default_is_empty_and_documented(self):
        cfg = netserver.ServerConfig()
        assert list(cfg.proxyAllowedUpstreams) == []
        doc = cfg._options['proxyAllowedUpstreams'].doc
        for word in ('host[:port]', 'default (empty)', 'refuses all',
                     'repositoryMap', '*.example.com', '"*" alone',
                     'no DNS'):
            assert word in doc

    def test_one_entry_per_line(self):
        cfg = netserver.ServerConfig()
        cfg.configLine('proxyAllowedUpstreams a.example')
        cfg.configLine('proxyAllowedUpstreams b.example:8080')
        assert list(cfg.proxyAllowedUpstreams) == ['a.example',
                                                   'b.example:8080']

    def test_standalone_and_wsgi_configs_inherit_it(self):
        from conary.server import server
        assert list(server.ServerConfig().proxyAllowedUpstreams) == []
        assert list(wsgi_hooks.ConaryHandler(
            netserver.ServerConfig()).cfg.proxyAllowedUpstreams) == []

    def test_error_class_is_marshallable(self):
        e = clientSees(xmlshims.ResponseArgs.newException(
            'UpstreamNotAllowed', ('msg host:1',)))
        assert type(e) is errors.UpstreamNotAllowed
        assert str(e) == 'msg host:1'

    def test_only_the_proxy_enforces(self):
        assert proxy.ProxyRepositoryServer.enforceUpstreamAllowList is True
        assert proxy.BaseProxy.enforceUpstreamAllowList is False
        assert proxy.ChangesetFilter.enforceUpstreamAllowList is False
        assert proxy.SimpleRepositoryFilter.enforceUpstreamAllowList is False


# ------------------------------------------------- XML-RPC caller (createCaller)

class TestXmlRpcCaller:
    PREPARE = ([], False)

    def prox(self, tmp_path, allow):
        return build(tmp_path, allow)

    def test_listed_upstream_works(self, tmp_path):
        up = FakeUpstream()
        try:
            resp, _ = call(self.prox(tmp_path, allowOnly(up)),
                           up.url('/conary/'), 'prepareChangeSet',
                           self.PREPARE)
            assert not resp.isException, resp
            assert [r[0] for r in up.requests] == ['POST']
        finally:
            up.stop()

    def test_unlisted_listener_refused_and_untouched(self, tmp_path, listed,
                                                     other, network):
        resp, _ = call(self.prox(tmp_path, allowOnly(listed)),
                       other.url('/conary/'), 'prepareChangeSet',
                       self.PREPARE)
        assertRefusal(clientSees(resp), '127.0.0.1', other.port)
        assert other.requests == [] and listed.requests == []
        assert network == []

    def test_metadata_address_refused_without_dns_or_connect(
            self, tmp_path, listed, network):
        resp, _ = call(self.prox(tmp_path, allowOnly(listed)),
                       METADATA, 'prepareChangeSet', self.PREPARE)
        assertRefusal(clientSees(resp), '169.254.169.254', 80)
        assert network == []

    def test_empty_option_refuses_everything(self, tmp_path, listed, network):
        resp, _ = call(self.prox(tmp_path, ()), listed.url('/conary/'),
                       'prepareChangeSet', self.PREPARE)
        assertRefusal(clientSees(resp), '127.0.0.1', listed.port)
        assert listed.requests == [] and network == []

    @pytest.mark.parametrize('rawUrl', [
        'file:///etc/passwd', 'ftp://127.0.0.1/x',
    ])
    def test_non_http_schemes_refused(self, tmp_path, rawUrl, network):
        resp, _ = call(self.prox(tmp_path, ('*:*',)), rawUrl,
                       'prepareChangeSet', self.PREPARE)
        assert type(clientSees(resp)) is errors.UpstreamNotAllowed
        assert network == []

    def test_userinfo_trick_refused(self, tmp_path, listed, other, network):
        # looks like the listed host, connects to `other`
        url = 'http://127.0.0.1:%d@127.0.0.1:%d/conary/' % (listed.port,
                                                            other.port)
        resp, _ = call(self.prox(tmp_path, allowOnly(listed)), url,
                       'prepareChangeSet', self.PREPARE)
        assertRefusal(clientSees(resp), '127.0.0.1', other.port)
        assert other.requests == [] and network == []

    def test_check_uses_the_url_after_the_https_rewrite(self, tmp_path,
                                                        network):
        # injected entitlements move a port-80 URL to https:443; the entry
        # must match what is really contacted
        cfg = netserver.ServerConfig()
        cfg.configLine('entitlement up.example sekrit')
        cfg.configLine('proxyAllowedUpstreams up.example:80')
        args = ('http', 80, 'http://up.example/conary/', None,
                auth_tokens.AuthToken('u', 'p'), None, None, {}, cfg,
                'up.example', None, False, 'http://x/', 'sysid')
        with pytest.raises(errors.UpstreamNotAllowed, match='up.example:443'):
            proxy.ProxyCallFactory.createCaller(*args)
        assert network == []
        cfg.configLine('proxyAllowedUpstreams up.example')
        caller = proxy.ProxyCallFactory.createCaller(*args)
        assert caller.url.scheme == 'https' and caller.url.hostport.port == 443

    def test_proxy_map_next_hop_is_not_checked(self, tmp_path, listed):
        # the allowlist applies to the target, not to the proxyMap next hop
        cfg = serverCfg(tmp_path, allow=allowOnly(listed))
        cfg.configLine('proxyMap * http://10.255.255.1:3128')
        prox = proxy.ProxyRepositoryServer(cfg, 'http://proxy/conary')
        caller = proxy.ProxyCallFactory.createCaller(
            'http', 80, listed.url('/conary/'), prox.proxyMap,
            auth_tokens.AuthToken('u', 'p'), None, None, {}, cfg,
            'localhost', None, False, 'http://x/', 'sysid')
        assert str(caller.url.hostport.host) == '127.0.0.1'

    def test_repository_map_hosts_are_not_implicitly_allowed(
            self, tmp_path, listed, other):
        cfg = serverCfg(tmp_path, allow=allowOnly(listed))
        cfg.configLine('repositoryMap localhost %s' % other.url('/conary/'))
        prox = proxy.ProxyRepositoryServer(cfg, 'http://proxy/conary')
        resp, _ = call(prox, 'http://localhost/conary/', 'prepareChangeSet',
                       self.PREPARE)
        assertRefusal(clientSees(resp), '127.0.0.1', other.port)
        assert other.requests == []


# ------------------------------------------------------------ fetch sites

class FileContentsCaller:
    _lastProxy = None

    def __init__(self, url, size=len(b'upstream-bytes')):
        self.url, self.size = url, size

    def getFileContentsFromTrove(self, *args):
        return self.url, ['%d' % self.size]


def csArgs():
    info = types.SimpleNamespace(rawSize=len(b'upstream-bytes'), version=1)
    return [(0, (b'job', None))], [info], [None]


class TestFetchSites:
    """The real proxy methods, called directly."""

    # (name, function(prox, url)) for each URL-fetching site
    @staticmethod
    def cacheChangeSet(prox, url):
        needed, infos, out = csArgs()
        prox._cacheChangeSet(url, needed, infos, out, None)

    @staticmethod
    def saveFileContents(prox, url):
        prox._saveFileContents([], url, [], None)

    @staticmethod
    def contentsFromTrove(prox, url):
        prox.getFileContentsFromTrove(FileContentsCaller(url), None, 50,
                                      'foo', None, None, [])

    SITES = [cacheChangeSet, saveFileContents, contentsFromTrove]
    siteIds = ['_cacheChangeSet', '_saveFileContents',
               'getFileContentsFromTrove']

    @pytest.fixture(params=SITES, ids=siteIds)
    def site(self, request):
        return request.param.__func__ if hasattr(
            request.param, '__func__') else request.param

    def test_listed_upstream_works(self, tmp_path, listed, site):
        prox = build(tmp_path, allowOnly(listed))
        site(prox, listed.url('/x'))
        assert listed.requests == [('GET', '/x')]

    def test_unlisted_listener_refused_and_untouched(
            self, tmp_path, listed, other, network, site):
        prox = build(tmp_path, allowOnly(listed))
        with pytest.raises(errors.UpstreamNotAllowed) as e:
            site(prox, other.url('/x'))
        assertRefusal(e.value, '127.0.0.1', other.port)
        assert other.requests == [] and listed.requests == []
        assert network == []

    def test_metadata_address_refused_without_dns_or_connect(
            self, tmp_path, listed, network, site):
        prox = build(tmp_path, allowOnly(listed))
        with pytest.raises(errors.UpstreamNotAllowed) as e:
            site(prox, METADATA + 'iam/security-credentials/')
        assertRefusal(e.value, '169.254.169.254', 80)
        assert network == []

    def test_empty_option_refuses_everything(self, tmp_path, listed, network,
                                             site):
        prox = build(tmp_path, ())
        with pytest.raises(errors.UpstreamNotAllowed):
            site(prox, listed.url('/x'))
        assert listed.requests == [] and network == []

    def test_file_urls_refused_and_not_read(self, tmp_path, network, site):
        victim = tmp_path / 'secret'
        victim.write_bytes(b'upstream-bytes')
        prox = build(tmp_path, ('*:*',))
        for url in ('file://localhost' + str(victim), 'file://' + str(victim)):
            with pytest.raises(errors.UpstreamNotAllowed, match='file://'):
                site(prox, url)
        # _cacheChangeSet unlinks what it reads from file://localhost/
        assert victim.read_bytes() == b'upstream-bytes'
        assert network == []

    def test_redirect_to_unlisted_host_is_not_followed(
            self, tmp_path, other, network, site):
        redirecting = Listener(redirectTo=other.url('/stolen'))
        try:
            prox = build(tmp_path, allowOnly(redirecting))
            # _cacheChangeSet rewraps the opener's ResponseError
            with pytest.raises((http_error.ResponseError,
                                conary.errors.RepositoryError),
                               match='302 Found'):
                site(prox, redirecting.url('/x'))
            assert redirecting.requests == [('GET', '/x')]
            assert other.requests == []
        finally:
            redirecting.stop()

    def test_proxy_map_next_hop_is_not_checked(self, tmp_path, other):
        # the target is unlisted; the (unreachable) next hop never matters
        cfg = serverCfg(tmp_path, allow=())
        cfg.configLine('proxyMap * http://10.255.255.1:3128')
        prox = proxy.ProxyRepositoryServer(cfg, 'http://proxy/conary')
        prox._serverName = 'localhost'
        with pytest.raises(errors.UpstreamNotAllowed):
            prox._saveFileContents([], other.url('/x'), [], None)

    def test_plain_repository_server_is_unaffected(self, tmp_path):
        # SimpleRepositoryFilter shares _cacheChangeSet and gets file://
        # URLs from its own netserver; it must not enforce the allowlist
        data = b'upstream-bytes'
        src = tmp_path / 'cs-out'
        src.write_bytes(data)
        plain = object.__new__(proxy.ChangesetFilter)
        plain.cfg = serverCfg(tmp_path, allow=())
        plain.proxyMap = None
        plain.caCerts = None
        plain.csCache = None
        plain._serverName = 'localhost'
        needed, infos, out = csArgs()
        plain._cacheChangeSet('file://localhost' + str(src), needed, infos,
                              out, None)
        assert open(out[0].path, 'rb').read() == data
        assert not src.exists()

    def test_getfilecontents_through_callwrapper(self, tmp_path, other,
                                                 network):
        # the upstream (listed) names an unlisted host as the contents URL
        up = Listener(result=[other.url('/c'), ['14']])
        try:
            prox = build(tmp_path, allowOnly(up))
            resp, _ = call(prox, up.url('/conary/'),
                           'getFileContentsFromTrove',
                           ('foo', 'v', 'f', []))
            assertRefusal(clientSees(resp), '127.0.0.1', other.port)
            assert other.requests == []
            assert [r[0] for r in up.requests] == ['POST']
        finally:
            up.stop()

    def test_getfilecontents_listed_through_callwrapper(self, tmp_path):
        other = Listener()
        up = Listener(result=[other.url('/c'), ['14']])
        try:
            prox = build(tmp_path, ('127.0.0.1:*',))
            resp, _ = call(prox, up.url('/conary/'),
                           'getFileContentsFromTrove',
                           ('foo', 'v', 'f', []))
            assert not resp.isException, resp
            assert other.requests == [('GET', '/c')]
        finally:
            up.stop()
            other.stop()


# --------------------------------------------------------------- WSGI PUT

class TestWsgiPut:
    def put(self, tmp_path, url, allow, record=True):
        cfg = serverCfg(tmp_path, allow=allow)
        if record:
            assert proxy.recordUploadUrl(cfg.tmpDir, url)
        handler = wsgi_hooks.ConaryHandler(cfg)
        handler.request = webob.Request.blank(url, method='PUT', body=BODY)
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

    def test_listed_recorded_url_forwarded(self, tmp_path, listed):
        resp = self.put(tmp_path, listed.url(UP_PATH), allowOnly(listed))
        assert resp.status.startswith('200')
        assert listed.requests == [('PUT', UP_PATH, BODY)]

    def test_unlisted_listener_refused_and_untouched(
            self, tmp_path, listed, other, network):
        # even a URL the proxy handed out is refused if its host is unlisted
        resp = self.put(tmp_path, other.url(UP_PATH), allowOnly(listed))
        assert resp.status.startswith('403')
        assert 'ERROR: ' in resp.text
        assert '127.0.0.1:%d' % other.port in resp.text
        assert 'proxyAllowedUpstreams' in resp.text
        assert other.requests == [] and network == []

    def test_metadata_address_refused_without_connect(
            self, tmp_path, listed, network, spy):
        resp = self.put(tmp_path, METADATA + '?x', allowOnly(listed))
        assert resp.status.startswith('403')
        assert '169.254.169.254:80' in resp.text
        assert spy == [] and network == []

    def test_empty_option_refuses_everything(self, tmp_path, listed, spy):
        resp = self.put(tmp_path, listed.url(UP_PATH), ())
        assert resp.status.startswith('403')
        assert spy == [] and listed.requests == []

    def test_record_check_still_applies_to_listed_host(self, tmp_path,
                                                       listed, spy):
        resp = self.put(tmp_path, listed.url('/admin/?x'), allowOnly(listed),
                        record=False)
        assert resp.status.startswith('403')
        assert 'Illegal changeset upload' in resp.text
        assert spy == [] and listed.requests == []

    def test_refused_before_the_body_is_read(self, tmp_path, listed, other,
                                             spy):
        cfg = serverCfg(tmp_path, allow=allowOnly(listed))
        proxy.recordUploadUrl(cfg.tmpDir, other.url(UP_PATH))
        handler = wsgi_hooks.ConaryHandler(cfg)

        class Body:
            def read(self, *a):
                raise AssertionError('body must not be read')
        handler.request = types.SimpleNamespace(
            url=other.url(UP_PATH), headers={}, body_file=Body())
        handler.repositoryServer = None
        handler.auth = auth_tokens.AuthToken()
        handler.proxyServer = proxy.ProxyRepositoryServer(
            cfg, 'http://proxy/conary')
        assert handler.putChangeset().status.startswith('403')


# ------------------------------------------------------- standalone server

def rpc(front, certs, upstreamUrl, method='prepareChangeSet',
        args=([], False)):
    body = util.xmlrpcDump((73, list(args), {}), methodname=method)
    body = body.encode('utf-8') if isinstance(body, str) else body
    conn = front.conn(certs)
    try:
        conn.request('POST', upstreamUrl, body=body,
                     headers={'Content-Type': 'text/xml',
                              'X-Conary-Servername': 'localhost',
                              'X-Conary-SystemId': 'sysid'})
        r = conn.getresponse()
        data = r.read()
        return r.status, data
    finally:
        conn.close()


def decode(data, version=73):
    (wire,), _ = xmlrpc.client.loads(data)
    return xmlshims.ResponseArgs.fromWire(version, tuple(wire), {})


class TestStandalone:
    @pytest.fixture
    def make(self, certs, tmp_path_factory, request):
        fronts = []

        def make(allow):
            f = Front(certs.good, tmp_path_factory,
                      'allow%d_%d' % (id(request), len(fronts)),
                      allow=allow)
            fronts.append(f)
            return f
        try:
            yield make
        finally:
            for f in fronts:
                f.stop()

    def test_listed_upstream_end_to_end(self, certs, make):
        up = FakeUpstream()
        try:
            front = make(allowOnly(up))
            status, data = rpc(front, certs, up.url('/conary/'))
            assert status == 200
            assert not decode(data).isException
            assert [r[0] for r in up.requests] == ['POST']
            assert 'Traceback' not in front.log()
        finally:
            up.stop()

    def test_xmlrpc_unlisted_refused_with_clear_error(
            self, certs, make, listed, other):
        front = make(allowOnly(listed))
        status, data = rpc(front, certs, other.url('/conary/'))
        assert status == 200
        resp = decode(data)
        assertRefusal(clientSees(resp), '127.0.0.1', other.port)
        assert other.requests == [] and listed.requests == []
        assert 'Traceback' not in front.log()

    def test_xmlrpc_metadata_address_refused_quickly(self, certs, make,
                                                     listed):
        front = make(allowOnly(listed))
        status, data = rpc(front, certs, METADATA)
        assert status == 200
        assertRefusal(clientSees(decode(data)), '169.254.169.254', 80)
        assert 'Traceback' not in front.log()

    def test_empty_option_refuses_everything(self, certs, make, listed):
        front = make(())
        status, data = rpc(front, certs, listed.url('/conary/'))
        assert status == 200
        assertRefusal(clientSees(decode(data)), '127.0.0.1', listed.port)
        assert listed.requests == []
        assert front.put(certs, listed.url(UP_PATH)) == 403
        assert listed.requests == []
        assert 'Traceback' not in front.log()

    def test_put_unlisted_refused_with_host_in_body(self, certs, make,
                                                    listed, other):
        front = make(allowOnly(listed))
        # a URL the proxy handed out, but to a host that is not listed
        assert proxy.recordUploadUrl(front.tmpDir, other.url(UP_PATH))
        conn = front.conn(certs)
        try:
            conn.request('PUT', other.url(UP_PATH), body=BODY)
            r = conn.getresponse()
            text = r.read().decode('utf-8')
            assert r.status == 403
        finally:
            conn.close()
        assert '127.0.0.1:%d' % other.port in text
        assert 'proxyAllowedUpstreams' in text
        assert other.requests == []
        assert 'Traceback' not in front.log()

    def test_put_metadata_address_refused(self, certs, make, listed):
        front = make(allowOnly(listed))
        assert proxy.recordUploadUrl(front.tmpDir, METADATA + '?x')
        assert front.put(certs, METADATA + '?x') == 403
        assert 'Traceback' not in front.log()

    def test_put_listed_upload_through_prepare(self, certs, make, listed):
        front = make(allowOnly(listed))
        assert proxy.recordUploadUrl(front.tmpDir, listed.url(UP_PATH))
        assert front.put(certs, listed.url(UP_PATH)) == 200
        assert listed.requests == [('PUT', UP_PATH, BODY)]
        assert 'Traceback' not in front.log()
