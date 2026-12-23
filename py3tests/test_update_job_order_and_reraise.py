"""Order and re-raise guarantees in conaryclient.update.ClientUpdate.

* _applyUpdateL re-raises the exception instance the download thread queued
  (sys.exc_info()), keeping its type, message, attributes and traceback.
* _mergeGroupChanges walks localUpdates in sorted order even though the jobs
  hold None versions (compat.noneFirstKey).  Limit: None-first versus
  None-last is not observable there, because the loop body skips any job with
  a None version.
* updateChangeSet reports InstallPathConflicts in a deterministic order
  whatever order the jobs arrive in (hash-seed independence).
"""
import itertools
import sys
import traceback
import types

import pytest

from conary import versions
from conary.conaryclient import update
from conary.deps import deps


def _client(**attrs):
    fake = object.__new__(update.ClientUpdate)
    fake.updateCallback = None
    for k, v in attrs.items():
        setattr(fake, k, v)
    return fake


# ---------------------------------------------------------------- re-raise

class WorkerError(Exception):
    """Two-argument __init__: type(instance)(instance) would fail."""

    def __init__(self, what, code):
        Exception.__init__(self, what)
        self.what = what
        self.code = code


def test_applyUpdateL_reraises_worker_exception_instance():
    raised = []

    def failing_download_step():
        err = WorkerError('download broke', 42)
        raised.append(err)
        raise err

    def createAllCs(q, allJobs, uJob, cfg, stop):
        try:
            failing_download_step()
        except WorkerError:
            q.put((True, sys.exc_info()))

    db = types.SimpleNamespace(getTransactionCounter=lambda: 7,
                               close=lambda: None)
    cfg = types.SimpleNamespace(root='/', threaded=True, downloadFirst=False)
    fake = _client(db=db, cfg=cfg, repos=None,
                   _validateJob=lambda jobs: None,
                   getRepos=lambda: None,
                   _createAllCs=createAllCs)
    uJob = types.SimpleNamespace(
        getTransactionCounter=lambda: 7,
        getJobs=lambda: [[('a', (None, None), (None, None), True)],
                         [('b', (None, None), (None, None), True)]],
        getChangesetsDownloaded=lambda: False,
        hasJobPreScriptsOrder=lambda: True,
        iterCapsuleTypes=lambda: [])

    with pytest.raises(WorkerError) as excinfo:
        update.ClientUpdate._applyUpdateL(fake, uJob)

    assert len(raised) == 1
    assert excinfo.value is raised[0]
    assert type(excinfo.value) is WorkerError
    assert str(excinfo.value) == 'download broke'
    assert (excinfo.value.what, excinfo.value.code) == ('download broke', 42)
    names = [f.name for f in traceback.extract_tb(excinfo.tb)]
    assert 'failing_download_step' in names


# --------------------------------------------------- InstallPathConflicts

BRANCH = '/localhost@rpl:linux/'
V1 = versions.VersionFromString(BRANCH + '1.0-1-1')
V2 = versions.VersionFromString(BRANCH + '2.0-1-1')
F86 = deps.parseFlavor('is: x86')
F64 = deps.parseFlavor('is: x86_64')

# sort key is (asString, formatFlavor): 1.0/x86, 1.0/x86_64, 2.0/x86
JOB_A = ('foo', (None, None), (V1, F86), True)
JOB_B = ('foo', (None, None), (V1, F64), True)
JOB_C = ('foo', (None, None), (V2, F86), True)


class _NeverCompatible:
    def compatibleWith(self, other):
        return False


def _fakeTrove():
    return types.SimpleNamespace(
        getPathHashes=lambda: _NeverCompatible(),
        troveInfo=types.SimpleNamespace(
            capsule=types.SimpleNamespace(type=lambda: '')))


def _conflict_client(jobs):
    fake = _client(cfg=types.SimpleNamespace(keepRequired=False),
                   db=None, repos=None,
                   getSearchSource=lambda **kw: object(),
                   _updateChangeSet=lambda *a, **kw: list(jobs),
                   _validateJob=lambda jobSet: None)
    requested = []

    def getTroves(tups, withFiles=True):
        requested.append(list(tups))
        return [_fakeTrove() for _ in tups]

    uJob = types.SimpleNamespace(
        getTroveSource=lambda: types.SimpleNamespace(getTroves=getTroves),
        setSearchSource=lambda s: None)
    return fake, uJob, requested


