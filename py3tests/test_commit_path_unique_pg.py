"""Unique indexes on the commit-path tables (FilePaths, LabelMap, FlavorMap).

Keys, each taken from the code that inserts into the table:

FilePaths (pathId, dirnameId, basenameId)
    TroveStore._mergeTroveNewFiles checks exactly this triple before it
    inserts, and the TroveFiles insert right after joins on it.  A duplicate
    would double the TroveFiles rows of every later trove using the path.
LabelMap (itemId, branchId, labelId)
    TroveStore._mergeIncludedTroves checks this triple before inserting.
FlavorMap (flavorId, depClass, base, flag)
    flavors.createFlavorMap writes one row per (depClass, dep name) with a
    NULL flag, plus one row per flag of that dep.  Rows with a NULL flag are
    NOT covered: NULLs are distinct in a UNIQUE index on both sqlite and
    PostgreSQL.  FlavorMap is only written right after INSERT INTO Flavors,
    and Flavors already has a unique flavor index, so a lost race there fails
    on Flavors first; the FlavorMap index is defensive.

Provides/Requires are deliberately not indexed: they are keyed per
instanceId (the instance is itself unique), Requires legitimately repeats
(instanceId, depId) under different depNum, and the rows shared between
troves live in Dependencies, which already has a unique index.

Fresh databases only: an existing database gets the indexes through
server.py --migrate, which fails if it already holds duplicates.
"""
import threading
import time

import pytest

from conary.dbstore import sqlerrors
from conary.server import migrate, schema
from conary_test import rephelp

import test_commit_race_pg as race
from test_commit_race_pg import AUTH, _Wrapped

TABLES = {
    'FilePaths': 'FilePathsPathIdDirBase_uq',
    'LabelMap': 'LabelMap_uq',
    'FlavorMap': 'FlavorMap_uq',
}


_backend = race._backend


class _Recording(_Wrapped):
    """_Wrapped that also remembers the exceptions the call raised."""

    def __init__(self, fn):
        _Wrapped.__init__(self, fn)
        self.errors = []

    def __call__(self, *a, **kw):
        try:
            return _Wrapped.__call__(self, *a, **kw)
        except BaseException as e:
            self.errors.append(e)
            raise


