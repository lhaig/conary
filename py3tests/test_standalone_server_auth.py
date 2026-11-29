"""Standalone repository server: HTTP basic auth and entitlement headers.

Unit tests call the real HttpRequests.getAuth and webauth functions on a
minimal fake request; the end-to-end tests start conary/server/server.py as a
subprocess on a scratch SQLite repository and drive it through the real
netclient.
"""
import base64
import http.client
import os
import socket
import subprocess
import sys
import time

import pytest

from conary import conarycfg
from conary.lib import sha1helper
from conary.repository import errors, netclient, transport
from conary import versions
from conary.server import server
from conary.web import webauth

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABEL = versions.Label('localhost@foo:bar')
SERVER_PY = os.path.join(ROOT, 'conary', 'server', 'server.py')


def b64(text):
    return base64.b64encode(sha1helper.toBytes(text)).decode('ascii')


class FakeConnection:
    def __init__(self, exc=None):
        self.exc = exc

    def getpeername(self):
        if self.exc is not None:
            raise self.exc
        return ('10.1.2.3', 4567)


class FakeRequest:
    """Just enough of HttpRequests for getAuth."""

    def __init__(self, headers, connExc=None):
        self.headers = headers
        self.connection = FakeConnection(connExc)
        self.errors = []

    def send_error(self, code, *args):
        self.errors.append(code)


def serverGetAuth(headers, **kw):
    req = FakeRequest(headers, **kw)
    return server.HttpRequests.getAuth(req), req.errors


class FakeWebReq:
    def __init__(self, headers):
        self.headers = headers
        self.remote_addr = '10.9.8.7'


# ---------------------------------------------------------------- unit tests

class TestServerGetAuth:
    def test_good_basic(self):
        tok, errs = serverGetAuth({'Authorization': 'Basic ' + b64('joe:pw')})
        assert errs == []
        assert tok == ['joe', 'pw', [], '10.1.2.3']
        assert all(isinstance(x, str) for x in tok[:2])

    def test_non_ascii_password_round_trip(self):
        pw = 'päss€'
        tok, errs = serverGetAuth({'Authorization': 'Basic ' + b64('joe:' + pw)})
        assert errs == []
        assert tok[:2] == ['joe', pw]

    def test_surrogateescaped_password_round_trip(self):
        pw = sha1helper.toStr(b'\xff\xfe')
        tok, errs = serverGetAuth({'Authorization': 'Basic ' + b64('joe:' + pw)})
        assert errs == []
        assert tok[1] == pw

    def test_no_header_is_anonymous(self):
        tok, errs = serverGetAuth({})
        assert errs == []
        assert tok == ['anonymous', 'anonymous', [], '10.1.2.3']

    @pytest.mark.parametrize('header', [
        'Basic',                        # no token: IndexError
        'Basic abc',                    # bad padding: binascii.Error
        'Basic ' + b64('nocolon'),      # no colon
        'Basic ' + b64('a:b:c'),        # two colons: Py2 rule gives 400
    ])
    def test_malformed_is_400(self, header):
        tok, errs = serverGetAuth({'Authorization': header})
        assert tok is None
        assert errs == [400]

    def test_entitlement_header(self):
        tok, errs = serverGetAuth({
            'X-Conary-Entitlement': 'cls ' + b64('key1') + ' * ' + b64('key2')})
        assert errs == []
        assert tok[2] == [('cls', 'key1'), (None, 'key2')]
        assert all(isinstance(k, str) for _, k in tok[2])

    @pytest.mark.parametrize('header', [
        'cls',                          # odd token count: IndexError
        'cls abc',                      # bad padding
    ])
    def test_malformed_entitlement_is_400(self, header):
        tok, errs = serverGetAuth({'X-Conary-Entitlement': header})
        assert tok is None
        assert errs == [400]

    def test_narrowed_except_lets_real_bugs_through(self):
        # a RuntimeError is not a decoding error and must not become a 400
        req = FakeRequest({}, connExc=RuntimeError('boom'))
        with pytest.raises(RuntimeError):
            server.HttpRequests.getAuth(req)
        assert req.errors == []

    def test_narrowed_decode_except(self, monkeypatch):
        def boom(data):
            raise RuntimeError('boom')
        monkeypatch.setattr(server.base64, 'b64decode', boom)
        req = FakeRequest({'Authorization': 'Basic ' + b64('a:b')})
        with pytest.raises(RuntimeError):
            server.HttpRequests.getAuth(req)
        assert req.errors == []

    def test_narrowed_entitlement_except(self, monkeypatch):
        def boom(header):
            raise RuntimeError('boom')
        monkeypatch.setattr(webauth, 'parseEntitlement', boom)
        req = FakeRequest({'X-Conary-Entitlement': 'x'})
        with pytest.raises(RuntimeError):
            server.HttpRequests.getAuth(req)
        assert req.errors == []


