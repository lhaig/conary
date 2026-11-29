"""Places where Python 2 silently ordered unorderable values.

Troves had no ordering in Python 2 (they compared by address), None sorted
below ints, and ``int < None`` was False.
"""
import gzip
import itertools
from types import SimpleNamespace

import pytest

from conary import trove, versions
from conary.build import cook
from conary.deps import deps
from conary.lib import util
from conary.repository import changeset, filecontents
from conary.repository.changeset import ChangedFileTypes
from conary.repository.netrepos import fsrepos

# --- cook._getPathIdGen picks pathIds by (name, version, flavor) ----------

BRANCH = '/test.example.com@ns:1'


def _ver(rev):
    """A version whose timestamp follows the leading upstream number."""
    v = versions.VersionFromString('%s/%s' % (BRANCH, rev))
    v.setTimeStamps([100.0 * int(rev[0])] * len(v.timeStamps()))
    return v


def _comp(name, rev, pathId, fileId):
    t = trove.Trove(name, _ver(rev), deps.Flavor())
    t.addFile(pathId, '/etc/p', _ver(rev), fileId)
    return t


class _Pkg:
    def __init__(self, comps):
        self.comps = comps

    def iterTroveList(self, strongRefs=False, weakRefs=False):
        return iter([c.getNameVersionFlavor() for c in self.comps])


class _Repos:
    def __init__(self, comps):
        self.comps = comps
        self.calls = 0

    def getTroveLeavesByBranch(self, d):
        return {'foo': {_ver('1-1'): [deps.Flavor()]}}

    def getTroves(self, nvfs, withFiles=True):
        self.calls += 1
        if self.calls == 1:
            return [_Pkg(self.comps)]
        return list(self.comps)


MATCH = b'\x11' * 20
OTHER = b'\x22' * 20


def _pick(comps):
    repos = _Repos(comps)
    fileIdsPathMap = {'/etc/p': MATCH}
    ident = cook._getPathIdGen(repos, 'foo:source', _ver('1-1'), None,
                               ['foo'], fileIdsPathMap)
    assert repos.calls == 2
    assert '/etc/p' not in fileIdsPathMap
    return ident.map['/etc/p']


@pytest.mark.parametrize('fileIds, expected', [
    # no component matches the fileId: the first trove in (n,v,f) order
    # keeps the path
    ((OTHER, OTHER), 'a'),
    # both match: the last one in (n,v,f) order overwrites
    ((MATCH, MATCH), 'b'),
    # one matches: it wins whatever its position
    ((MATCH, OTHER), 'a'),
    ((OTHER, MATCH), 'b'),
])
def test_getpathidgen_order_is_name_version_flavor(fileIds, expected):
    pathIds = {'a': b'A' * 16, 'b': b'B' * 16}
    a = _comp('a:runtime', '1-1-1', pathIds['a'], fileIds[0])
    b = _comp('b:runtime', '1-1-1', pathIds['b'], fileIds[1])
    for order in itertools.permutations([a, b]):
        pathId, _, fileId = _pick(list(order))
        assert pathId == pathIds[expected]


def test_getpathidgen_orders_by_version_for_same_name():
    old = _comp('a:runtime', '1-1-1', b'O' * 16, OTHER)
    new = _comp('a:runtime', '2-1-1', b'N' * 16, OTHER)
    for order in itertools.permutations([old, new]):
        assert _pick(list(order))[0] == b'O' * 16


# --- ChangeSet.fileQueueCmp -----------------------------------------------

KEY = b'k' * 36
KEY2 = b'l' * 36
CFG = b'1 file'
REG = b'0 file'


def _entry(name, tag=REG, extra=None):
    return (name, tag, extra if extra is not None else object(), None)


def test_fileQueueCmp_equal_non_pathid_keys_is_minus_one():
    # Python 2 evaluated the old None result as < 0
    assert changeset.ReadOnlyChangeSet.fileQueueCmp(_entry(KEY), _entry(KEY)) == -1


@pytest.mark.parametrize('a, b, expected', [
    (KEY, KEY2, -1),
    (KEY2, KEY, 1),
])
def test_fileQueueCmp_orders_by_name(a, b, expected):
    assert changeset.ReadOnlyChangeSet.fileQueueCmp(_entry(a), _entry(b)) == expected


def test_fileQueueCmp_equal_pathids_conflict():
    with pytest.raises(changeset.PathIdsConflictError):
        changeset.ReadOnlyChangeSet.fileQueueCmp(_entry(b'p' * 16), _entry(b'p' * 16))


