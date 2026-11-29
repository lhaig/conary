"""HTTPS transport: the stdlib ssl module replaces M2Crypto.

Certificates are generated at test time with the openssl command (a test CA,
a second independent CA, a localhost server certificate and a certificate for
another host).  The end-to-end tests start the real standalone server.py with
useSSL as a subprocess and call it through the real netclient.
"""
import os
import socket
import ssl
import subprocess
import sys
import time

import pytest

from conary import conarycfg
from conary.lib.http import connection
from conary.repository import netclient
from conary.server import server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_PY = os.path.join(ROOT, 'conary', 'server', 'server.py')


def openssl(*args, **kw):
    # a missing openssl is a failure, not a skip
    res = subprocess.run(('openssl',) + args, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=120, **kw)
    assert res.returncode == 0, res.stdout
    return res.stdout


def makeCA(d, name, cn):
    key, crt = str(d / (name + '.key')), str(d / (name + '.pem'))
    openssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-sha256',
            '-days', '30', '-keyout', key, '-out', crt,
            '-subj', '/O=%s' % cn,
            '-addext', 'basicConstraints=critical,CA:TRUE',
            '-addext', 'keyUsage=critical,keyCertSign,cRLSign',
            '-addext', 'subjectKeyIdentifier=hash',
            '-addext', 'authorityKeyIdentifier=keyid:always')
    return crt, key


def makeCert(d, name, host, caCrt, caKey):
    key, csr, crt = [str(d / (name + x)) for x in ('.key', '.csr', '.crt')]
    ext = str(d / (name + '.ext'))
    openssl('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', key,
            '-out', csr, '-subj', '/O=Test/CN=%s' % host)
    with open(ext, 'w') as f:
        f.write('basicConstraints=CA:FALSE\nsubjectAltName=DNS:%s\n'
                'subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n'
                % host)
    openssl('x509', '-req', '-in', csr, '-CA', caCrt, '-CAkey', caKey,
            '-CAcreateserial', '-sha256', '-days', '30', '-extfile', ext,
            '-out', crt)
    return crt, key


class Certs:
    pass


@pytest.fixture(scope='module')
def certs(tmp_path_factory):
    d = tmp_path_factory.mktemp('certs')
    c = Certs()
    c.dir = d
    c.ca, caKey = makeCA(d, 'ca1', 'Test CA One')
    c.otherCa, _ = makeCA(d, 'ca2', 'Test CA Two')
    c.good = makeCert(d, 'good', 'localhost', c.ca, caKey)
    c.wrongHost = makeCert(d, 'other', 'otherhost.invalid', c.ca, caKey)
    # hashed directory, as capath requires; and a glob-able pair of files
    c.hashed = d / 'hashed'
    c.hashed.mkdir()
    with open(c.ca, 'rb') as f:
        (c.hashed / 'ca1.pem').write_bytes(f.read())
    openssl('rehash', str(c.hashed))
    c.globDir = d / 'globs'
    c.globDir.mkdir()
    (c.globDir / 'ca-a.pem').write_bytes(open(c.otherCa, 'rb').read())
    (c.globDir / 'ca-b.pem').write_bytes(open(c.ca, 'rb').read())
    return c


