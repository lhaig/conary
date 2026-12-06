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
import warnings

import pytest

from conary import conarycfg
from conary.lib.http import connection
from conary.repository import netclient
from conary.server import server

import tlshelp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_PY = os.path.join(ROOT, 'conary', 'server', 'server.py')


@pytest.fixture(scope='module')
def certs(tmp_path_factory):
    return tlshelp.buildCerts(tmp_path_factory.mktemp('certs'))


def freePort():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class HttpsServer:
    def __init__(self, tmp_path, cert, key, extraConfig='', withUser=True):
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
            f.write(extraConfig)
        if withUser:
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


def assertNoTrustedCertsWarning(caught):
    assert [str(w.message) for w in caught
            if 'trustedCerts' in str(w.message)] == []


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

    def test_no_trusted_certs_uses_system_store(self, certs, tmp_path,
                                                monkeypatch):
        monkeypatch.setenv('SSL_CERT_FILE', str(certs.ca))
        monkeypatch.setenv('SSL_CERT_DIR', str(tmp_path))
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            ctx = connection.makeClientContext([])
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True
        assert ctx.cert_store_stats()['x509_ca'] == 1

    def test_no_trusted_certs_empty_system_store(self, tmp_path, monkeypatch):
        monkeypatch.setenv('SSL_CERT_FILE', str(tmp_path / 'nope.pem'))
        monkeypatch.setenv('SSL_CERT_DIR', str(tmp_path / 'nodir'))
        ctx = connection.makeClientContext([])
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True
        assert ctx.cert_store_stats()['x509_ca'] == 0

    def test_trusted_certs_do_not_add_system_store(self, certs, monkeypatch):
        monkeypatch.setenv('SSL_CERT_FILE', str(certs.otherCa))
        ctx = connection.makeClientContext([certs.ca])
        assert ctx.cert_store_stats()['x509_ca'] == 1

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

    @pytest.fixture
    def emptyStore(self, tmp_path, monkeypatch):
        monkeypatch.setenv('SSL_CERT_FILE', str(tmp_path / 'nope.pem'))
        monkeypatch.setenv('SSL_CERT_DIR', str(tmp_path / 'nodir'))

    def test_no_trusted_certs_rejects_unknown_ca(self, goodServer,
                                                 emptyStore):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            with pytest.raises(connection.SSLVerificationError,
                               match='certificate verify failed'):
                checkVersion(goodServer.client())
        assertNoTrustedCertsWarning(caught)

    def test_no_trusted_certs_trusts_system_store(self, certs, goodServer,
                                                  emptyStore, monkeypatch):
        monkeypatch.setenv('SSL_CERT_FILE', str(certs.ca))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            assert checkVersion(goodServer.client())
        assertNoTrustedCertsWarning(caught)

    def test_no_trusted_certs_hostname_mismatch(self, certs, wrongHostServer,
                                                emptyStore, monkeypatch):
        monkeypatch.setenv('SSL_CERT_FILE', str(certs.ca))
        # the chain is trusted, so only the hostname check can fail
        with pytest.raises(connection.SSLVerificationError,
                           match='(?i)hostname mismatch'):
            checkVersion(wrongHostServer.client())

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