class TestWebauth:
    def test_good_basic(self):
        tok = webauth.getAuth(FakeWebReq(
            {'Authorization': 'Basic ' + b64('joe:pw')}))
        assert tok == ['joe', 'pw', [], '10.9.8.7']

    def test_password_with_colon_splits_once(self):
        tok = webauth.getAuth(FakeWebReq(
            {'Authorization': 'Basic ' + b64('joe:a:b')}))
        assert tok[:2] == ['joe', 'a:b']

    def test_no_password(self):
        tok = webauth.getAuth(FakeWebReq(
            {'Authorization': 'Basic ' + b64('joe')}))
        assert tok[:2] == ['joe', '']

    def test_non_ascii_password(self):
        tok = webauth.getAuth(FakeWebReq(
            {'Authorization': 'Basic ' + b64('joe:päss')}))
        assert tok[1] == 'päss'

    def test_anonymous(self):
        tok = webauth.getAuth(FakeWebReq({}))
        assert tok == ['anonymous', 'anonymous', [], '10.9.8.7']

    @pytest.mark.parametrize('header', [
        'Basic', 'Basic abc', 'Digest xyz'])
    def test_malformed_returns_none(self, header):
        assert webauth.getAuth(FakeWebReq({'Authorization': header})) is None

    def test_malformed_entitlement_returns_none(self):
        assert webauth.getAuth(FakeWebReq(
            {'X-Conary-Entitlement': 'cls abc'})) is None

    def test_entitlement_with_good_basic(self):
        tok = webauth.getAuth(FakeWebReq(
            {'Authorization': 'Basic ' + b64('joe:pw'),
             'X-Conary-Entitlement': '* ' + b64('k')}))
        assert tok[2] == [(None, 'k')]

    def test_narrowed_except(self, monkeypatch):
        def boom(header):
            raise RuntimeError('boom')
        monkeypatch.setattr(webauth, 'parseEntitlement', boom)
        with pytest.raises(RuntimeError):
            webauth.getAuth(FakeWebReq({}))

    def test_narrowed_decode_except(self, monkeypatch):
        def boom(data):
            raise RuntimeError('boom')
        monkeypatch.setattr(webauth.base64, 'b64decode', boom)
        with pytest.raises(RuntimeError):
            webauth.getAuth(FakeWebReq(
                {'Authorization': 'Basic ' + b64('a:b')}))


class TestParseEntitlement:
    @pytest.mark.parametrize('header,expected', [
        ('', []),
        ('cls ' + b64('key'), [('cls', 'key')]),
        ('* ' + b64('key'), [(None, 'key')]),
        ('a ' + b64('k1') + ' b ' + b64('k2'), [('a', 'k1'), ('b', 'k2')]),
        ('c ' + b64('kéy'), [('c', 'kéy')]),
    ])
    def test_parse(self, header, expected):
        got = webauth.parseEntitlement(header)
        assert got == expected
        assert all(isinstance(k, str) for _, k in got)

    @pytest.mark.parametrize('header,exc', [
        ('cls', IndexError),
        ('cls abc', ValueError),    # binascii.Error is a ValueError
    ])
    def test_malformed(self, header, exc):
        with pytest.raises(exc):
            webauth.parseEntitlement(header)


class TestTransportEntitlements:
    @pytest.mark.parametrize('ents,expected', [
        ([('cls', 'key')], 'cls ' + b64('key')),
        ([(None, 'key')], '* ' + b64('key')),
        ([(None, b'raw\xff')], '* ' + base64.b64encode(b'raw\xff').decode()),
        ([('a', 'k1'), (None, 'k2')], 'a %s * %s' % (b64('k1'), b64('k2'))),
        (None, None),
    ])
    def test_header(self, ents, expected):
        t = transport.Transport.__new__(transport.Transport)
        t.setEntitlements(ents)
        assert t.entitlement == expected
        if expected:
            assert "b'" not in t.entitlement

    def test_round_trip_through_server_parser(self):
        t = transport.Transport.__new__(transport.Transport)
        t.setEntitlements([('cls', 'kéy'), (None, 'two')])
        assert webauth.parseEntitlement(t.entitlement) == [
            ('cls', 'kéy'), (None, 'two')]


