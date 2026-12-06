"""Repository database harness: SQLite files or a private PostgreSQL cluster.

start() returns one process-wide harness; getDB(name) hands out database
objects with the upstream testutils API (getDriver(), connect(), reset()).

The environment variable CONARY_TEST_DB selects the backend:

  unset or 'sqlite'  SqliteHarness: database files under a private temp dir.
  'postgresql'       PostgreSQLHarness: initdb into a private temp dir and run
                     a postmaster there.  The unix socket lives in that dir
                     and TCP listens on 127.0.0.1 only, on a free port.
                     getDB(name) drops and recreates a database called name
                     (an empty one, no schema, as for SQLite).
  anything else      ValueError; there is no silent fallback to SQLite.

If initdb or pg_ctl is not on PATH, start() raises SkipTestException naming
the binary.  An installed but broken PostgreSQL raises RuntimeError instead.

The database string is 'postgresql conary@127.0.0.1:PORT/NAME': TCP, because
dbstore's connect-string syntax cannot express a unix socket directory.
connect(), reset() and the schema loading go through dbstore, so in
PostgreSQL mode they need the psycopg2 dbstore driver; the harness itself
(start, getDB, cleanup) talks to the cluster with psycopg2 directly.

Cleanup: the cluster is stopped and its directory removed at interpreter exit
(atexit, so also after a test failure or an uncaught exception).  Only the
process that created the harness tears it down; a forked child leaves it
alone.  atexit does not run on SIGKILL or os._exit, so a hard-killed run
leaks its postmaster and temp dir.
"""
import atexit
import os
import shutil
import signal
import socket
import subprocess
import tempfile

from testrunner.testcase import SkipTestException

_harness = None


class RepositoryDatabase:
    """One SQLite database file, with the upstream testutils API."""

    driver = 'sqlite'

    def __init__(self, path):
        self.path = path
        self._conns = []

    def getDriver(self):
        return '%s %s' % (self.driver, self.path)

    def connect(self):
        from conary import dbstore
        db = dbstore.connect(self.path, driver=self.driver)
        self._conns.append(db)
        return db

    def _closeAll(self):
        conns, self._conns = self._conns, []
        for db in conns:
            try:
                db.close()
            except Exception:  # already closed or never usable
                pass

    def _reset(self):
        """Leave an empty database: no file, no journal."""
        self._closeAll()
        for suffix in ('', '-journal', '-wal', '-shm'):
            try:
                os.unlink(self.path + suffix)
            except FileNotFoundError:
                pass

    def reset(self):
        """Empty database, then the repository schema."""
        self._reset()
        self._createSchema()

    def _createSchema(self):
        from conary.server import schema
        db = self.connect()
        try:
            schema.loadSchema(db, doMigrate=True)
            db.commit()
            self._addTestUser(db)
        finally:
            self._conns.remove(db)
            db.close()

    @staticmethod
    def _addTestUser(db):
        """The user conary_test's default config logs in as (test/foo)."""
        from conary.repository.netrepos import netauth
        from conary.server import schema
        schema.setupTempTables(db)
        auth = netauth.NetworkAuthorization(db, [])
        auth.addRole('test')
        auth.addUser('test', 'foo')
        auth.addRoleMember('test', 'test')
        auth.addAcl('test', None, None, write=True, remove=True)
        auth.setAdmin('test', True)
        auth.setMirror('test', True)
        # anonymous: read-only access without credentials
        auth.addRole('anonymous')
        auth.addUser('anonymous', 'anonymous')
        auth.addRoleMember('anonymous', 'anonymous')
        auth.addAcl('anonymous', None, None)
        db.commit()

    def stop(self):
        self._closeAll()


class SqliteHarness:

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix='conary-sqlharness-')
        self.dbs = {}
        self._pid = os.getpid()

    def getDB(self, name='dbstore', keepExisting=False):
        db = self.dbs.get(name)
        if db is None:
            db = self.dbs[name] = RepositoryDatabase(
                os.path.join(self.dir, name + '.sqlite'))
        if not keepExisting:
            db._reset()
        elif not os.path.exists(db.path):
            db._createSchema()
        return db

    def cleanup(self):
        if os.getpid() != self._pid:
            return      # a forked child must not delete the parent's dir
        for db in self.dbs.values():
            db.stop()
        self.dbs = {}
        shutil.rmtree(self.dir, ignore_errors=True)


_DB_MODES = ('sqlite', 'postgresql')


def _dbMode():
    mode = os.environ.get('CONARY_TEST_DB', 'sqlite')
    if mode not in _DB_MODES:
        raise ValueError('CONARY_TEST_DB must be one of %s, not %r'
                         % (', '.join(_DB_MODES), mode))
    return mode


