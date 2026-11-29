"""The update download thread owns the database connection it opens.

sqlite3 in Python 3 refuses use from a thread other than the creator;
the vendored Python 2 binding did not.  _createAllCs opens a Database in
the download thread, so it must close it there too.
"""
import gc
import queue
import sys
import threading
import types

import pytest

from conary.conaryclient import update
from conary.dbstore import sqlite_drv
from conary.local import database


class _Boom(Exception):
    pass


@pytest.fixture
def dbroot(tmp_path):
    root = str(tmp_path)
    # create the database in the main thread, as the client does
    db = database.Database(root, '/var/lib/conarydb')
    db.db  # force the connection
    db.close()
    return root


@pytest.fixture
def idents(monkeypatch):
    """Record (event, thread ident) for every sqlite connect and close."""
    events = []
    for name in ('connect', 'close'):
        orig = getattr(sqlite_drv.Database, name)

        def wrapper(self, *a, _orig=orig, _name=name, **kw):
            if _name == 'close' and not getattr(self, 'dbh', None):
                return _orig(self, *a, **kw)
            events.append((_name, id(self), threading.get_ident()))
            return _orig(self, *a, **kw)
        monkeypatch.setattr(sqlite_drv.Database, name, wrapper)
    return events


@pytest.fixture
def unraisable(monkeypatch):
    seen = []
    monkeypatch.setattr(sys, 'unraisablehook', lambda u: seen.append(u))
    return seen


class _FakeClient:
    def __init__(self, createCs):
        self._createCs = createCs
        self.updateCallback = types.SimpleNamespace(
            setAbortEvent=lambda ev: None,
            setChangesetHunk=lambda i, n: None)

    def createRepos(self, db, cfg):
        return None


def _run(root, createCs, jobs):
    cfg = types.SimpleNamespace(root=root, dbPath='/var/lib/conarydb')
    uJob = types.SimpleNamespace(
        troveSource=types.SimpleNamespace(db=None))
    q = queue.Queue(5)
    stop = threading.Event()
    client = _FakeClient(createCs)
    t = threading.Thread(target=update.ClientUpdate._createAllCs,
                         args=(client, q, jobs, uJob, cfg, stop))
    t.start()
    items = []
    while True:
        item = q.get(True, 10)
        if item is None:
            break
        items.append(item)
        if item[0]:
            break
    return t, stop, uJob, items


def _finish(t, stop, uJob):
    # what applyUpdateJob does: signal, join, then updJob.close()
    stop.set()
    t.join(20)
    assert not t.is_alive()
    database.UpdateJob.close(types.SimpleNamespace(
        lzCache=types.SimpleNamespace(release=lambda: None),
        closeDatabase=True, troveSource=uJob.troveSource,
        searchSource=None))
    gc.collect()


def test_reproduce_cross_thread_close(dbroot):
    """The failure mode: opened in one thread, closed in another."""
    db = database.Database(dbroot, '/var/lib/conarydb')
    opened, release = threading.Event(), threading.Event()

    def owner():
        db.db
        opened.set()
        release.wait(10)
        db.close()

    t = threading.Thread(target=owner)
    t.start()
    assert opened.wait(10)
    with pytest.raises(sqlite_drv.sqlite3.ProgrammingError,
                       match='same thread'):
        db.db.db.dbh.close()
    release.set()
    t.join(10)


@pytest.mark.parametrize('failing', [False, True])
def test_download_thread_closes_its_own_connection(dbroot, idents,
                                                   unraisable, failing):
    def createCs(repos, db, job, uJob):
        db.db  # touch the connection in the download thread
        if failing:
            raise _Boom('download failed')
        return 'cs-%s' % job

    t, stop, uJob, items = _run(dbroot, createCs, ['a', 'b'])
    if failing:
        assert items[0][0] is True and items[0][1][0] is _Boom
    else:
        assert [i[1] for i in items] == ['cs-a', 'cs-b']
    _finish(t, stop, uJob)

    assert unraisable == []
    opened = {(e[1], e[2]) for e in idents if e[0] == 'connect'}
    closed = {(e[1], e[2]) for e in idents if e[0] == 'close'}
    assert opened, 'download thread never opened a connection'
    assert opened == closed
    assert all(ident != threading.get_ident() for _, ident in opened)


def test_main_thread_reopens_after_thread_close(dbroot):
    def createCs(repos, db, job, uJob):
        db.db
        return job

    t, stop, uJob, _ = _run(dbroot, createCs, ['a'])
    stop.set()
    t.join(20)
    # later main-thread use lazily opens a connection the main thread owns
    db = uJob.troveSource.db
    assert db.db.db.dbh is not None
    db.close()