# ---------------------------------------------------------------- end to end

def freePort():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class RepoServer:
    def __init__(self, tmp_path):
        self.port = freePort()
        self.dir = tmp_path
        for d in ('repo', 'tmp'):
            os.makedirs(str(tmp_path / d))
        self.rc = str(tmp_path / 'serverrc')
        with open(self.rc, 'w') as f:
            f.write('port %d\nserverName localhost\n'
                    'repositoryDB sqlite %s/repo/sqldb\n'
                    'contentsDir %s/repo/contents\ntmpDir %s\n'
                    % (self.port, tmp_path, tmp_path, tmp_path / 'tmp'))
        self.env = dict(os.environ, PYTHONPATH=ROOT)
        self.proc = None
        self.log = open(str(tmp_path / 'server.log'), 'wb')

    def run(self, *args, **kw):
        return subprocess.run(
            [sys.executable, SERVER_PY, '--config-file', self.rc] + list(args),
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=60, **kw)

    def addUser(self, name, password, admin=False):
        args = ['--add-user', name] + (['--admin'] if admin else [])
        res = self.run(*args, input=(password + '\n').encode())
        assert res.returncode == 0, res.stdout

    def start(self):
        self.proc = subprocess.Popen(
            [sys.executable, SERVER_PY, '--config-file', self.rc],
            env=self.env, stdin=subprocess.DEVNULL,
            stdout=self.log, stderr=subprocess.STDOUT)
        deadline = time.time() + 60
        while time.time() < deadline:
            assert self.proc.poll() is None, 'server exited early'
            try:
                socket.create_connection(('127.0.0.1', self.port), 1).close()
                return
            except OSError:
                time.sleep(0.2)
        raise AssertionError('server did not answer')

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=30)
        if self.proc is not None:
            assert self.proc.poll() is not None
        self.log.close()

    def client(self, user=None, entitlement=None):
        cfg = conarycfg.ConaryConfiguration(False)
        cfg.configLine('repositoryMap localhost http://127.0.0.1:%d/conary/'
                       % self.port)
        if user:
            cfg.configLine('user localhost %s %s' % user)
        if entitlement:
            cfg.configLine('entitlement localhost %s' % entitlement)
        cfg.entitlementDirectory = str(self.dir / 'noentitlements')
        cfg.dbPath = str(self.dir / 'conarydb')
        return netclient.NetworkRepositoryClient(cfg)


@pytest.fixture
def repoServer(tmp_path):
    srv = RepoServer(tmp_path)
    try:
        srv.addUser('smoke', 'smokepw', admin=True)
        srv.start()
        yield srv
    finally:
        srv.stop()


