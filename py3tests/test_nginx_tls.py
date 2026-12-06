"""Hosted repository behind real nginx (TLS) and real gunicorn.

nginx terminates TLS on a free 127.0.0.1 port using a per-run test CA and is
configured from the shipped extra/repos files (nginx-globals, nginx-includes
and the nginx-site.conf template).  It proxies to gunicorn (127.0.0.1 only)
serving conary.server.wsgi_dispatcher.  The vhost repository is provisioned
the way a deployment is: an empty database, `server.py --add-user admin
--admin` with the password on stdin, and no anonymous user.  The database is
PostgreSQL when CONARY_TEST_DB=postgresql and sqlite otherwise.

Verification is never disabled: clients trust the test CA through
trustedCerts, and the tests that connect without trustedCerts pin the
default of verifying against the system CA store (SSL_CERT_FILE/SSL_CERT_DIR).
"""
import copy
import http.client
import os
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import time
import warnings

import pytest

if shutil.which('nginx') is None:
    pytest.skip('nginx is not installed', allow_module_level=True)
if shutil.which('openssl') is None:
    pytest.skip('openssl is not installed', allow_module_level=True)

import tlshelp  # noqa: E402
from test_wsgi_gunicorn import Gunicorn, freePort  # noqa: E402

from conary import conarycfg, conaryclient, versions  # noqa: E402
from conary.lib.http import connection  # noqa: E402
from conary.repository import errors, filecontainer, transport  # noqa: E402
from conary_test import rephelp  # noqa: E402
from testutils import sqlharness  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, 'testharness')
REPOS = os.path.join(ROOT, 'extra', 'repos')
# The URL host.  A literal address, not 'localhost': the client resolves a
# name and tries only its first address (::1 here), while nginx listens on
# 127.0.0.1.  The vhost file, nginx server_name and certificate SAN match it.
HOST = '127.0.0.1'
REPO = 'localhost'      # the repository (server) name in labels
LABEL = versions.Label('localhost@rpl:linux')


class Nginx:
    """One real, unprivileged nginx built from the extra/repos files."""

    def __init__(self, base, upstreamPort, cert, key):
        self.dir = os.path.join(base, 'nginx')
        os.makedirs(self.dir)
        self.port = freePort()
        self.httpPort = freePort()
        self.errorLog = os.path.join(self.dir, 'error.log')
        self.accessLog = os.path.join(self.dir, 'access.log')
        self.conf = os.path.join(self.dir, 'nginx.conf')
        self.proc = None
        with open(os.path.join(REPOS, 'nginx-site.conf')) as f:
            site = f.read()
        for token, value in (
                ('@LISTEN@', '127.0.0.1:%d' % self.port),
                ('@HTTP_LISTEN@', '127.0.0.1:%d' % self.httpPort),
                ('@SERVER_NAME@', HOST),
                ('@CERT@', cert), ('@KEY@', key),
                ('@INCLUDES@', REPOS),
                ('@UPSTREAM@', str(upstreamPort)),
                ('@ACCESS_LOG@', self.accessLog)):
            assert token in site, token
            site = site.replace(token, value)
        assert not re.search(r'@[A-Z_]+@', site), 'unrendered token'
        sitePath = os.path.join(self.dir, 'site.conf')
        with open(sitePath, 'w') as f:
            f.write(site)
        temps = ''.join(
            '    %s_temp_path %s/%s;\n' % (kind, self.dir, kind)
            for kind in ('client_body', 'proxy', 'fastcgi', 'uwsgi', 'scgi'))
        # no `user` directive: the test runs unprivileged
        with open(self.conf, 'w') as f:
            f.write('worker_processes 1;\n'
                    'pid %s/nginx.pid;\n'
                    'error_log %s notice;\n'
                    'events { worker_connections 64; }\n'
                    'http {\n'
                    '    include %s/nginx-globals;\n'
                    '    access_log off;\n'
                    '%s'
                    '    include %s;\n'
                    '}\n' % (self.dir, self.errorLog, REPOS, temps, sitePath))

    def argv(self, *extra):
        return (['nginx', '-p', self.dir, '-c', self.conf, '-e', self.errorLog]
                + list(extra))

    def start(self):
        res = subprocess.run(self.argv('-t'), stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             timeout=60)
        assert res.returncode == 0, res.stdout
        self.proc = subprocess.Popen(
            self.argv('-g', 'daemon off;'), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
            start_new_session=True)
        deadline = time.time() + 30
        while time.time() < deadline:
            assert self.proc.poll() is None, \
                'nginx exited early: ' + self.log()
            try:
                socket.create_connection(
                    ('127.0.0.1', self.port), 1).close()
                return self
            except OSError:
                time.sleep(0.1)
        raise AssertionError('nginx did not answer: ' + self.log())

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                break
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                continue
            break
        proc.wait(timeout=30)
        try:        # workers that outlived the master
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def log(self):
        try:
            with open(self.errorLog, errors='replace') as f:
                return f.read()
        except OSError:
            return ''

    def assertClean(self):
        log = self.log()
        assert log, 'nginx error log is empty: the check proves nothing'
        for bad in ('[emerg]', '[crit]', '[alert]', 'Traceback'):
            assert bad not in log, log


