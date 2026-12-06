"""The PostgreSQL mode of testutils.sqlharness (CONARY_TEST_DB=postgresql).

Everything here talks to the throwaway cluster with psycopg2 directly; the
dbstore psycopg2 driver is ported separately.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

from conary.dbstore import base_drv
from testrunner.testcase import SkipTestException
from testutils import sqlharness

pytestmark = pytest.mark.skipif(
    shutil.which('initdb') is None or shutil.which('pg_ctl') is None,
    reason='PostgreSQL server binaries not installed')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYPATH = os.pathsep.join([ROOT, os.path.join(ROOT, 'testharness')])


@pytest.fixture
def freshHarness(monkeypatch):
    """Run with no shared harness; restore the old one afterwards."""
    old = sqlharness._harness
    sqlharness._harness = None
    yield
    if sqlharness._harness is not None:
        sqlharness._harness.cleanup()
    sqlharness._harness = old


@pytest.fixture
def pg(monkeypatch, freshHarness):
    monkeypatch.setenv('CONARY_TEST_DB', 'postgresql')
    return sqlharness.start()


def _connect(h, dbname):
    import psycopg2
    conn = psycopg2.connect(host=h.sock, port=h.port, user='conary',
                            dbname=dbname)
    conn.autocommit = True
    return conn


def _tables(h, dbname):
    conn = _connect(h, dbname)
    try:
        cu = conn.cursor()
        cu.execute("select table_name from information_schema.tables "
                   "where table_schema = 'public'")
        return {r[0] for r in cu.fetchall()}
    finally:
        conn.close()


def _run(h, dbname, sql):
    conn = _connect(h, dbname)
    try:
        conn.cursor().execute(sql)
    finally:
        conn.close()


def _leftover():
    return set(glob.glob(os.path.join(tempfile.gettempdir(),
                                      'conary-pgharness-*')))


@pytest.mark.parametrize('value, cls', [
    (None, sqlharness.SqliteHarness),
    ('sqlite', sqlharness.SqliteHarness),
    ('postgresql', sqlharness.PostgreSQLHarness),
])
def test_modeSelection(monkeypatch, freshHarness, value, cls):
    if value is None:
        monkeypatch.delenv('CONARY_TEST_DB', raising=False)
    else:
        monkeypatch.setenv('CONARY_TEST_DB', value)
    h = sqlharness.start()
    assert type(h) is cls
    if cls is sqlharness.SqliteHarness:
        assert h.getDB('m').getDriver().startswith('sqlite ')


def test_bogusModeRaises(monkeypatch, freshHarness):
    monkeypatch.setenv('CONARY_TEST_DB', 'mysql')
    with pytest.raises(ValueError, match='CONARY_TEST_DB'):
        sqlharness.start()


def test_modeFlipGetsNewHarness(monkeypatch, freshHarness):
    monkeypatch.setenv('CONARY_TEST_DB', 'sqlite')
    first = sqlharness.start()
    firstDir = first.dir
    monkeypatch.setenv('CONARY_TEST_DB', 'postgresql')
    second = sqlharness.start()
    assert type(second) is sqlharness.PostgreSQLHarness
    assert not os.path.exists(firstDir)


def test_driverString(pg):
    db = pg.getDB('drv')
    driver, _, path = db.getDriver().partition(' ')
    assert driver == 'postgresql'
    stub = base_drv.BaseDatabase.__new__(base_drv.BaseDatabase)
    stub.database = path
    data = stub._connectData()
    assert data['host'] == '127.0.0.1'
    assert data['port'] == pg.port
    assert data['database'] == 'drv'
    import psycopg2
    conn = psycopg2.connect(host=data['host'], port=data['port'],
                            user=data['user'], dbname=data['database'])
    try:
        cu = conn.cursor()
        cu.execute('select current_database()')
        assert cu.fetchone()[0] == 'drv'
    finally:
        conn.close()


def test_databasesAreSeparateAndResetEmpties(pg):
    pg.getDB('a')
    pg.getDB('b')
    _run(pg, 'a', 'create table t (x int)')
    assert 't' in _tables(pg, 'a')
    assert 't' not in _tables(pg, 'b')
    pg.getDB('a')
    assert 't' not in _tables(pg, 'a')


def test_resetDropsDatabaseWithOpenConnection(pg):
    pg.getDB('busy')
    conn = _connect(pg, 'busy')     # a server worker's connection
    try:
        conn.cursor().execute('create table t (x int)')
        pg.getDB('busy')
        assert 't' not in _tables(pg, 'busy')
    finally:
        conn.close()


def test_keepExisting(pg, monkeypatch):
    calls = []
    monkeypatch.setattr(sqlharness.PostgreSQLRepositoryDatabase,
                        '_createSchema', lambda self: calls.append(self.name))
    pg.getDB('k')
    _run(pg, 'k', 'create table keep (x int)')
    pg.getDB('k', keepExisting=True)
    assert 'keep' in _tables(pg, 'k')
    assert calls == []
    pg.getDB('fresh', keepExisting=True)    # missing: created, then schema
    assert calls == ['fresh']
    assert _tables(pg, 'fresh') == set()


def _teardownScript():
    return '''
import os, sys
from testutils import sqlharness
h = sqlharness.start()
h.getDB('x')
print(h.dir)
print(open(os.path.join(h.dir, 'data', 'postmaster.pid')).readline().strip())
sys.stdout.flush()
%s
'''


def _isZombie(pid):
    # a container without an init leaves reparented dead processes unreaped
    try:
        with open('/proc/%d/stat' % pid) as f:
            return f.read().rpartition(')')[2].split()[0] == 'Z'
    except OSError:
        return False


def _pidGone(pid):
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        if _isZombie(pid):
            return True
        time.sleep(0.1)
    return False


@pytest.mark.parametrize('tail, failing', [
    ('raise RuntimeError("boom")', True),
    ('', False),
])
def test_teardownAtExit(tail, failing):
    env = dict(os.environ, PYTHONPATH=PYPATH, CONARY_TEST_DB='postgresql')
    r = subprocess.run([sys.executable, '-c', _teardownScript() % tail],
                       env=env, capture_output=True, text=True, timeout=120)
    if failing:
        assert r.returncode != 0
        assert 'Traceback' in r.stderr
    else:
        assert r.returncode == 0, r.stderr
    lines = r.stdout.split()
    path, pmpid = lines[0], int(lines[1])
    assert path.startswith(tempfile.gettempdir())
    assert not os.path.exists(path)
    assert _pidGone(pmpid)


def test_forkedChildLeavesClusterAlone(pg):
    pg.getDB('x')
    pid = os.fork()
    if pid == 0:
        code = 0
        try:
            sqlharness._cleanupAtExit()
        except BaseException:
            code = 99
        finally:
            os._exit(code)
    _, status = os.waitpid(pid, 0)
    assert os.waitstatus_to_exitcode(status) == 0
    assert os.path.isdir(pg.dir)
    conn = _connect(pg, 'x')
    try:
        cu = conn.cursor()
        cu.execute('select 1')
        assert cu.fetchone()[0] == 1
    finally:
        conn.close()


@pytest.mark.parametrize('present, missing', [
    (['initdb'], 'pg_ctl'),
    ([], 'initdb'),
])
def test_missingBinarySkips(monkeypatch, freshHarness, tmp_path, present,
                            missing):
    before = _leftover()
    for name in present:
        os.symlink(shutil.which(name), tmp_path / name)
    monkeypatch.setenv('PATH', str(tmp_path))
    monkeypatch.setenv('CONARY_TEST_DB', 'postgresql')
    with pytest.raises(SkipTestException, match=missing):
        sqlharness.start()
    assert _leftover() == before


@pytest.mark.parametrize('binary', ['initdb', 'pg_ctl', 'postgres',
                                    'gunicorn', 'nginx'])
def test_containerHasServerBinaries(binary):
    assert shutil.which(binary), '%s is not on PATH' % binary


def test_failedStartKillsLeftoverPostmaster(monkeypatch, tmp_path):
    # pg_ctl -w can time out while the postmaster is still coming up; the
    # harness must kill that postmaster before retrying or removing the dir.
    data = tmp_path / 'data'
    data.mkdir()
    sleeper = subprocess.Popen(['sleep', '60'])
    try:
        (data / 'postmaster.pid').write_text('%d\n' % sleeper.pid)
        h = sqlharness.PostgreSQLHarness.__new__(sqlharness.PostgreSQLHarness)
        h.data = str(data)
        h.sock = str(tmp_path)
        h.log = str(tmp_path / 'postgres.log')

        class Failed:
            returncode = 1
        monkeypatch.setattr(sqlharness.subprocess, 'run',
                            lambda *a, **k: Failed())
        with pytest.raises(RuntimeError, match='did not start'):
            h._startServer()
        assert sleeper.wait(timeout=10) == -9
    finally:
        if sleeper.poll() is None:
            sleeper.kill()
            sleeper.wait()