@pytest.mark.parametrize('order', list(itertools.permutations(
    [JOB_A, JOB_B, JOB_C])))
def test_install_path_conflicts_order_is_deterministic(order):
    fake, uJob, requested = _conflict_client(order)
    with pytest.raises(update.InstallPathConflicts) as excinfo:
        update.ClientUpdate.updateChangeSet(
            fake, itemList=[], updateJob=uJob, resolveDeps=False,
            split=False, keepRequired=False, checkPathConflicts=True)
    a, b, c = JOB_A[2], JOB_B[2], JOB_C[2]
    assert requested == [[('foo', V1, F86), ('foo', V1, F64),
                          ('foo', V2, F86)]]
    assert excinfo.value.conflicts == {'foo': [(b, a), (c, a), (c, b)]}
    assert str(excinfo.value) == (
        'Troves being installed appear to conflict:\n'
        '   foo -> '
        '/localhost@rpl:linux/1.0-1-1[is: x86_64]->'
        '/localhost@rpl:linux/1.0-1-1[is: x86] '
        '/localhost@rpl:linux/2.0-1-1[is: x86]->'
        '/localhost@rpl:linux/1.0-1-1[is: x86] '
        '/localhost@rpl:linux/2.0-1-1[is: x86]->'
        '/localhost@rpl:linux/1.0-1-1[is: x86_64]')


# ------------------------------------------------------- localUpdates sort

class _Sentinel(Exception):
    pass


F = deps.parseFlavor('is: x86')
OLD_BAR = versions.VersionFromString('/localhost@rpl:linux/1.0-1-1')
NEW_BAR = versions.VersionFromString('/localhost@rpl:linux/2.0-1-1')
OLD_FOO = versions.VersionFromString('/localhost@rpl:linux/3.0-1-1')
NEW_FOO = versions.VersionFromString('/localhost@rpl:other/4.0-1-1')
AVAIL = versions.VersionFromString('/localhost@rpl:linux/9.0-1-1')


def _merge_client(localUpdates):
    referencedStrong = {('bar', OLD_BAR, F)}
    db = types.SimpleNamespace(
        hasTroves=lambda l: [False] * len(l),
        db=types.SimpleNamespace(
            getCompleteTroveSet=lambda names: (set(), set(),
                                               referencedStrong, set())),
        getPathHashesForTroveList=lambda l: [None] * len(l),
        trovesArePinned=lambda l: (_ for _ in ()).throw(_Sentinel()))
    return _client(db=db, cfg=None, repos=None,
                   getPrimaryLocalUpdates=lambda names: list(localUpdates),
                   getChildLocalUpdates=lambda *a, **kw: [])


def _merge_ujob():
    troveSource = types.SimpleNamespace(
        hasTroves=lambda l: [False] * len(l),
        getTrove=lambda *a, **kw: None)
    return types.SimpleNamespace(getSearchSource=lambda: object(),
                                 getTroveSource=lambda: troveSource)


def test_merge_group_changes_walks_local_updates_sorted(monkeypatch):
    install = ('foo', (None, None), (AVAIL, F), False)
    erase = ('foo', (OLD_FOO, F), (None, None), False)
    upd_foo = ('foo', (OLD_FOO, F), (NEW_FOO, F), False)
    upd_bar = ('bar', (OLD_BAR, F), (NEW_BAR, F), False)
    # deliberately unsorted: foo before bar, None-bearing jobs interleaved
    localUpdates = [upd_foo, install, erase, upd_bar]

    seen = []
    orig = update.log.lowlevel

    def record(msg, *args):
        if msg.endswith('local update: %s'):
            seen.append((msg, args[0]))
        return orig(msg, *args)
    monkeypatch.setattr(update.log, 'lowlevel', record)

    closure = {('foo', (None, None), (AVAIL, F), True),
               ('bar', (None, None), (AVAIL, F), True)}
    fake = _merge_client(localUpdates)
    with pytest.raises(_Sentinel):
        update.ClientUpdate._mergeGroupChanges(
            fake, _merge_ujob(), primaryJobList=[],
            transitiveClosure=closure, redirectHack={}, recurse=False,
            ineligible=set(), checkPrimaryPins=False,
            installedPrimaries=set())

    assert seen == [
        ('reworking same-branch local update: %s', upd_bar),
        ('local update: %s', upd_foo)]
