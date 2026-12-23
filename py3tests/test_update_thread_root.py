"""The update download thread keeps its own root while the main thread
is chrooted.

os.chroot moves the root of every thread that shares it, so rpm's chroot
while a capsule is installed (or a user lookup in files._chrootTo) hid the
download thread's temporary directory.  The thread now unshares its root
and working directory first; where that is refused and the main thread
may chroot, the update is not threaded.
"""
import errno
import os
import subprocess
import sys
import threading
import types

import pytest

from conary import files
from conary.callbacks import UpdateCallback
from conary.conaryclient import update
from conary.lib import util
from conary.local import database
import conary_test

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CLONE_FS = 0x200


def _client(root, dbPath, createCs, applyCs, capsuleTypes=()):
    """A ClientUpdate with two jobs that runs the real _applyUpdateL."""
    client = update.ClientUpdate.__new__(update.ClientUpdate)
    client.cfg = types.SimpleNamespace(root=root, dbPath=dbPath,
                                       threaded=True, downloadFirst=False)
    client.db = types.SimpleNamespace(getTransactionCounter=lambda: 0,
                                      close=lambda: None)
    client.updateCallback = UpdateCallback()
    client._validateJob = lambda jobs: None
    client.getRepos = lambda: None
    client.repos = None
    client.createRepos = lambda db, cfg: None
    client._createCs = createCs
    client._applyCs = applyCs
    uJob = types.SimpleNamespace(
        getTransactionCounter=lambda: 0,
        getJobs=lambda: [[('a', (None, None), (None, None), False)],
                         [('b', (None, None), (None, None), False)]],
        iterCapsuleTypes=lambda: iter(capsuleTypes),
        hasJobPreScriptsOrder=lambda: True,
        getChangesetsDownloaded=lambda: False,
        troveSource=types.SimpleNamespace(db=None))
    return client, uJob


def _makeDb(root, dbPath):
    db = database.Database(root, dbPath)
    db.db  # create it
    db.close()


# -- the real thing: needs a real chroot -----------------------------------

def chrootScenario(base):
    """Run in a subprocess: the main thread applies job 0 inside a chroot
    while the download thread creates a temporary file for job 1."""
    hostRoot = os.path.join(base, 'db')
    newRoot = os.path.join(base, 'newroot')
    tmpDir = os.path.join(base, 'tmp')
    for path in (hostRoot, newRoot, tmpDir):
        os.mkdir(path)
    _makeDb(hostRoot, '/var/lib/conarydb')
    util.settempdir(tmpDir)

    inChroot, downloaded = threading.Event(), threading.Event()
    seeded = []

    def lookup(name):
        if not seeded:
            seeded.append(1)
            return ('root', 'x', 0)
        inChroot.set()
        assert not os.path.exists(tmpDir), 'main thread is not chrooted'
        assert downloaded.wait(30), 'download thread did not finish'
        return ('bob', 'x', 1000)
    cache = files.UserGroupIdCache('user', lookup, None)

    def createCs(repos, db, job, uJob):
        if job[0][0] == 'b':
            assert inChroot.wait(30), 'main thread never chrooted'
            try:
                fd, path = util.mkstemp(suffix='.ccs')
                os.close(fd)
                assert os.path.exists(path)
            finally:
                downloaded.set()
        return job[0][0]

    applied = []

    def applyCs(cs, uJob, **kwargs):
        if cs == 'a':
            assert cache.lookupName(newRoot, 'bob') == 1000
        applied.append(cs)

    client, uJob = _client(hostRoot, '/var/lib/conarydb', createCs, applyCs)
    # the lookup's root is what the main thread chroots into
    client.cfg.root = newRoot
    client._createAllCs = _withDbRoot(client, hostRoot)
    client._applyUpdateL(uJob)
    assert applied == ['a', 'b'], applied
    assert os.path.isdir(tmpDir), 'main thread did not leave the chroot'
    print('interleaved')


def _withDbRoot(client, dbRoot):
    """cfg.root is the chroot target; the database lives in dbRoot."""
    def createAllCs(q, allJobs, uJob, cfg, stopSelf):
        cfg = types.SimpleNamespace(root=dbRoot, dbPath=cfg.dbPath)
        update.ClientUpdate._createAllCs(client, q, allJobs, uJob, cfg,
                                         stopSelf)
    return createAllCs


def _whyNoRealChroot():
    try:
        conary_test.requireChroot()
    except conary_test.ChrootError:
        return 'needs CAP_SYS_CHROOT'
    if os.getuid() != 0:
        return 'needs uid 0 for the chrooted user lookup'
    refused = []

    def probe():
        try:
            os.unshare(os.CLONE_FS)
        except (AttributeError, OSError) as e:
            refused.append(e)
    t = threading.Thread(target=probe)
    t.start()
    t.join(30)
    if refused:
        return 'unshare(CLONE_FS) is refused here: %s' % refused[0]
    return None