class PostgreSQLRepositoryDatabase(RepositoryDatabase):
    """One database in the harness cluster.

    getDriver() and connect() are inherited; connect(), reset() and
    _createSchema() go through dbstore and need its psycopg2 driver.
    """

    # the dbstore driver name; one place to change if it resolves elsewhere
    driver = 'postgresql'

    def __init__(self, harness, name):
        self.name = name
        self.harness = harness
        super().__init__('conary@127.0.0.1:%d/%s' % (harness.port, name))

    def _exists(self):
        with self.harness._admin() as conn:
            cu = conn.cursor()
            cu.execute('select 1 from pg_database where datname = %s',
                       (self.name,))
            return cu.fetchone() is not None

    def _reset(self):
        """Leave an empty database with no schema."""
        from psycopg2 import sql
        self._closeAll()
        name = sql.Identifier(self.name)
        with self.harness._admin() as conn:
            cu = conn.cursor()
            # FORCE: server workers keep connections open
            cu.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)')
                       .format(name))
            cu.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 "
                               "ENCODING 'UTF8'").format(name))


class _Admin:
    """An autocommit psycopg2 connection to the maintenance database."""

    def __init__(self, harness):
        self.harness = harness

    def __enter__(self):
        import psycopg2
        h = self.harness
        self.conn = psycopg2.connect(host=h.sock, port=h.port,
                                     user='conary', dbname='postgres')
        self.conn.autocommit = True
        return self.conn

    def __exit__(self, *exc):
        self.conn.close()


class PostgreSQLHarness:

    def __init__(self):
        for binary in ('initdb', 'pg_ctl'):
            if shutil.which(binary) is None:
                raise SkipTestException(
                    'PostgreSQL test harness needs %s, not on PATH' % binary)
        self.dir = tempfile.mkdtemp(prefix='conary-pgharness-')
        self.data = os.path.join(self.dir, 'data')
        self.sock = self.dir        # keep short: socket paths cap near 107
        self.log = os.path.join(self.dir, 'postgres.log')
        self.dbs = {}
        self.port = None
        self._pid = os.getpid()
        try:
            subprocess.run(
                ['initdb', '-D', self.data, '-U', 'conary', '-A', 'trust',
                 '-E', 'UTF8', '--no-locale', '--no-sync'],
                check=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
            self._startServer()
        except BaseException:
            self._killPostmaster()
            shutil.rmtree(self.dir, ignore_errors=True)
            raise

    def _startServer(self):
        for attempt in range(3):
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            opts = ('-k %s -p %d -c listen_addresses=127.0.0.1 -F '
                    '-c synchronous_commit=off -c full_page_writes=off'
                    % (self.sock, port))
            r = subprocess.run(
                ['pg_ctl', '-D', self.data, '-l', self.log, '-w', '-t', '30',
                 'start', '-o', opts],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
            if r.returncode == 0:
                self.port = port
                return
            # a timed-out start can leave a live postmaster behind
            self._killPostmaster()
        try:
            with open(self.log) as f:
                tail = ''.join(f.readlines()[-20:])
        except OSError:
            tail = '(no log)'
        raise RuntimeError('PostgreSQL did not start; log tail:\n' + tail)

    def _admin(self):
        return _Admin(self)

    def getDB(self, name='dbstore', keepExisting=False):
        db = self.dbs.get(name)
        if db is None:
            db = self.dbs[name] = PostgreSQLRepositoryDatabase(self, name)
        if not keepExisting:
            db._reset()
        elif not db._exists():
            db._reset()
            db._createSchema()
        return db

    def _postmasterPid(self):
        try:
            with open(os.path.join(self.data, 'postmaster.pid')) as f:
                return int(f.readline())
        except (OSError, ValueError):
            return None

    def cleanup(self):
        if os.getpid() != self._pid:
            return      # a forked child must not stop the parent's cluster
        for db in self.dbs.values():
            db.stop()
        self.dbs = {}
        pid = self._postmasterPid()
        try:
            subprocess.run(['pg_ctl', '-D', self.data, '-m', 'immediate',
                            '-w', 'stop'], check=False, timeout=60,
                           stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        except (subprocess.TimeoutExpired, OSError):
            pass
        self._killPostmaster(pid)
        shutil.rmtree(self.dir, ignore_errors=True)

    def _killPostmaster(self, pid=None):
        """SIGKILL the postmaster named in postmaster.pid, if still alive."""
        if pid is None:
            pid = self._postmasterPid()
        if pid is not None:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pass
            else:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


def start(*args, **kwargs):
    """Return the shared harness, creating it on first use."""
    global _harness
    cls = SqliteHarness if _dbMode() == 'sqlite' else PostgreSQLHarness
    if (_harness is None or type(_harness) is not cls
            or not os.path.isdir(_harness.dir)):
        if _harness is not None:
            _harness.cleanup()
        _harness = cls()
    return _harness


def _cleanupAtExit():
    # Registered at import, so it runs after the cleanups that rephelp
    # registers later (ServerCache.cleanup still resets databases).
    if _harness is not None:
        _harness.cleanup()


atexit.register(_cleanupAtExit)