class TestStandaloneServerEndToEnd:
    def test_anonymous_request_is_not_400(self, repoServer):
        repos = repoServer.client()
        # an anonymous POST reaches the repository: no roles, so permission
        # denied from the server, never a 400 transport error
        with pytest.raises(errors.InsufficientPermission):
            repos.troveNames(LABEL)

    def test_authenticated(self, repoServer):
        repos = repoServer.client(('smoke', 'smokepw'))
        assert repos.troveNames(LABEL) == []
        assert 'smoke' in repos.getRoles('localhost')

    def test_admin_call(self, repoServer):
        repos = repoServer.client(('smoke', 'smokepw'))
        repos.addRole('localhost', 'extra')
        repos.addRoleMember('localhost', 'extra', 'smoke')
        assert 'extra' in repos.getRoles('localhost')

    def test_wrong_password_is_auth_error(self, repoServer):
        repos = repoServer.client(('smoke', 'wrongpw'))
        with pytest.raises(errors.InsufficientPermission):
            repos.getRoles('localhost')

    def test_password_with_non_ascii(self, repoServer):
        repoServer.addUser('uni', 'päss€')
        repos = repoServer.client(('uni', 'päss€'))
        assert repos.troveNames(LABEL) == []

    def test_malformed_authorization_is_400(self, repoServer):
        for hdr in ('Basic', 'Basic abc', 'Basic ' + b64('nocolon')):
            conn = http.client.HTTPConnection('127.0.0.1', repoServer.port,
                                              timeout=30)
            try:
                conn.request('POST', '/conary/', body=b'<x/>',
                             headers={'Content-Type': 'text/xml',
                                      'Authorization': hdr})
                assert conn.getresponse().status == 400
            finally:
                conn.close()

    def test_entitlement_grants_access(self, repoServer):
        admin = repoServer.client(('smoke', 'smokepw'))
        admin.addRole('localhost', 'entrole')
        admin.addAcl('localhost', 'entrole', None, None)
        admin.addEntitlementClass('localhost', 'ec', 'entrole')
        admin.addEntitlementClassOwner('localhost', 'smoke', 'ec')
        admin.addEntitlementKeys('localhost', 'ec', ['sekrit-key'])

        # without the entitlement: no roles, refused
        with pytest.raises(errors.InsufficientPermission):
            repoServer.client().troveNames(LABEL)
        # wrong key: refused
        with pytest.raises(errors.InsufficientPermission):
            repoServer.client(entitlement='wrong-key').troveNames(
                LABEL)
        # right key, no user: the stored TEXT key matches
        ent = repoServer.client(entitlement='sekrit-key')
        assert ent.troveNames(LABEL) == []

    def assertNoServerTraceback(self, repoServer):
        # the server is single threaded: once this request has been answered
        # the previous handler has finished and logged anything it raised
        conn = http.client.HTTPConnection('127.0.0.1', repoServer.port,
                                          timeout=30)
        try:
            conn.request('POST', '/conary/', body=b'<x/>',
                         headers={'Content-Type': 'text/xml',
                                  'Authorization': 'Basic'})
            assert conn.getresponse().status == 400
        finally:
            conn.close()
        with open(str(repoServer.dir / 'server.log'), 'rb') as f:
            assert b'Traceback' not in f.read()

    def test_put_without_length_is_411(self, repoServer):
        conn = http.client.HTTPConnection('127.0.0.1', repoServer.port,
                                          timeout=30)
        try:
            conn.putrequest('PUT', '/conary/?abc')
            conn.endheaders()
            assert conn.getresponse().status == 411
        finally:
            conn.close()
        self.assertNoServerTraceback(repoServer)

    def test_put_with_slash_in_name_is_403(self, repoServer):
        conn = http.client.HTTPConnection('127.0.0.1', repoServer.port,
                                          timeout=30)
        try:
            conn.request('PUT', '/conary/?a/b', body=b'',
                         headers={'Content-Length': '0'})
            assert conn.getresponse().status == 403
        finally:
            conn.close()
        self.assertNoServerTraceback(repoServer)

    def test_put_then_get_changeset_round_trip(self, repoServer):
        # a staged upload file is written by do_PUT (bytes from rfile)
        tmp = str(repoServer.dir / 'tmp')
        open(os.path.join(tmp, 'up1-in'), 'wb').close()
        body = b'\x00\x01binary\xff' * 100
        conn = http.client.HTTPConnection('127.0.0.1', repoServer.port,
                                          timeout=30)
        try:
            conn.request('PUT', '/conary/?up1', body=body)
            assert conn.getresponse().status == 200
        finally:
            conn.close()
        with open(os.path.join(tmp, 'up1-in'), 'rb') as f:
            assert f.read() == body

    def test_put_chunked(self, repoServer):
        tmp = str(repoServer.dir / 'tmp')
        open(os.path.join(tmp, 'up2-in'), 'wb').close()
        conn = http.client.HTTPConnection('127.0.0.1', repoServer.port,
                                          timeout=30)
        try:
            conn.request('PUT', '/conary/?up2',
                         body=iter([b'abc' * 10, b'\xff' * 20]),
                         headers={'Transfer-Encoding': 'chunked'},
                         encode_chunked=True)
            assert conn.getresponse().status == 200
        finally:
            conn.close()
        with open(os.path.join(tmp, 'up2-in'), 'rb') as f:
            assert f.read() == b'abc' * 10 + b'\xff' * 20

    def test_get_changeset(self, repoServer):
        # a manifest-less staged file is served as bytes by ChangesetProducer
        tmp = str(repoServer.dir / 'tmp')
        data = b'\x00changeset\xff' * 500
        with open(os.path.join(tmp, 'dl1-out'), 'wb') as f:
            f.write(data)
        conn = http.client.HTTPConnection('127.0.0.1', repoServer.port,
                                          timeout=30)
        try:
            conn.request('GET', '/conary/changeset?dl1')
            resp = conn.getresponse()
            assert resp.status == 200
            assert resp.read() == data
        finally:
            conn.close()