class UniqueIndexTest(rephelp.RepositoryHelper):

    setUp = race.CommitRaceTest.setUp
    tearDown = race.CommitRaceTest.tearDown

    def newDb(self):
        return race.CommitRaceTest.newServer(self).db

    def indexNames(self, db, table):
        cu = db.cursor()
        if _backend() == 'postgresql':
            cu.execute("SELECT lower(indexname) FROM pg_indexes "
                       "WHERE tablename = lower(?)", table)
        else:
            cu.execute("SELECT lower(name) FROM sqlite_master "
                       "WHERE type = 'index' AND tbl_name = ?", table)
        return set(r[0] for r in cu.fetchall())

    def isUnique(self, db, name):
        cu = db.cursor()
        if _backend() == 'postgresql':
            cu.execute("SELECT indexdef FROM pg_indexes "
                       "WHERE lower(indexname) = lower(?)", name)
            return 'UNIQUE' in cu.fetchone()[0]
        cu.execute("SELECT sql FROM sqlite_master WHERE lower(name) = ?",
                   name.lower())
        return 'UNIQUE' in cu.fetchone()[0].upper()

    def seedFilePaths(self, db):
        cu = db.cursor()
        cu.execute("INSERT INTO Dirnames (dirname) VALUES (?)",
                   cu.binary(b'/usr/bin'))
        dirId = cu.lastrowid
        cu.execute("INSERT INTO Basenames (basename) VALUES (?)",
                   cu.binary(b'x'))
        baseId = cu.lastrowid
        return dirId, baseId

    def insertFilePath(self, db, dirId, baseId):
        cu = db.cursor()
        cu.execute("INSERT INTO FilePaths (pathId, dirnameId, basenameId) "
                   "VALUES (?, ?, ?)", cu.binary(b'p' * 16), dirId, baseId)

    def insertLabelMap(self, db, ids):
        cu = db.cursor()
        cu.execute("INSERT INTO LabelMap (itemId, labelId, branchId) "
                   "VALUES (?, ?, ?)", *ids)

    def seedLabelMap(self, db):
        cu = db.cursor()
        cu.execute("INSERT INTO Items (item) VALUES ('x:runtime')")
        itemId = cu.lastrowid
        cu.execute("INSERT INTO Labels (label) VALUES ('localhost@rpl:1')")
        labelId = cu.lastrowid
        cu.execute("INSERT INTO Branches (branch) VALUES ('/localhost@rpl:1')")
        branchId = cu.lastrowid
        return itemId, labelId, branchId

    def insertFlavorMap(self, db, flavorId, flag):
        cu = db.cursor()
        cu.execute("INSERT INTO FlavorMap (flavorId, base, depClass, "
                   "sense, flag) VALUES (?, 'x86', 1, 1, ?)",
                   flavorId, flag)

    def seedFlavor(self, db):
        cu = db.cursor()
        cu.execute("INSERT INTO Flavors (flavor) VALUES ('unique-test')")
        return cu.lastrowid

    def testIndexExistsOnFreshDatabase(self):
        assert self.rdb.getDriver().startswith(_backend())
        db = self.newDb()
        assert db.driver == _backend()
        for table, name in sorted(TABLES.items()):
            assert name.lower() in self.indexNames(db, table), table
            assert self.isUnique(db, name), table
        assert db.getVersion() == migrate.majorMinor(schema.VERSION)

    def testSchemaReloadIsIdempotent(self):
        assert self.rdb.getDriver().startswith(_backend())
        db = self.newDb()
        before = dict((t, self.indexNames(db, t)) for t in TABLES)
        for i in range(2):
            db.loadSchema()
            schema.createSchema(db)
            db.loadSchema()
        for t in TABLES:
            assert self.indexNames(db, t) == before[t], t
        assert db.getVersion() == migrate.majorMinor(schema.VERSION)

    def testFilePathsDuplicateRejected(self):
        assert self.rdb.getDriver().startswith(_backend())
        db = self.newDb()
        dirId, baseId = self.seedFilePaths(db)
        self.insertFilePath(db, dirId, baseId)
        with pytest.raises(sqlerrors.ColumnNotUnique):
            self.insertFilePath(db, dirId, baseId)
        db.rollback()

    def testLabelMapDuplicateRejected(self):
        assert self.rdb.getDriver().startswith(_backend())
        db = self.newDb()
        ids = self.seedLabelMap(db)
        self.insertLabelMap(db, ids)
        with pytest.raises(sqlerrors.ColumnNotUnique):
            self.insertLabelMap(db, ids)
        db.rollback()

    def testFlavorMapDuplicateRejected(self):
        assert self.rdb.getDriver().startswith(_backend())
        db = self.newDb()
        flavorId = self.seedFlavor(db)
        self.insertFlavorMap(db, flavorId, 'mmx')
        with pytest.raises(sqlerrors.ColumnNotUnique):
            self.insertFlavorMap(db, flavorId, 'mmx')
        db.rollback()

    def testFlavorMapNullFlagGapIsDocumented(self):
        # NULLs are distinct in UNIQUE indexes on both backends, so the
        # flag-NULL base rows are not covered.  Pin the known gap.
        assert self.rdb.getDriver().startswith(_backend())
        db = self.newDb()
        flavorId = self.seedFlavor(db)
        self.insertFlavorMap(db, flavorId, None)
        self.insertFlavorMap(db, flavorId, None)
        db.rollback()


