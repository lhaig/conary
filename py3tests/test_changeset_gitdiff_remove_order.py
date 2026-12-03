"""ChangeSet.gitDiff lists files removed from a surviving trove in the order
of the trove change set's old-file list (Trove.diff walks the old trove's
files in insertion order), not path order: conary_test/changesettest
testGitDiff expects /text ahead of /binary.
Files of a wholly removed trove have no Py2 order to keep (dict hash order),
so they are listed by path."""
import pytest

from conary import trove
from conary.repository import changeset

from test_changeset_gitdiff_alignment import _Source, _link, _ver, FLAVOR


def _removal(tmp_path, wholeTrove):
    src = _Source()
    cs = changeset.ChangeSet()
    # file-list order is the reverse of path order
    entries = [(b'\x01' * 16, '/zzz'), (b'\x02' * 16, '/aaa')]
    oldTrv = trove.Trove('r:run', _ver('1'), FLAVOR)
    for pathId, path in entries:
        obj = _link(tmp_path, path[1:], 'x', pathId)
        oldTrv.addFile(pathId, path, _ver('1'), obj.fileId())
        src.fileObjs[(pathId, obj.fileId())] = obj
    src.troves[('r:run', _ver('1'), FLAVOR)] = oldTrv
    if wholeTrove:
        cs.oldTrove('r:run', _ver('1'), FLAVOR)
    else:
        newTrv = trove.Trove('r:run', _ver('2'), FLAVOR)
        cs.newTrove(newTrv.diff(oldTrv)[0])
    return cs, src


@pytest.mark.parametrize('wholeTrove, first, second', [
    (False, '/zzz', '/aaa'),    # trove file-list order
    (True, '/aaa', '/zzz'),     # path order
])
def test_removed_files_order(tmp_path, wholeTrove, first, second):
    cs, src = _removal(tmp_path, wholeTrove)
    out = ''.join(cs.gitDiff(src))
    assert out.index(first) < out.index(second)
    assert out.count('deleted file mode') == 2
