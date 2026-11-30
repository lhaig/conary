"""ClientUpdate.getChildLocalUpdates runs on Python 3.

With installedTroves=None the method used to bind itertools.izip, which Python 3
removed, so every caller on that path died with AttributeError.
"""
import pytest

from conary import trove, versions
from conary.conaryclient import update
from conary.deps import deps


class _Db:
    def __init__(self, newTroves, installed):
        self.newTroves = newTroves
        self.installed = installed

    def getTroves(self, tups, withFiles=True, **kw):
        return [self.newTroves[t] for t in tups]

    def hasTroves(self, tups):
        return [t in self.installed for t in tups]


class _Source:
    def getTroves(self, tups, withFiles=True, **kw):
        assert not tups
        return []


def _client(db):
    client = object.__new__(update.ClientUpdate)
    client.db = db
    client.repos = _Source()
    return client


def _group(child, byDefault):
    ver = versions.VersionFromString('/localhost@rpl:linux/1.0-1-1',
                                     timeStamps=[1000000000.0])
    fl = deps.Flavor()
    grp = trove.Trove('group-a', ver, fl)
    childTup = (child, ver, fl)
    grp.addTrove(*childTup, byDefault=byDefault)
    return ('group-a', ver, fl), grp, childTup


def test_no_updates():
    assert _client(_Db({}, set())).getChildLocalUpdates(_Source(), []) == []


@pytest.mark.parametrize('byDefault, installed, erased', [
    # a by-default child that is not installed is reported as an erase
    (True, False, True), (True, True, False),
    (False, False, False), (False, True, False)])
def test_new_group_children(byDefault, installed, erased):
    grpTup, grp, childTup = _group('foo:runtime', byDefault)
    db = _Db({grpTup: grp}, {childTup} if installed else set())
    job = (grpTup[0], (None, None), (grpTup[1], grpTup[2]), False)
    result = _client(db).getChildLocalUpdates(_Source(), [job])
    expected = []
    if erased:
        expected.append((childTup[0], (childTup[1], childTup[2]),
                         (None, None), False))
    assert result == expected
