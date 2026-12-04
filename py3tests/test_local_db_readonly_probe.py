"""The local database read-only probe must detect a non-writable file.

sqlite lets BEGIN IMMEDIATE succeed on a 0444 file; only a real write
fails, so the probe has to issue a no-op write inside the transaction."""
import os
import shutil
import sqlite3

import pytest

from conary.local import schema, sqldb

ARCHIVE = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'conary_test', 'archive', 'conarydbs')


def _copy(tmp_path, name):
    dst = str(tmp_path / name)
    shutil.copyfile(os.path.join(ARCHIVE, name), dst)
    return dst


def _userVersion(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("PRAGMA user_version").fetchone()[0]
    finally:
        con.close()


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
@pytest.mark.parametrize('fixture', ['conarydb-version-2',
                                     'conarydb-version-19'])
def test_readonly_old_database_reports_too_old(tmp_path, fixture):
    path = _copy(tmp_path, fixture)
    os.chmod(path, 0o444)
    before = open(path, 'rb').read()
    with pytest.raises(sqldb.OldDatabaseSchema):
        sqldb.Database(path)
    # nothing written
    assert open(path, 'rb').read() == before


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
def test_readonly_current_database_opens(tmp_path):
    path = str(tmp_path / 'cur.db')
    db = sqldb.Database(path)
    db.close()
    os.chmod(path, 0o444)
    db = sqldb.Database(path)
    try:
        assert db.db.getVersion().major == schema.VERSION
    finally:
        db.close()


@pytest.mark.parametrize('inmem', [True, False])
def test_writable_database_probe_leaves_no_transaction(tmp_path, inmem):
    path = ':memory:' if inmem else str(tmp_path / 'w.db')
    db = sqldb.Database(path)
    try:
        assert not db.db.dbh.in_transaction
        assert db.db.getVersion().major == schema.VERSION
    finally:
        db.close()
    if not inmem:
        assert _userVersion(path) == 0


def test_writable_old_database_still_migrates(tmp_path):
    path = _copy(tmp_path, 'conarydb-version-19')
    db = sqldb.Database(path)
    try:
        assert db.db.getVersion().major == schema.VERSION
    finally:
        db.close()