def listeners(port):
    """Local addresses of every LISTEN socket on `port`, from /proc/net."""
    found = []
    for name in ('tcp', 'tcp6'):
        with open('/proc/net/' + name) as f:
            next(f)
            for line in f:
                fields = line.split()
                addr, p = fields[1].rsplit(':', 1)
                if fields[3] == '0A' and int(p, 16) == port:
                    found.append((name, addr))
    return found


@pytest.fixture(scope='module')
def tlsCerts(tmp_path_factory):
    return tlshelp.buildCerts(tmp_path_factory.mktemp('nginxcerts'))


class NginxTlsTest(rephelp.RepositoryHelper):

    @pytest.fixture(autouse=True)
    def _certs(self, tlsCerts):
        self.certs = tlsCerts

    def setUp(self):
        rephelp.RepositoryHelper.setUp(self)
        self.gunicorn = self.nginx = self.db = None
        try:
            self.harness = sqlharness.start()
            # an empty database: no schema, so no harness test/anonymous user
            self.db = self.harness.getDB('nginx_tls')
            base = os.path.realpath(self.tmpDir)
            vhostDir = os.path.join(base, 'vhosts')
            os.makedirs(vhostDir)
            os.makedirs(os.path.join(base, 'repotmp'))
            self.vhost = os.path.join(vhostDir, HOST)
            with open(self.vhost, 'w') as f:
                f.write('serverName %s\n'
                        'repositoryDB %s\n'
                        'contentsDir %s\n'
                        'tmpDir %s\n' % (
                            REPO, self.db.getDriver(),
                            os.path.join(base, 'contents'),
                            os.path.join(base, 'repotmp')))
            self.password = secrets.token_urlsafe(18)
            self.addAdmin(base)
            self.gunicorn = Gunicorn(base, vhostDir).start()
            self.nginx = Nginx(base, self.gunicorn.port,
                               *self.certs.good).start()
        except BaseException:
            self.tearDown()
            raise

    def addAdmin(self, base):
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            [ROOT, HARNESS] + [p for p in sys.path if p])
        res = subprocess.run(
            [sys.executable, '-m', 'conary.server.server',
             '--config-file', self.vhost, '--add-user', 'admin', '--admin'],
            input=(self.password + '\n').encode(), env=env, cwd=base,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        assert res.returncode == 0, res.stdout

    def tearDown(self):
        # nginx and gunicorn first: open connections block DROP DATABASE
        for srv in (self.nginx, self.gunicorn):
            if srv is not None:
                srv.stop()
        rephelp.RepositoryHelper.tearDown(self)

    def assertLogsClean(self):
        self.nginx.assertClean()
        self.gunicorn.assertClean()

    def url(self):
        return 'https://%s:%d/conary/' % (HOST, self.nginx.port)

    def newClient(self, user='admin', password=None, trusted=None):
        cfg = copy.copy(self.cfg)
        cfg.repositoryMap = conarycfg.RepoMap()
        cfg.repositoryMap['localhost'] = self.url()
        cfg.user = conarycfg.UserInformation()
        if user is not None:
            cfg.user.addServerGlob(
                'localhost', user,
                self.password if password is None else password)
        cfg.trustedCerts = [self.certs.ca] if trusted is None else trusted
        cfg.connectAttempts = 1
        client = conaryclient.ConaryClient(cfg).getRepos()
        # never prompt: a wrong or missing credential must fail, not read a
        # password from the terminal (ServerCache.__getPassword returns
        # (None, None) without a prompter)
        client.c.pwPrompt = None
        return client

    def leaves(self, client, name):
        return client.getTroveLeavesByLabel({name: {LABEL: None}}).get(
            name, {})

    def commit(self, client, name='foo:runtime', content='tls-bytes\n'):
        t, cs = self.Component(name, '1.0', fileContents=[('/f', content)],
                               repos=client)
        client.commitChangeSet(cs)
        return t

    def forwardedClient(self, **headers):
        client = self.newClient()
        client.c[REPO]._transport.addExtraHeaders(headers)
        return client

    # provisioning -------------------------------------------------------

    def testOnlyAdminProvisioned(self):
        conn = self.db.connect()
        cu = conn.cursor()
        cu.execute('SELECT userName FROM Users')
        assert sorted(r[0] for r in cu.fetchall()) == ['admin']
        cu.execute('SELECT userGroup FROM UserGroups')
        assert sorted(r[0] for r in cu.fetchall()) == ['admin']
        assert self.db.getDriver().startswith(
            os.environ.get('CONARY_TEST_DB', 'sqlite') or 'sqlite')
        self.assertLogsClean()

    # TLS ----------------------------------------------------------------

    def testCommitAndReadBackOverHttps(self):
        # trustedCerts must reach every connection: the changeset upload (PUT)
        # and download go through their own openers and must verify against
        # trustedCerts too
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            self.readBack()
        assert [str(w.message) for w in caught
                if 'trustedCerts' in str(w.message)] == []

    def readBack(self):
        client = self.newClient()
        t = self.commit(client)
        assert list(self.leaves(client, 'foo:runtime')) == [t.getVersion()]
        out = client.createChangeSet(
            [('foo:runtime', (None, None),
              (t.getVersion(), t.getFlavor()), True)])
        trvCs = next(out.iterNewTroveList())
        pathId, path, fileId, fileVer = list(trvCs.getNewFileList())[0]
        assert path == '/f'
        assert out.getFileContents(pathId, fileId)[1].get().read() \
            == b'tls-bytes\n'
        assert 'https://%s:%d/' % (HOST, self.nginx.port) in \
            open(self.nginx.accessLog).read()
        self.assertLogsClean()

    @pytest.fixture(autouse=True)
    def _monkeypatch(self, monkeypatch):
        self.monkeypatch = monkeypatch

    def urlOpens(self):
        """Count ConaryURLOpener.open calls: proves the URL path ran."""
        calls = []
        real = transport.ConaryURLOpener.open

        def counting(opener, url, *args, **kwargs):
            if isinstance(url, str):    # not the Request it re-enters with
                calls.append(url)
            return real(opener, url, *args, **kwargs)
        self.monkeypatch.setattr(transport.ConaryURLOpener, 'open', counting)
        return calls

    def urlClient(self):
        """A client that gets changesets and contents as URLs."""
        client = self.newClient()
        # without multipart in Accept the server answers with a URL
        client.c[REPO]._transport.mixedType = 'text/xml'
        return client

    def downloadChangeSet(self, client, t):
        return client.createChangeSet(
            [('foo:runtime', (None, None),
              (t.getVersion(), t.getFlavor()), True)])

    def fileKey(self, t):
        pathId, path, fileId, fileVer = list(t.iterFileList())[0]
        return (fileId, fileVer)

    def assertNoTrustedCertsWarning(self, caught):
        assert [str(w.message) for w in caught
                if 'trustedCerts' in str(w.message)] == []

    def testChangeSetDownloadByUrlUsesTrustedCerts(self):
        t = self.commit(self.newClient())
        client = self.urlClient()
        calls = self.urlOpens()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            out = self.downloadChangeSet(client, t)
        assert len(calls) == 1 and calls[0].startswith(
            'https://%s:%d/' % (HOST, self.nginx.port)), calls
        assert [x.getName() for x in out.iterNewTroveList()] \
            == ['foo:runtime']
        self.assertNoTrustedCertsWarning(caught)
        self.assertLogsClean()

    def testChangeSetDownloadByUrlWrongCaFailsVerification(self):
        t = self.commit(self.newClient())
        client = self.urlClient()
        # the XML-RPC connection already trusts the test CA; only the
        # download opener built afterwards sees the other CA
        client.c.caCerts = [self.certs.otherCa]
        calls = self.urlOpens()
        with pytest.raises(connection.SSLVerificationError,
                           match='certificate verify failed'):
            self.downloadChangeSet(client, t)
        assert len(calls) == 1, calls
        self.assertLogsClean()

    def testFileContentsByUrlUsesTrustedCerts(self):
        t = self.commit(self.newClient())
        client = self.urlClient()
        calls = self.urlOpens()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            contents = client.getFileContents([self.fileKey(t)])
            data = contents[0].get().read()
        assert len(calls) == 1 and calls[0].startswith(
            'https://%s:%d/' % (HOST, self.nginx.port)), calls
        assert data == b'tls-bytes\n'
        self.assertNoTrustedCertsWarning(caught)
        self.assertLogsClean()

    def testFileContentsByUrlWrongCaFailsVerification(self):
        t = self.commit(self.newClient())
        client = self.urlClient()
        client.c[REPO]    # build the proxy while it still trusts the test CA
        client.c.caCerts = [self.certs.otherCa]
        calls = self.urlOpens()
        with pytest.raises(connection.SSLVerificationError,
                           match='certificate verify failed'):
            client.getFileContents([self.fileKey(t)])
        assert len(calls) == 1, calls
        self.assertLogsClean()

    def testWrongCaFailsVerification(self):
        client = self.newClient(trusted=[self.certs.otherCa])
        with pytest.raises(connection.SSLVerificationError,
                           match='certificate verify failed'):
            self.leaves(client, 'foo:runtime')
        self.assertLogsClean()

    def emptySystemStore(self):
        tmp = self.nginx.dir
        self.monkeypatch.setenv('SSL_CERT_FILE', os.path.join(tmp, 'nope.pem'))
        self.monkeypatch.setenv('SSL_CERT_DIR', os.path.join(tmp, 'nodir'))

    def testNoTrustedCertsVerifiesAgainstSystemStore(self):
        # the test CA is not in the (emptied) system store: no anonymous
        # call may reach nginx
        self.emptySystemStore()
        client = self.newClient(user=None, trusted=[])
        before = open(self.nginx.accessLog).read()
        with pytest.raises(connection.SSLVerificationError,
                           match='certificate verify failed'):
            self.leaves(client, 'foo:runtime')
        assert open(self.nginx.accessLog).read() == before
        self.assertLogsClean()

    def testNoTrustedCertsWithSslCertFileSucceeds(self):
        self.emptySystemStore()
        self.monkeypatch.setenv('SSL_CERT_FILE', str(self.certs.ca))
        client = self.newClient(user=None, trusted=[])
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            # verified; the server still demands credentials
            with pytest.raises(errors.InsufficientPermission):
                self.leaves(client, 'foo:runtime')
        self.assertNoTrustedCertsWarning(caught)
        self.assertLogsClean()

    # authentication -----------------------------------------------------

    def testWrongPasswordIsRefused(self):
        good = self.newClient()
        t, cs = self.Component('foo:runtime', '1.0',
                               fileContents=[('/f', 'x\n')], repos=good)
        bad = self.newClient(password=self.password + 'x')
        with pytest.raises(errors.InsufficientPermission):
            bad.commitChangeSet(cs)
        assert self.leaves(good, 'foo:runtime') == {}
        self.assertLogsClean()

    def testNoCredentialsCommitIsRefused(self):
        good = self.newClient()
        t, cs = self.Component('foo:runtime', '1.0',
                               fileContents=[('/f', 'x\n')], repos=good)
        anon = self.newClient(user=None)
        with pytest.raises(errors.InsufficientPermission):
            anon.commitChangeSet(cs)
        assert self.leaves(good, 'foo:runtime') == {}
        self.assertLogsClean()

    def testAnonymousReadIsOff(self):
        self.commit(self.newClient())
        anon = self.newClient(user=None)
        with pytest.raises(errors.InsufficientPermission):
            self.leaves(anon, 'foo:runtime')
        self.assertLogsClean()

    # URLs the server hands back ------------------------------------------

    def uploadUrl(self, client):
        url, hasStatus = client.c[REPO].prepareChangeSet([], False)
        return url

    def downloadUrl(self, client, t):
        server = client.c[REPO]
        # without multipart in Accept the changeset is returned as a URL
        server._transport.mixedType = 'text/xml'
        job = [('foo:runtime', (0, 0),
                (t.getVersion().asString(), t.getFlavor().freeze()), True)]
        res = server.getChangeSet(
            job, False, True, True, False,
            filecontainer.FILE_CONTAINER_VERSION_LATEST, False)
        return res[0]

    def assertPublic(self, url):
        assert url.startswith('https://%s:%d/' % (HOST, self.nginx.port)), url
        assert str(self.gunicorn.port) not in url, url

    def testReturnedUrlsAreThePublicHttpsUrls(self):
        client = self.newClient()
        t = self.commit(client)
        self.assertPublic(self.uploadUrl(client))
        self.assertPublic(self.downloadUrl(client, t))
        self.assertLogsClean()

    def testClientForwardedHeadersCannotChangeTheUrls(self):
        client = self.forwardedClient(**{
            'X-Forwarded-Scheme': 'http', 'X-Forwarded-Server': 'evil.invalid',
            'X-Forwarded-Host': 'evil.invalid:1', 'X-Forwarded-Proto': 'http'})
        t = self.commit(self.newClient())
        self.assertPublic(self.uploadUrl(client))
        self.assertPublic(self.downloadUrl(client, t))
        self.assertLogsClean()

    # transport ------------------------------------------------------------

    def testPlainHttpToTlsPortIsRefused(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.nginx.port,
                                          timeout=30)
        try:
            conn.request('GET', '/conary/')
            resp = conn.getresponse()
            body = resp.read()
        finally:
            conn.close()
        assert resp.status == 400
        assert b'The plain HTTP request was sent to HTTPS port' in body
        self.assertLogsClean()

    def httpGet(self, host):
        conn = http.client.HTTPConnection('127.0.0.1', self.nginx.httpPort,
                                          timeout=30)
        try:
            conn.request('GET', '/conary/', headers={'Host': host})
            resp = conn.getresponse()
            resp.read()
        finally:
            conn.close()
        return resp

    def testHttpPortRedirectsToHttps(self):
        resp = self.httpGet(HOST)
        assert resp.status == 301
        assert resp.getheader('Location') == 'https://%s/conary/' % HOST
        self.assertLogsClean()

    def testHttpPortRedirectIgnoresTheClientHost(self):
        # the redirect target is the configured name, never the request Host
        for bogus in ('evil.example', 'evil.example:8080'):
            resp = self.httpGet(bogus)
            assert resp.status == 301, bogus
            assert resp.getheader('Location') == \
                'https://%s/conary/' % HOST, bogus
        self.assertLogsClean()

    def testShippedGunicornConfTrustsOnlyLoopback(self):
        # the test overrides --bind, so pin the shipped file itself
        conf = {}
        with open(os.path.join(REPOS, 'gunicorn.conf')) as f:
            exec(compile(f.read(), 'gunicorn.conf', 'exec'), conf)
        assert conf['bind'] and all(
            b.startswith('127.0.0.1:') for b in conf['bind']), conf['bind']
        assert conf['forwarded_allow_ips'] == '127.0.0.1'
        assert conf['secure_scheme_headers'] == {'X-FORWARDED-PROTO': 'https'}

    def testListeningSocketsAreLoopbackOnly(self):
        assert self.gunicorn.proc.poll() is None
        assert listeners(self.gunicorn.port) == [('tcp', '0100007F')]
        assert listeners(self.nginx.port) == [('tcp', '0100007F')]
        assert listeners(self.nginx.httpPort) == [('tcp', '0100007F')]
        # TLS is really on: the handshake with the test CA succeeds
        ctx = ssl.create_default_context(cafile=self.certs.ca)
        with socket.create_connection(('127.0.0.1', self.nginx.port), 10) as s:
            with ctx.wrap_socket(s, server_hostname=HOST) as tls:
                assert tls.version() in ('TLSv1.2', 'TLSv1.3')
        self.assertLogsClean()