def freePort():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class HttpsServer:
    def __init__(self, tmp_path, cert, key):
        self.port = freePort()
        self.dir = tmp_path
        for d in ('repo', 'tmp'):
            os.makedirs(str(tmp_path / d))
        self.rc = str(tmp_path / 'serverrc')
        with open(self.rc, 'w') as f:
            f.write('port %d\nserverName localhost\nuseSSL True\n'
                    'sslCert %s\nsslKey %s\n'
                    'repositoryDB sqlite %s/repo/sqldb\n'
                    'contentsDir %s/repo/contents\ntmpDir %s\n'
                    % (self.port, cert, key, tmp_path, tmp_path,
                       tmp_path / 'tmp'))
        self.addUser()
        self.logPath = str(tmp_path / 'server.log')
        self.log = open(self.logPath, 'wb')
        self.proc = subprocess.Popen(
            [sys.executable, SERVER_PY, '--config-file', self.rc],
            env=dict(os.environ, PYTHONPATH=ROOT), stdin=subprocess.DEVNULL,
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

    def addUser(self):
        res = subprocess.run(
            [sys.executable, SERVER_PY, '--config-file', self.rc,
             '--add-user', 'smoke', '--admin'], input=b'smokepw\n',
            env=dict(os.environ, PYTHONPATH=ROOT), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=60)
        assert res.returncode == 0, res.stdout

    def stop(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=30)
        self.log.close()

    def logText(self):
        with open(self.logPath, 'rb') as f:
            return f.read().decode('utf-8', 'replace')

    def client(self, trusted=(), host='localhost'):
        cfg = conarycfg.ConaryConfiguration(False)
        cfg.configLine('repositoryMap localhost https://%s:%d/conary/'
                       % (host, self.port))
        cfg.configLine('user localhost smoke smokepw')
        cfg.trustedCerts = [str(x) for x in trusted]
        cfg.connectAttempts = 1
        cfg.entitlementDirectory = str(self.dir / 'noentitlements')
        cfg.dbPath = str(self.dir / 'conarydb')
        return netclient.NetworkRepositoryClient(cfg)


def checkVersion(client):
    return client.c['localhost'].checkVersion()


@pytest.fixture(scope='module')
def goodServer(certs, tmp_path_factory):
    srv = HttpsServer(tmp_path_factory.mktemp('good'), *certs.good)
    try:
        yield srv
    finally:
        srv.stop()
    assert 'Traceback' not in srv.logText()


@pytest.fixture(scope='module')
def wrongHostServer(certs, tmp_path_factory):
    srv = HttpsServer(tmp_path_factory.mktemp('wronghost'), *certs.wrongHost)
    try:
        yield srv
    finally:
        srv.stop()


class TestMakeClientContext:
    def test_verified_mode(self, certs):
        ctx = connection.makeClientContext([certs.ca])
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True
        assert ctx.cert_store_stats()['x509_ca'] == 1

    def test_unverified_mode_warns(self):
        with pytest.warns(UserWarning, match='trustedCerts'):
            ctx = connection.makeClientContext([])
        assert ctx.verify_mode == ssl.CERT_NONE
        assert ctx.check_hostname is False

    def test_missing_path_is_not_fatal_but_still_verifies(self, tmp_path):
        ctx = connection.makeClientContext([str(tmp_path / 'nope.pem')])
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True
        assert ctx.cert_store_stats()['x509_ca'] == 0

    def test_glob_loads_every_match(self, certs):
        ctx = connection.makeClientContext([str(certs.globDir / 'ca-*.pem')])
        assert ctx.cert_store_stats()['x509_ca'] == 2

    def test_verification_error_is_not_an_oserror(self):
        assert not issubclass(connection.SSLVerificationError, OSError)

    def test_no_m2crypto(self):
        import conary.lib.http.connection as c
        assert not hasattr(c, 'SSL')
        assert not hasattr(server, 'SSL')


class TestHttpsEndToEnd:
    @pytest.mark.parametrize('form', ['file', 'dir', 'glob'])
    def test_verified_connection(self, certs, goodServer, form):
        trusted = {'file': [certs.ca],
                   'dir': [certs.hashed],
                   'glob': [certs.globDir / 'ca-*.pem']}[form]
        assert checkVersion(goodServer.client(trusted))

    def test_wrong_ca(self, certs, goodServer):
        with pytest.raises(connection.SSLVerificationError):
            checkVersion(goodServer.client([certs.otherCa]))

    def test_wrong_host(self, certs, wrongHostServer):
        with pytest.raises(connection.SSLVerificationError):
            checkVersion(wrongHostServer.client([certs.ca]))

    def test_unverified_without_trusted_certs(self, goodServer):
        with pytest.warns(UserWarning, match='trustedCerts'):
            assert checkVersion(goodServer.client())

    def test_connection_reuse_and_second_request(self, certs, goodServer):
        client = goodServer.client([certs.ca])
        assert checkVersion(client)
        assert checkVersion(client)

    def test_plain_http_client_is_dropped_cleanly(self, goodServer):
        s = socket.create_connection(('127.0.0.1', goodServer.port), 5)
        s.sendall(b'GET /conary/ HTTP/1.0\r\n\r\n')
        s.close()
        # the server survives and keeps answering
        assert goodServer.proc.poll() is None
        s = socket.create_connection(('127.0.0.1', goodServer.port), 5)
        s.close()
        assert goodServer.proc.poll() is None
