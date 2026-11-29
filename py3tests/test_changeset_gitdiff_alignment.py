"""ChangeSet.gitDiff pairs every changed file with its own old file object.

The jobs come out of a set, so their order changed with PYTHONHASHSEED.  A
removed trove ahead of a changed one, or a path-only change (no file
version), used to leave filesNeeded/fileObjects out of step and crash with
``'NoneType' object is not subscriptable``.
"""
import itertools

import pytest

from conary import files, trove, versions
from conary.deps import deps
from conary.repository import changeset

FLAVOR = deps.Flavor()


def _ver(rev):
    return versions.ThawVersion('/localhost@rpl:linux/%d.0:%s-1-1' %
                                (1000 + int(rev[0]), rev))


class _Source:
    """Just enough of a trove source for ChangeSet.gitDiff."""

    def __init__(self):
        self.troves = {}
        self.fileObjs = {}

    def getTroves(self, specs, withFiles=True):
        return [self.troves[x] for x in specs]

    def getFileVersions(self, specs):
        return [self.fileObjs[(x[0], x[1])] for x in specs]

    def getFileVersion(self, pathId, fileId, version):
        return self.fileObjs[(pathId, fileId)]


def _link(tmp_path, name, target, pathId):
    p = tmp_path / name
    if p.is_symlink():
        p.unlink()
    p.symlink_to(target)
    return files.FileFromFilesystem(str(p), pathId, assumeRoot=True)


def _build(tmp_path):
    src = _Source()
    cs = changeset.ChangeSet()

    def addOld(trvName, ver, pathId, path, obj):
        trv = src.troves.setdefault((trvName, ver, FLAVOR),
                                    trove.Trove(trvName, ver, FLAVOR))
        trv.addFile(pathId, path, ver, obj.fileId())
        src.fileObjs[(pathId, obj.fileId())] = obj
        return trv

    # a:gone is removed outright, sorts ahead of everything else
    goneId = b'\x01' * 16
    gone = _link(tmp_path, 'gone', 'x', goneId)
    addOld('a:gone', _ver('1'), goneId, '/gone', gone)
    cs.oldTrove('a:gone', _ver('1'), FLAVOR)

    # b:chg and c:mv are updated to the next version
    def update(trvName, pathId, oldPath, newPath, oldTarget, newTarget,
               fileVer='2'):
        old = _link(tmp_path, trvName + 'o', oldTarget, pathId)
        oldTrv = addOld(trvName, _ver('1'), pathId, oldPath, old)
        new = _link(tmp_path, trvName + 'n', newTarget, pathId)
        newTrv = trove.Trove(trvName, _ver('2'), FLAVOR)
        newTrv.addFile(pathId, newPath, _ver(fileVer), new.fileId())
        trvCs = newTrv.diff(oldTrv)[0]
        cs.newTrove(trvCs)
        cs.addFile(old.fileId(), new.fileId(), new.diff(old))
        return old, new

    update('b:chg', b'\x02' * 16, '/chg', '/chg', 'x', 'y')
    # a path-only change: same fileId, no file version in the changeset
    update('c:mv', b'\x03' * 16, '/mv-old', '/mv-new', 'x', 'x', fileVer='1')
    return cs, src


def _diff(cs, src, jobOrder=None):
    if jobOrder is not None:
        cs.getJobSet = lambda primaries=False: iter(jobOrder)
    return list(cs.gitDiff(src))


def test_path_only_change_has_no_file_version(tmp_path):
    cs, _ = _build(tmp_path)
    changed = {trvCs.getName(): trvCs.getChangedFileList()
               for trvCs in cs.newTroves.values()}
    assert changed['c:mv'][0][3] is None
    assert changed['b:chg'][0][3] is not None


def test_removed_changed_and_renamed_files(tmp_path):
    cs, src = _build(tmp_path)
    out = ''.join(_diff(cs, src))
    assert out == (
        'diff --git a/gone b/gone\n'
        'deleted file mode 120777\n'
        'Binary files /gone and /dev/null differ\n'
        'diff --git a/chg b/chg\n')


@pytest.mark.parametrize('perm', range(6))
def test_job_order_does_not_matter(tmp_path, perm):
    cs, src = _build(tmp_path)
    jobs = sorted(changeset.ChangeSet.getJobSet(cs))
    order = list(itertools.permutations(jobs))[perm]
    expected = ''.join(_diff(cs, src))
    cs2, src2 = _build(tmp_path)
    assert ''.join(_diff(cs2, src2, list(order))) == expected