def test_bsearch_insert_keeps_first_entry_first():
    first, second = _entry(KEY), _entry(KEY)
    queue = []
    assert util.tupleListBsearchInsert(queue, first,
                                       changeset.ReadOnlyChangeSet.fileQueueCmp)
    assert util.tupleListBsearchInsert(queue, second,
                                       changeset.ReadOnlyChangeSet.fileQueueCmp)
    assert [id(x) for x in queue] == [id(first), id(second)]


# --- merge / reset / _mergeReadOnly with duplicate keys -------------------

def _cs(contents):
    cs = changeset.ChangeSet()
    cs.addFileContents(b'P' * 16, b'F' * 20, ChangedFileTypes.file,
                       filecontents.FromString(contents), False)
    return cs


def _queued(ro):
    return [e[3] for e in ro.fileQueue]


def test_merge_duplicate_keys_first_merged_stays_first():
    ro = changeset.ReadOnlyChangeSet()
    ro.merge(_cs(b'one'))
    ro.merge(_cs(b'two'))
    assert len(ro.csfWrappers) == 2
    assert _queued(ro) == ro.csfWrappers
    name, tag, f, csf = ro._nextFile()
    assert gzip.decompress(f.read()) == b'one'
    assert csf is ro.csfWrappers[0]


def test_reset_duplicate_keys_keeps_wrapper_order():
    ro = changeset.ReadOnlyChangeSet()
    ro.merge(_cs(b'one'))
    ro.merge(_cs(b'two'))
    ro._nextFile()
    ro.reset()
    assert _queued(ro) == ro.csfWrappers


def test_merge_readonly_duplicate_keys_keeps_self_first():
    ro1 = changeset.ReadOnlyChangeSet()
    ro1.merge(_cs(b'one'))
    ro2 = changeset.ReadOnlyChangeSet()
    ro2.merge(_cs(b'two'))
    ro1.merge(ro2)
    assert len(ro1.csfWrappers) == 2
    assert _queued(ro1) == ro1.csfWrappers


NEWER = max(trove.TROVE_VERSION, trove.TROVE_VERSION_1_1) + 1


# --- troveVersion() unset -------------------------------------------------

def _trove_cs_without_version():
    t = trove.Trove('foo:runtime', _ver('1-1-1'), deps.Flavor(),
                    setVersion=False)
    assert t.troveInfo.troveVersion() is None
    trvCs = t.diff(None, absolute=True)[0]
    return trvCs


def test_trove_from_changeset_with_unset_troveversion_is_complete():
    trvCs = _trove_cs_without_version()
    t = trove.Trove(trvCs)
    assert t.troveInfo.troveVersion() is None
    assert t.troveInfo.incomplete() == 0


@pytest.mark.parametrize('tv, incomplete', [
    (trove.TROVE_VERSION, 0),
    (trove.TROVE_VERSION_1_1, 0),
    (NEWER, 1),
])
def test_applychangeset_troveversion_sets_incomplete(tv, incomplete):
    t = trove.Trove('foo:runtime', _ver('1-1-1'), deps.Flavor())
    t.troveInfo.troveVersion.set(tv)
    trvCs = t.diff(None, absolute=True)[0]
    got = trove.Trove(trvCs, skipIntegrityChecks=True)
    assert got.troveInfo.troveVersion() == tv
    assert got.troveInfo.incomplete() == incomplete


# --- fsrepos.checkTroveCompleteness --------------------------------------

class _FakeTrove:
    def __init__(self, tv):
        self.troveInfo = trove.TroveInfo()
        self.troveInfo.sigs.sha1.set(b'x' * 20)
        self.troveInfo.incomplete.set(1)
        if tv is not None:
            self.troveInfo.troveVersion.set(tv)

    def getName(self):
        return 'foo'

    def getVersion(self):
        return _ver('1-1-1')

    def getFlavor(self):
        return deps.Flavor()


def _check(tv):
    # checkTroveCompleteness uses nothing from self
    return fsrepos.FilesystemChangeSetJob.checkTroveCompleteness(
        SimpleNamespace(mirror=True), _FakeTrove(tv))


def test_checktrovecompleteness_newer_schema():
    from conary.repository import errors
    with pytest.raises(errors.TroveSchemaError):
        _check(NEWER)


def test_checktrovecompleteness_unset_troveversion_is_integrity_error():
    from conary.repository import errors
    with pytest.raises(errors.TroveIntegrityError):
        _check(None)
