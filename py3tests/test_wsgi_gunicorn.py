"""The repository WSGI app under real gunicorn (2 sync workers).

Starts gunicorn on conary.server.wsgi_dispatcher with the shipped
extra/repos/gunicorn.conf (bind, workers and errorlog overridden) and a temp
CONARY_VHOST_DIR whose repository config uses the harness database
(PostgreSQL when CONARY_TEST_DB=postgresql, sqlite otherwise), then drives it
with a Conary netclient.  A response body that is not bytes is only visible
as an AssertionError in gunicorn's error log, so every test also scans that
log for a Traceback.
"""
import copy
import http.client
import os
import signal
import socket
import subprocess
import sys
import threading
import time

import pytest

pytest.importorskip('gunicorn', reason='gunicorn is not installed')

from conary import conarycfg, conaryclient, versions  # noqa: E402
from conary_test import rephelp  # noqa: E402
from testutils import sqlharness  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, 'testharness')
GUNICORN_CONF = os.path.join(ROOT, 'extra', 'repos', 'gunicorn.conf')
LABEL = versions.Label('localhost@rpl:linux')


def _backend():
    return os.environ.get('CONARY_TEST_DB', 'sqlite') or 'sqlite'


def freePort():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Gunicorn:
    """One real gunicorn master; `vhostDir` None leaves CONARY_VHOST_DIR unset."""

    def __init__(self, base, vhostDir, name='gunicorn'):
        self.port = freePort()
        self.dir = os.path.join(base, name)
        os.makedirs(self.dir)
        self.errorLog = os.path.join(self.dir, 'error.log')
        self.tmpdir = os.path.join(self.dir, 'tmp')
        os.makedirs(self.tmpdir)
        env = dict(os.environ)
        env.pop('CONARY_VHOST_DIR', None)
        if vhostDir is not None:
            env['CONARY_VHOST_DIR'] = vhostDir
        env['TMPDIR'] = self.tmpdir
        env['PYTHONPATH'] = os.pathsep.join(
            [ROOT, HARNESS] + [p for p in sys.path if p])
        self.env = env
        self.proc = None
        self.out = open(os.path.join(self.dir, 'stdout.log'), 'wb')

    def start(self):
        self.started = time.time() - 1
        # cwd is a scratch dir, never the repo root: -m puts cwd on sys.path
        self.proc = subprocess.Popen(
            [sys.executable, '-m', 'gunicorn', 'conary.server.wsgi_dispatcher',
             '-c', GUNICORN_CONF, '--workers', '2',
             '--bind', '127.0.0.1:%d' % self.port,
             '--error-logfile', self.errorLog, '--worker-class', 'sync'],
            env=self.env, cwd=self.dir, stdin=subprocess.DEVNULL,
            stdout=self.out, stderr=subprocess.STDOUT,
            start_new_session=True)
        deadline = time.time() + 60
        while time.time() < deadline:
            assert self.proc.poll() is None, \
                'gunicorn exited early: ' + self.log()
            try:
                socket.create_connection(('127.0.0.1', self.port), 1).close()
                return self
            except OSError:
                time.sleep(0.2)
        raise AssertionError('gunicorn did not answer: ' + self.log())

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass
            try:    # stragglers (workers) in the group
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=30)
        self.out.close()

    def log(self):
        try:
            with open(self.errorLog, errors='replace') as f:
                return f.read()
        except OSError:
            return ''

    def errorFiles(self):
        # wsgi_hooks.handleError writes repos-error-*.txt with
        # tempfile.mkstemp; in the gunicorn child that lands in the system
        # temp dir, not self.tmpdir, so look in both for files newer than
        # this server's start.
        found = []
        for d in {self.tmpdir, '/tmp'}:
            for n in os.listdir(d):
                p = os.path.join(d, n)
                if (n.startswith('repos-error-')
                        and os.path.getmtime(p) >= self.started):
                    found.append(p)
        return found

    def diagnostics(self):
        text = self.log()
        for name in self.errorFiles():
            with open(name, errors='replace') as f:
                text += '\n--- %s\n%s' % (name, f.read()[:6000])
        return text

    def assertClean(self):
        log = self.log()
        assert log, 'error log is empty: --error-logfile did not take effect'
        assert 'Traceback' not in log, log
        assert self.errorFiles() == []

    def get(self, path, host=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=60)
        try:
            conn.putrequest('GET', path, skip_host=True)
            conn.putheader('Host', host or '127.0.0.1:%d' % self.port)
            conn.endheaders()
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()


