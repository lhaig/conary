"""StringVersionStream keeps the Python 2 identity hash, so ordered
collection diffs (troveInfo.clonedFromList) never cancel equal items and
twm rebuilds the new ordering exactly."""
import pytest

from conary import streams, trove
from conary.deps import deps
from conary.versions import ThawVersion, VersionFromString

V10 = ThawVersion("/conary.rpath.com@test:trunk/10:1.2-10")
A = VersionFromString('/localhost@rpl:linux/1.0-1')
B = VersionFromString('/localhost@rpl:linux/1.1-1')
C = VersionFromString('/localhost@rpl:sibling/1.2-1')

CASES = {
    'equal': ([A, C], [A, C]),
    'append': ([A], [A, C]),
    'middle-insert': ([A, C], [A, B, C]),
    'duplicate': ([A], [A, A]),
    'remove': ([A, B, C], [A, C]),
    'empty-to-some': ([], [A, B]),
}


def _vls(versions):
    c = trove.VersionListStream()
    for v in versions:
        c.append(v)
    return c


def _strs(c):
    return [str(x) for x in c]


def test_hash_is_object_hash():
    assert streams.StringVersionStream.__hash__ is object.__hash__
    assert streams.FrozenVersionStream.__hash__ is object.__hash__
    s = streams.StringVersionStream()
    s.set(A)
    assert hash(s) == object.__hash__(s)
    assert {s: 1}[s] == 1


@pytest.mark.parametrize('name', sorted(CASES))
def test_ordered_collection_diff_twm(name):
    oldL, newL = CASES[name]
    old, new = _vls(oldL), _vls(newL)
    diff = new.diff(old)
    target = _vls(oldL)
    if diff is None:
        assert target == new
        return
    target.twm(diff, old)
    assert _strs(target) == _strs(new)
    assert target == new
    # thaw round trip of the result
    assert _strs(trove.VersionListStream(target.freeze())) == _strs(new)


@pytest.mark.parametrize('name', sorted(CASES))
def test_trove_diff_apply(name):
    oldL, newL = CASES[name]
    old = trove.Trove('foo:source', V10, deps.Flavor(), None)
    new = trove.Trove('foo:source', V10, deps.Flavor(), None)
    for v in oldL:
        old.troveInfo.clonedFromList.append(v)
    for v in newL:
        new.troveInfo.clonedFromList.append(v)
    tcs = new.diff(old)[0]
    target = old.copy()
    target.applyChangeSet(tcs, skipIntegrityChecks=True)
    assert list(target.troveInfo.clonedFromList) == list(
        new.troveInfo.clonedFromList)
    assert target.troveInfo == new.troveInfo


@pytest.mark.parametrize('name', sorted(CASES))
def test_troveinfo_relative_twm(name):
    # applyChangeSet above rebuilds troveInfo from the absolute frozen form;
    # this drives the relative TroveInfo diff/twm path that depends on order.
    oldL, newL = CASES[name]
    old = trove.Trove('foo:source', V10, deps.Flavor(), None)
    new = trove.Trove('foo:source', V10, deps.Flavor(), None)
    for v in oldL:
        old.troveInfo.clonedFromList.append(v)
    for v in newL:
        new.troveInfo.clonedFromList.append(v)
    target = trove.TroveInfo(old.troveInfo.freeze())
    target.twm(new.troveInfo.diff(old.troveInfo), target)
    assert _strs(target.clonedFromList) == _strs(new.troveInfo.clonedFromList)
    assert target == new.troveInfo