class FilePathsRaceTest(rephelp.RepositoryHelper):
    """FilePaths race, in the style of testSharedDirnamesCommitConcurrently."""

    # borrowed (not inherited) so the 5.5a tests are not collected twice
    setUp = race.CommitRaceTest.setUp
    tearDown = race.CommitRaceTest.tearDown
    newServer = race.CommitRaceTest.newServer
    upload = race.CommitRaceTest.upload
    waitingBackends = race.CommitRaceTest.waitingBackends

    @pytest.fixture(autouse=True)
    def _injectCapsys(self, capsys):
        self.capsys = capsys

    def fileCs(self, version, tag):
        # same pathId and path, different contents (so the fileIds differ
        # and B does not block on FileStreams first)
        t, cs = self.Component(
            'foo:runtime', version,
            fileContents=[('/usr/bin/shared',
                           rephelp.RegularFile(
                               contents='data %s\n' % tag, pathId='p1'))])
        return cs

    def commitOne(self, server, version, tag):
        cs = self.fileCs(version, tag)
        return server.commitChangeSet(AUTH, 1, self.upload(server, cs, tag))

    def filePathsIndexName(self):
        probe = self.rdb.connect()
        cu = probe.cursor()
        cu.execute("SELECT indexname FROM pg_indexes WHERE "
                   "lower(indexname) = lower(?)", TABLES['FilePaths'])
        row = cu.fetchone()
        probe.rollback()
        return row[0] if row else None

    def runRace(self, dropIndex):
        assert self.rdb.getDriver().startswith('postgresql')
        srvA = self.newServer()
        srvB = self.newServer()
        # v1 puts Items, Branches, Labels, LabelMap, Dirnames, Basenames and
        # the flavor in place, so B cannot block on any of them first
        t, cs = self.Component(
            'foo:runtime', '1.0',
            fileContents=[('/usr/bin/shared',
                           rephelp.RegularFile(contents='data v1\n',
                                               pathId='p0'))])
        srvA.commitChangeSet(AUTH, 1, self.upload(srvA, cs, 'v1'))
        csA = self.fileCs('2.0', 'A')
        csB = self.fileCs('3.0', 'B')
        urlA = self.upload(srvA, csA, 'A')
        urlB = self.upload(srvB, csB, 'B')

        probe = self.rdb.connect()
        if dropIndex:
            name = self.filePathsIndexName()
            assert name is not None
            cu = probe.cursor()
            cu.execute('DROP INDEX %s' % name)
            probe.commit()
        else:
            assert self.filePathsIndexName() is not None

        paused = threading.Event()
        release = threading.Event()
        realMerge = srvA.troveStore._mergeTroveNewFiles

        def pausedMerge(*a, **kw):
            ret = realMerge(*a, **kw)
            # FilePaths row inserted, not committed
            paused.set()
            assert release.wait(60)
            return ret
        srvA.troveStore._mergeTroveNewFiles = pausedMerge

        attemptsB = _Recording(srvB._commitChangeSet)
        srvB._commitChangeSet = attemptsB
        result = {}

        def run(key, server, url):
            try:
                result[key] = server.commitChangeSet(AUTH, 1, url)
            except BaseException as e:     # asserted by the caller
                result[key] = e

        thA = threading.Thread(target=run, args=('A', srvA, urlA))
        thB = threading.Thread(target=run, args=('B', srvB, urlB))
        blocked = None
        try:
            thA.start()
            assert paused.wait(60), result
            thB.start()
            deadline = time.time() + (5 if dropIndex else 60)
            blocked = False
            while time.time() < deadline:
                if self.waitingBackends(probe) >= 1:
                    blocked = True
                    break
                if not thB.is_alive():
                    break
                time.sleep(0.02)
            if dropIndex:
                # no index: B is never blocked and finishes while A is paused
                thB.join(30)
                assert not thB.is_alive(), 'B should not wait on A'
        finally:
            release.set()
            thA.join(120)
            thB.join(120)
        assert not thA.is_alive() and not thB.is_alive()
        return result, attemptsB, blocked

    def countPaths(self):
        db = self.rdb.connect()
        cu = db.cursor()
        cu.execute("""SELECT count(*) FROM FilePaths
                       JOIN Dirnames USING (dirnameId)
                       JOIN Basenames USING (basenameId)
                       WHERE pathId = ? AND dirname = ? AND basename = ?""",
                   cu.binary(b'p1' + b'0' * 14), cu.binary(b'/usr/bin'),
                   cu.binary(b'shared'))
        n = cu.fetchone()[0]
        db.rollback()
        return n

    @pytest.mark.skipif(_backend() != 'postgresql',
                        reason='interleaving needs PostgreSQL')
    def testSharedFilePathCommitsConcurrently(self):
        result, attemptsB, blocked = self.runRace(False)
        assert blocked, 'B never blocked on A'
        assert not isinstance(result.get('A'), BaseException), result
        assert not isinstance(result.get('B'), BaseException), result
        assert attemptsB.calls >= 2, attemptsB.calls
        # B lost the race on the FilePaths index, not on something else
        msgs = [str(e) for e in attemptsB.errors
                if isinstance(e, sqlerrors.ColumnNotUnique)]
        assert msgs and all(TABLES['FilePaths'].lower() in m.lower()
                            for m in msgs), msgs
        assert 'Traceback' not in self.capsys.readouterr().err
        assert self.countPaths() == 1

    @pytest.mark.skipif(_backend() != 'postgresql',
                        reason='interleaving needs PostgreSQL')
    def testWithoutIndexSilentDuplicate(self):
        result, attemptsB, blocked = self.runRace(True)
        assert not blocked
        assert not isinstance(result.get('A'), BaseException), result
        assert not isinstance(result.get('B'), BaseException), result
        assert attemptsB.calls == 1
        assert self.countPaths() == 2