class GunicornRepositoryTest(rephelp.RepositoryHelper):

    def setUp(self):
        rephelp.RepositoryHelper.setUp(self)
        self.servers_ = []
        self.db = None
        try:
            self.harness = sqlharness.start()
            self.db = self.harness.getDB('gunicorn_e2e')
            self.db.reset()
            base = os.path.realpath(self.tmpDir)
            self.base = base
            self.vhostDir = os.path.join(base, 'vhosts')
            os.makedirs(self.vhostDir)
            os.makedirs(os.path.join(base, 'repotmp'))
            self.gunicorn = self.start(self.vhostDir, 'gunicorn')
            # the vhost file is named after the host in the repositoryMap URL
            with open(os.path.join(self.vhostDir, '127.0.0.1'), 'w') as f:
                f.write('serverName localhost\n'
                        'repositoryDB %s\n'
                        'contentsDir %s\n'
                        'tmpDir %s\n'
                        # concurrent commits from several workers race in
                        # the shared Dirnames/Items inserts on PostgreSQL;
                        # serializeCommits is the server's documented
                        # setting for that (NEWS CNY-2285)
                        'serializeCommits True\n' % (
                            self.db.getDriver(),
                            os.path.join(base, 'contents'),
                            os.path.realpath(os.path.join(base, 'repotmp'))))
        except BaseException:
            self.tearDown()
            raise

    def start(self, vhostDir, name):
        g = Gunicorn(self.tmpDir, vhostDir, name)
        self.servers_.append(g)
        return g.start()

    def tearDown(self):
        # gunicorn first: its open connections block DROP DATABASE
        for g in self.servers_:
            g.stop()
        rephelp.RepositoryHelper.tearDown(self)

    def newClient(self):
        cfg = copy.copy(self.cfg)
        cfg.repositoryMap = conarycfg.RepoMap()
        cfg.repositoryMap['localhost'] = (
            'http://127.0.0.1:%d/conary/' % self.gunicorn.port)
        cfg.user = conarycfg.UserInformation()
        cfg.user.addServerGlob('localhost', 'test', 'foo')
        return conaryclient.ConaryClient(cfg).getRepos()

    def leaves(self, client, name):
        got = client.getTroveLeavesByLabel({name: {LABEL: None}})
        return got.get(name, {})

    def assertDbHas(self, name):
        conn = self.db.connect()
        cu = conn.cursor()
        cu.execute('SELECT COUNT(*) FROM Items WHERE item = ?', name)
        assert cu.fetchone()[0] == 1, 'gunicorn did not write to %s' % (
            self.db.getDriver(),)

    def testBackend(self):
        want = _backend()
        assert self.db.getDriver().startswith(want)
        assert self.gunicorn.proc.poll() is None

    def testCommitAndFetch(self):
        assert self.db.getDriver().startswith(_backend())
        client = self.newClient()
        content = 'gunicorn-bytes\n'
        t, cs = self.Component('foo:runtime', '1.0',
                               fileContents=[('/f', content)], repos=client)
        client.commitChangeSet(cs)
        leaves = self.leaves(client, 'foo:runtime')
        assert list(leaves) == [t.getVersion()]
        self.assertDbHas('foo:runtime')

        out = client.createChangeSet(
            [('foo:runtime', (None, None),
              (t.getVersion(), t.getFlavor()), True)])
        trvCs = next(out.iterNewTroveList())
        files = list(trvCs.getNewFileList())
        assert len(files) == 1
        pathId, path, fileId, fileVer = files[0]
        assert path == '/f'
        data = out.getFileContents(pathId, fileId)[1].get().read()
        assert data == content.encode()
        self.gunicorn.assertClean()

    def testConcurrentCommits(self):
        assert self.db.getDriver().startswith(_backend())
        names = ['conc%d:runtime' % i for i in range(4)]
        # Component writes into the shared workDir: build serially
        built = []
        for i, name in enumerate(names):
            client = self.newClient()
            t, cs = self.Component(
                name, '1.0', fileContents=[('/f%d' % i, 'data%d\n' % i)],
                repos=client)
            built.append((client, cs))
        errors = []
        barrier = threading.Barrier(len(built))

        def commit(client, cs):
            try:
                barrier.wait(timeout=30)
                client.commitChangeSet(cs)
            except BaseException as e:      # collected and asserted below
                errors.append(e)

        threads = [threading.Thread(target=commit, args=item)
                   for item in built]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=120)
        assert not any(th.is_alive() for th in threads)
        assert errors == [], (errors, self.gunicorn.diagnostics())
        client = self.newClient()
        for name in names:
            assert len(self.leaves(client, name)) == 1, name
        self.gunicorn.assertClean()

    def testUnknownHostIs404(self):
        status, body = self.gunicorn.get('/conary/', host='nosuch.example.com')
        assert status == 404
        assert body.startswith(b'ERROR: No server named')
        assert 'Traceback' not in self.gunicorn.log()

    def testUnconfiguredIs500WithoutTraceback(self):
        bare = self.start(None, 'bare')
        status, body = bare.get('/conary/')
        assert status == 500
        assert body.startswith(b'ERROR: The server is not configured')
        bare.assertClean()
