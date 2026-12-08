"""Concurrent commits sharing new Dirnames/Basenames rows.

addTroveSetStart inserts missing Dirnames/Basenames with INSERT ... SELECT
... LEFT JOIN, which is a check-then-insert: under PostgreSQL READ COMMITTED
two sessions can both decide a row is missing, and the second one gets a
unique violation (ColumnNotUnique) once the first commits.  The server's
commitChangeSet loop must retry that commit; SQLite serializes writers and
must keep its old behaviour (no retry).

The interleaving test drives two real NetworkRepositoryServer instances,
each on its own connection, through the real addTroveSetStart and the real
commitChangeSet retry loop.  It detects "B is blocked on A's uncommitted
row" through pg_stat_activity rather than sleeping.
"""
import os
import threading
import time

import pytest

from conary.dbstore import psycopg2_drv, sqlerrors, sqlite_drv
from conary.repository import changeset, errors
from conary.repository.netrepos import fsrepos, netserver
from conary_test import rephelp
from testutils import sqlharness

AUTH = ('test', 'foo', [], None)


def _backend():
    return os.environ.get('CONARY_TEST_DB', 'sqlite') or 'sqlite'


class _Wrapped:
    """Counts calls to the real bound method it wraps."""

    def __init__(self, fn):
        self.fn = fn
        self.calls = 0

    def __call__(self, *a, **kw):
        self.calls += 1
        return self.fn(*a, **kw)


