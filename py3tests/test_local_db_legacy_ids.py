"""Legacy local databases stored binary fileIds and pathIds with the TEXT
storage class (the Py2 driver bound str).  The column affinity is NUMERIC
(declared BINARY), so a TEXT value stays TEXT, never equals a BLOB bind and
cannot be decoded as UTF-8.  The migrations must read and write them as
bytes without losing rows."""
import os
import shutil
import sqlite3

import pytest

from conary import dbstore, files
from conary.deps import deps
from conary.local import schema, sqldb

ARCHIVE = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'conary_test', 'archive', 'conarydbs')

# invalid UTF-8 on purpose
OLD_FILEID = bytes(range(200, 220))
OLD_PATHID = bytes(range(180, 196))


def _rawRows(path):
    con = sqlite3.connect(path)
    con.text_factory = bytes
    try:
        return con.execute(
            "SELECT instanceId, typeof(fileId), CAST(fileId AS BLOB), "
            "typeof(pathId), CAST(pathId AS BLOB), stream "
            "FROM DBTroveFiles ORDER BY streamId").fetchall()
    finally:
        con.close()


def _depFile(pathId):
    f = files.RegularFile(pathId)
    f.inode.perms.set(0o755)
    f.inode.mtime.set(1)
    f.inode.owner.set('root')
    f.inode.group.set('root')
    f.contents = files.RegularFileStream()
    f.contents.size.set(3)
    f.contents.sha1.set(b'\x01' * 20)
    f.flags.set(0)
    f.requires.set(deps.parseDep('trove: foo:lib'))
    return f


def _legacyV9(tmp_path):
    """A v9 database whose DBTroveFiles ids are TEXT, as the old driver
    wrote them: one file with deps (MigrateTo_10 rewrites it, the fileId
    below is stale) and one without (skipped)."""
    path = str(tmp_path / 'legacy.db')
    db = dbstore.connect(path, driver='sqlite')
    db.loadSchema()
    schema.createDBTroveFiles(db)
    schema.createTroveInfo(db)
    db.setVersion(9)
    db.commit()
    db.close()

    withDeps = _depFile(OLD_PATHID)
    plain = files.RegularFile(OLD_PATHID[::-1])
    plain.inode.perms.set(0o644)
    plain.inode.mtime.set(1)
    plain.inode.owner.set('root')
    plain.inode.group.set('root')
    plain.contents = files.RegularFileStream()
    plain.contents.size.set(1)
    plain.contents.sha1.set(b'\x02' * 20)
    plain.flags.set(0)
    plainFileId = bytes(range(100, 120))

    con = sqlite3.connect(path)
    for instanceId, pathId, fileId, f in (
            (1, OLD_PATHID, OLD_FILEID, withDeps),
            (2, OLD_PATHID[::-1], plainFileId, plain)):
        con.execute(
            "INSERT INTO DBTroveFiles (pathId, versionId, path, fileId, "
            "instanceId, isPresent, stream) VALUES "
            "(CAST(x'%s' AS TEXT), 0, ?, CAST(x'%s' AS TEXT), ?, 1, ?)"
            % (pathId.hex(), fileId.hex()),
            ('/p%d' % instanceId, instanceId, f.freeze()))
    con.execute("INSERT INTO TroveInfo (instanceId, infoType, data) "
                "VALUES (1, ?, x'00')", (9,))
    con.commit()
    con.close()
    return path, withDeps, plain, plainFileId


def test_legacy_fixture_really_is_text(tmp_path):
    path, _, _, _ = _legacyV9(tmp_path)
    assert [r[1] for r in _rawRows(path)] == [b'text', b'text']
    assert [r[3] for r in _rawRows(path)] == [b'text', b'text']


def test_migrate10_rewrites_text_fileids(tmp_path):
    path, withDeps, plain, plainFileId = _legacyV9(tmp_path)
    before = _rawRows(path)
    db = dbstore.connect(path, driver='sqlite')
    try:
        db.loadSchema()
        assert schema.MigrateTo_10(db).migrate() == 10
        db.commit()
    finally:
        db.close()
    after = _rawRows(path)

    # no rows lost, same instances
    assert [r[0] for r in after] == [r[0] for r in before]
    # the rewrite must have matched the TEXT-valued row (data-loss check)
    assert after[0][2] == withDeps.fileId()
    assert after[0][2] != OLD_FILEID
    assert after[0][5] == withDeps.freeze()
    # the skipped row is untouched
    assert after[1][2] == plainFileId
    assert after[1][5] == before[1][5]
    # signatures of the changed trove were dropped
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT count(*) FROM TroveInfo").fetchone()[0] == 0
    finally:
        con.close()


def test_migrate20_copy_converts_ids_to_blob(tmp_path):
    path = str(tmp_path / 'v19.db')
    shutil.copyfile(os.path.join(ARCHIVE, 'conarydb-version-19'), path)
    before = _rawRows(path)
    assert any(r[1] == b'text' for r in before)
    db = sqldb.Database(path)
    db.close()
    after = _rawRows(path)
    assert len(after) == len(before)
    # same ids, byte for byte, now all stored as BLOB
    assert [(r[0], r[2], r[4]) for r in after] == \
        [(r[0], r[2], r[4]) for r in before]
    assert {r[1] for r in after} == {b'blob'}
    assert {r[3] for r in after} == {b'blob'}


@pytest.mark.parametrize('name', ['conarydb-version-2', 'conarydb-version-3',
                                  'conarydb-version-11',
                                  'conarydb-version-19'])
def test_archive_migration_keeps_all_files_readable(tmp_path, name):
    path = str(tmp_path / name)
    shutil.copyfile(os.path.join(ARCHIVE, name), path)
    con = sqlite3.connect(path)
    count = con.execute("SELECT count(*) FROM DBTroveFiles").fetchone()[0]
    con.close()
    db = sqldb.Database(path)
    try:
        assert db.db.getVersion().major == schema.VERSION
        cu = db.db.cursor()
        cu.execute("SELECT pathId, fileId FROM DBTroveFiles")
        rows = cu.fetchall()
        assert len(rows) == count
        for pathId, fileId in rows:
            assert isinstance(pathId, bytes) and len(pathId) == 16
            assert isinstance(fileId, bytes) and len(fileId) == 20
    finally:
        db.close()
