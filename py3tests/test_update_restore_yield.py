"""FilesystemJob._restore(yieldToOthers=True) never overrides another restore.

With --replace-files, foo:runtime (updated, /bar unchanged) and bar:runtime
(new, also owns /bar) both restore /bar.  Which trove the changeset lists
first is not defined (Py2 dict hash order), so the outcome must not depend on
it: the new owner's restore stands and foo's claim is dropped.
"""
import pytest

from conary.local import update


class FakeFile:
    lsTag = '-'
    hasContents = False
    tags = ()

    def __init__(self, pathId):
        self._pathId = pathId

    def pathId(self):
        return self._pathId


def _job(monkeypatch):
    job = update.FilesystemJob.__new__(update.FilesystemJob)
    job.restores = {}
    job.tagUpdates = {}
    job.removed = []
    job.errors = []
    monkeypatch.setattr(update, 'silentlyShare', lambda a, b: False)
    monkeypatch.setattr(
        job, 'userRemoval',
        lambda name, ver, flv, pathId, **kw: job.removed.append(name),
        raising=False)
    return job


FOO = ('foo:runtime', '1.1', None)
BAR = ('bar:runtime', '1.0', None)


def _restore(job, trove, pathId, **kw):
    job._restore(FakeFile(pathId), '/root/bar', trove, 'msg',
                 contentsOverride=None, overrideInternalConflicts=True,
                 fileId=b'f', **kw)


@pytest.mark.parametrize('order', ['barThenFoo', 'fooThenBar'])
def test_new_owner_wins_in_either_order(monkeypatch, order):
    job = _job(monkeypatch)
    foo = lambda: _restore(job, FOO, b'p1', yieldToOthers=True)
    bar = lambda: _restore(job, BAR, b'p2')
    for step in ((bar, foo) if order == 'barThenFoo' else (foo, bar)):
        step()
    assert job.restores['/root/bar'][4] == BAR
    assert job.removed == ['foo:runtime']
    assert job.errors == []


def test_without_yield_the_later_restore_overrides(monkeypatch):
    job = _job(monkeypatch)
    _restore(job, BAR, b'p2')
    _restore(job, FOO, b'p1')
    assert job.restores['/root/bar'][4] == FOO
    assert job.removed == ['bar:runtime']