class CommitRaceTest(rephelp.RepositoryHelper):

    @pytest.fixture(autouse=True)
    def _injectCapsys(self, capsys):
        self.capsys = capsys

    @pytest.fixture(autouse=True)
    def _injectMonkeypatch(self, monkeypatch):
        self.monkeypatch = monkeypatch

    def setUp(self):
        rephelp.RepositoryHelper.setUp(self)
        self.servers_ = []
        self.rdb = None
        self.harness = sqlharness.start()
        self.rdb = self.harness.getDB('commitrace')
        self.rdb.reset()
        self.nfiles = 0

    def tearDown(self):
        for s in self.servers_:
            try:
                s.close()
            except sqlerrors.DatabaseError:
                pass
        self.servers_ = []
        rephelp.RepositoryHelper.tearDown(self)

    def newServer(self, deadlockRetry=5):
        base = os.path.realpath(self.tmpDir)
        cfg = netserver.ServerConfig()
        cfg.serverName = ['localhost']
        driver, path = self.rdb.getDriver().split(' ', 1)
        cfg.repositoryDB = (driver, path)
        cfg.configLine('contentsDir %s' % os.path.join(base, 'contents'))
        tmp = os.path.join(base, 'repotmp')
        os.makedirs(tmp, exist_ok=True)
        cfg.tmpDir = tmp
        cfg.deadlockRetry = deadlockRetry
        server = netserver.NetworkRepositoryServer(
            cfg, 'http://localhost:1/%(protocol)s')
        server._port = 1
        server._baseUrlOverride = None
        server._protocol = 'http'
        self.servers_.append(server)
        return server

    def makeChangeSet(self, name, paths, tag):
        t, cs = self.Component(
            name, '1.0', fileContents=[(p, 'data %s %s\n' % (tag, p))
                                       for p in paths])
        return t, cs

    def upload(self, server, cs, tag):
        """Stage cs the way prepareChangeSet leaves it; return the URL."""
        fileName = 'race-%s.ccs' % tag
        path = os.path.join(server.tmpPath, fileName + '-in')
        cs.writeToFile(path)
        return server.urlBase() + '?' + fileName

    def hasTrove(self, name):
        db = self.rdb.connect()
        cu = db.cursor()
        cu.execute('SELECT COUNT(*) FROM Items WHERE item = ?', name)
        return cu.fetchone()[0]

    def waitingBackends(self, probe):
        cu = probe.cursor()
        cu.execute("SELECT COUNT(*) FROM pg_stat_activity "
                   "WHERE datname = current_database() "
                   "AND wait_event_type = 'Lock' "
                   "AND pid <> pg_backend_pid()")
        n = cu.fetchone()[0]
        probe.rollback()
        return n

    def testBackendMatches(self):
        assert self.rdb.getDriver().startswith(_backend())
        server = self.newServer()
        assert server.serializeCommits is False
        assert server.db.driver == _backend()
        assert server.db.retryUniqueViolations == (_backend() == 'postgresql')

    @pytest.mark.skipif(_backend() != 'postgresql',
                        reason='interleaving needs PostgreSQL')
    def testSharedDirnamesCommitConcurrently(self):
        assert self.rdb.getDriver().startswith('postgresql')
        # both troves bring the same brand new dirnames and basenames
        shared = ['/usr/bin/x', '/usr/share/shared/y', '/etc/z']
        tA, csA = self.makeChangeSet('raceA:runtime', shared, 'A')
        tB, csB = self.makeChangeSet('raceB:runtime', shared, 'B')
        srvA = self.newServer()
        srvB = self.newServer()
        urlA = self.upload(srvA, csA, 'A')
        urlB = self.upload(srvB, csB, 'B')

        paused = threading.Event()
        release = threading.Event()
        realStart = srvA.troveStore.addTroveSetStart

        def pausedStart(*a, **kw):
            ret = realStart(*a, **kw)
            # Dirnames/Basenames are inserted but not committed
            paused.set()
            assert release.wait(60)
            return ret
        srvA.troveStore.addTroveSetStart = pausedStart

        attemptsB = _Wrapped(srvB._commitChangeSet)
        srvB._commitChangeSet = attemptsB
        result = {}

        def run(key, server, url):
            try:
                result[key] = server.commitChangeSet(AUTH, 1, url)
            except BaseException as e:     # asserted below
                result[key] = e

        thA = threading.Thread(target=run, args=('A', srvA, urlA))
        thB = threading.Thread(target=run, args=('B', srvB, urlB))
        probe = self.rdb.connect()
        try:
            thA.start()
            assert paused.wait(60), result
            thB.start()
            deadline = time.time() + 60
            while self.waitingBackends(probe) < 1:
                assert time.time() < deadline, 'B never blocked on A'
                assert thB.is_alive(), result
                time.sleep(0.02)
            release.set()
        finally:
            release.set()
            thA.join(120)
            thB.join(120)
        assert not thA.is_alive() and not thB.is_alive()
        assert not isinstance(result.get('A'), BaseException), result
        assert not isinstance(result.get('B'), BaseException), result
        # B really hit the unique violation and was run again
        assert attemptsB.calls >= 2, attemptsB.calls
        # a retried lost race is not logged as a failed commit
        assert 'Traceback' not in self.capsys.readouterr().err
        assert self.hasTrove('raceA:runtime') == 1
        assert self.hasTrove('raceB:runtime') == 1

    def commitWithStub(self, server, exc, retryFlag):
        """Run the real commitChangeSet loop around a stub _commitChangeSet."""
        cs = changeset.ReadOnlyChangeSet()
        url = self.upload(server, cs, 'stub')
        calls = []

        def stub(*a, **kw):
            calls.append(1)
            raise exc
        server._commitChangeSet = stub
        server.db.retryUniqueViolations = retryFlag
        return calls, url

    def fsreposCommit(self, exc, retryFlag):
        """Drive the real FilesystemRepository.commitChangeSet with the
        changeset job forced to raise exc; checks that exc itself
        propagates. Returns (stderr, rollback wrapper)."""
        server = self.newServer()
        repos = server.repos
        assert repos.troveStore.db is server.db
        server.db.retryUniqueViolations = retryFlag

        def raiser(*a, **kw):
            raise exc
        self.monkeypatch.setattr(fsrepos, 'FilesystemChangeSetJob', raiser)
        rollback = _Wrapped(repos.troveStore.rollback)
        self.monkeypatch.setattr(repos.troveStore, 'rollback', rollback)
        self.capsys.readouterr()
        with pytest.raises(type(exc)) as ei:
            repos.commitChangeSet(changeset.ReadOnlyChangeSet())
        assert ei.value is exc
        return self.capsys.readouterr().err, rollback

    def testFsreposLogsUnretriedUniqueViolation(self):
        out, rollback = self.fsreposCommit(
            sqlerrors.ColumnNotUnique('dup key dirnames_uq'), False)
        for text in ('exception occurred while committing change set',
                     'Traceback', 'ColumnNotUnique', 'dup key dirnames_uq',
                     'attempting rollback'):
            assert text in out
        assert rollback.calls == 1

    def testFsreposQuietOnRetriedUniqueViolation(self):
        out, rollback = self.fsreposCommit(
            sqlerrors.ColumnNotUnique('dup key dirnames_uq'), True)
        for text in ('Traceback', 'exception occurred while committing',
                     'attempting rollback'):
            assert text not in out
        assert rollback.calls == 1

    def testFsreposQuietOnDatabaseLocked(self):
        out, rollback = self.fsreposCommit(sqlerrors.DatabaseLocked('dl'),
                                           False)
        for text in ('Traceback', 'exception occurred while committing',
                     'attempting rollback'):
            assert text not in out
        assert rollback.calls == 1

    def testSqliteNoRetryOnUniqueViolation(self):
        server = self.newServer()
        calls, url = self.commitWithStub(
            server, sqlerrors.ColumnNotUnique('dup'), False)
        with pytest.raises(sqlerrors.ColumnNotUnique):
            server.commitChangeSet(AUTH, 1, url)
        assert len(calls) == 1

    def testRetryBudgetExhaustionReraisesOriginal(self):
        server = self.newServer(deadlockRetry=3)
        err = sqlerrors.ColumnNotUnique('dup key dirnames_uq')
        calls, url = self.commitWithStub(server, err, True)
        with pytest.raises(sqlerrors.ColumnNotUnique) as ei:
            server.commitChangeSet(AUTH, 1, url)
        assert ei.value is err
        assert len(calls) == 3
        err_out = self.capsys.readouterr().err
        assert 'persisted after 3 attempts' in err_out
        assert 'dup key dirnames_uq' in err_out

    def testRetryOnUniqueViolationThenSuccess(self):
        server = self.newServer()
        cs = changeset.ReadOnlyChangeSet()
        url = self.upload(server, cs, 'flaky')
        calls = []

        def flaky(*a, **kw):
            calls.append(1)
            if len(calls) < 3:
                raise sqlerrors.ColumnNotUnique('dup')
            return 'done'
        server._commitChangeSet = flaky
        server.db.retryUniqueViolations = True
        assert server.commitChangeSet(AUTH, 1, url) == 'done'
        assert len(calls) == 3

    def testDeadlockStillRetriedAndExhaustsToLocked(self):
        server = self.newServer(deadlockRetry=2)
        calls, url = self.commitWithStub(
            server, sqlerrors.DatabaseLocked('dl'), False)
        with pytest.raises(errors.RepositoryLocked):
            server.commitChangeSet(AUTH, 1, url)
        assert len(calls) == 2

    def testRetryStartsFromCleanTroveStore(self):
        server = self.newServer()
        ts = server.troveStore
        ts.itemIdCache['stale'] = 99999
        ts.versionIdCache['stale'] = 99999
        ts.rollback()
        assert ts.itemIdCache == {} and ts.versionIdCache == {}


def test_driverRetryFlags():
    assert psycopg2_drv.Database.retryUniqueViolations is True
    assert sqlite_drv.Database.retryUniqueViolations is False