def test_download_survives_chroot_in_main_thread(tmp_path):
    why = _whyNoRealChroot()
    if why:
        pytest.skip(why)
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join(
        [ROOT, os.path.join(ROOT, 'testharness'), HERE])
    r = subprocess.run(
        [sys.executable, '-c', 'import sys, test_update_thread_root as t; '
         't.chrootScenario(sys.argv[1])', str(tmp_path)],
        env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert r.stdout.strip().endswith('interleaved')


# -- the mechanism, without privileges -------------------------------------

class Run:
    """_applyUpdateL with a faked unshare and uid; records what ran where."""

    def __init__(self, tmp_path, monkeypatch, uid=0, root=None,
                 capsuleTypes=(), unshare=lambda n: None):
        dbRoot = str(tmp_path)
        dbPath = '/var/lib/conarydb'
        _makeDb(dbRoot, dbPath)
        if root == '/':
            dbPath = dbRoot + dbPath
        # thread objects, not idents: an ident is reused after the probe ends
        self.main = threading.current_thread()
        self.events = []
        self.unshares = 0

        def fakeUnshare(flags):
            self.events.append(('unshare', threading.current_thread(), flags))
            self.unshares += 1
            unshare(self.unshares)

        monkeypatch.setattr(os, 'getuid', lambda: uid)
        monkeypatch.setattr(os, 'CLONE_FS', CLONE_FS, raising=False)
        monkeypatch.setattr(os, 'unshare', fakeUnshare, raising=False)

        realDatabase = database.Database

        def openDb(*args, **kwargs):
            self.record('database')
            return realDatabase(*args, **kwargs)
        monkeypatch.setattr(database, 'Database', openDb)

        def createCs(repos, db, job, uJob):
            self.record('createCs')
            return job[0][0]

        self.client, self.uJob = _client(
            root or dbRoot, dbPath, createCs,
            lambda cs, uJob, **kwargs: self.record('apply'), capsuleTypes)
        self.client.createRepos = lambda db, cfg: self.record('createRepos')

    def record(self, what):
        self.events.append((what, threading.current_thread(), None))

    def apply(self):
        self.client._applyUpdateL(self.uJob)

    def threads(self, what):
        return {e[1] for e in self.events if e[0] == what}

    def threaded(self):
        return self.main not in self.threads('createCs')


def test_download_thread_unshares_first(tmp_path, monkeypatch):
    run = Run(tmp_path, monkeypatch)
    run.apply()

    assert run.threaded()
    (download,) = run.threads('createRepos')
    mine = [(e[0], e[2]) for e in run.events if e[1] == download]
    assert mine[:3] == [('unshare', CLONE_FS), ('database', None),
                        ('createRepos', None)]
    # unsharing is permanent, so the main thread must never do it
    assert run.main not in run.threads('unshare')
    assert len([e for e in run.events if e[0] == 'apply']) == 2


def _refuse(n):
    raise PermissionError(errno.EPERM, 'Operation not permitted')


@pytest.mark.parametrize('uid,capsules', [(0, ()), (1000, ('rpm',))])
def test_refused_unshare_is_not_threaded(tmp_path, monkeypatch, uid,
                                         capsules):
    run = Run(tmp_path, monkeypatch, uid=uid, capsuleTypes=capsules,
              unshare=_refuse)
    run.apply()

    assert run.threads('createCs') == {run.main}
    assert run.threads('apply') == {run.main}
    assert run.threads('database') == set()
    assert run.main not in run.threads('unshare')


@pytest.mark.parametrize('missing', ['unshare', 'CLONE_FS'])
def test_missing_unshare_is_not_threaded(tmp_path, monkeypatch, missing):
    run = Run(tmp_path, monkeypatch)
    monkeypatch.delattr(os, missing)
    run.apply()

    assert run.threads('createCs') == {run.main}
    assert run.threads('database') == set()


@pytest.mark.parametrize('uid,root', [(0, '/'), (1000, None)])
def test_stays_threaded_where_main_cannot_chroot(tmp_path, monkeypatch, uid,
                                                 root):
    run = Run(tmp_path, monkeypatch, uid=uid, root=root, unshare=_refuse)
    run.apply()

    assert run.threaded()


def test_unshare_failing_in_download_thread_is_raised(tmp_path, monkeypatch):
    def secondFails(n):
        # the probe succeeds, the download thread is refused
        if n > 1:
            _refuse(n)

    run = Run(tmp_path, monkeypatch, unshare=secondFails)
    with pytest.raises(PermissionError):
        run.apply()

    assert run.unshares == 2
    for what in ('database', 'createRepos', 'createCs', 'apply'):
        assert run.threads(what) == set(), what
