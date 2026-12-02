"""Messages and walks that used to follow set/dict (hash seed) order.

Python 2 iterated str keys in a fixed hash order, so the order of these
messages never changed between runs.  Python 3 randomises str and bytes
hashes per process, so the order must be chosen in the code.

The conary_test cases below fail on the seeds listed without the fix
(found by sweeping PYTHONHASHSEED 0..10 and confirmed by reverting each
fix), and must pass on all of them.
"""
import os
import subprocess
import sys

import pytest

from conary import versions
from conary.conaryclient import update
from conary.deps import deps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLAVOR = deps.parseFlavor('is: x86')


def _ver(rev, branch='linux'):
    return versions.ThawVersion('/localhost@rpl:%s/%d.0:%s-1-1' %
                                (branch, 1000 + int(rev[0]), rev))


def _tup(rev, name='foo:run'):
    return (name, _ver(rev), FLAVOR)


EXPECTED = '''\
Updating would install older versions of the following packages.  This means that the installed version on the system is not available in the repository.  To override, specify the version explicitly.

foo:run
    Available versions
        localhost@rpl:linux/1.1-1-1[is: x86]
    Installed versions
        localhost@rpl:linux/1-1-1[is: x86]
        localhost@rpl:linux/2-1-1[is: x86]

zzz:run
    Available versions
        localhost@rpl:linux/3-1-1[is: x86]
    Installed versions
        localhost@rpl:linux/4-1-1[is: x86]
'''


@pytest.mark.parametrize('flip', [False, True])
def test_downgrade_error_is_ordered(flip):
    local = [_tup('1'), _tup('2')]
    repo = [_tup('1.1')]
    items = [((('foo:run', None, None), 'localhost@rpl:linux'),
              (local, repo)),
             ((('zzz:run', None, None), 'localhost@rpl:linux'),
              ([_tup('4', 'zzz:run')], [_tup('3', 'zzz:run')]))]
    if flip:
        items.reverse()
        local.reverse()
    err = update.DowngradeError(dict(items))
    assert str(err) == EXPECTED


CASES = [
    ('conary_test/cvctest/buildtest/packagepolicytest.py::ComponentTest::'
     'testComponentPackageSpecDepLoop', (1, 4)),
    ('conary_test/cvctest/shadowtest.py::ShadowTest::'
     'testReShadowBinaryGroupWithVersions', (0, 2)),
    ('conary_test/redirecttest.py::RedirectTest::testDoubleRedirect', (0, 1)),
    ('conary_test/updatetest.py::UpdateTest::testUpdateMirrorOutOfDate',
     (2, 4)),
    ('conary_test/cvctest/buildtest/grouptest.py::'
     'GroupTest::testAddAllCreatesConflict', (0, 1)),
    ('conary_test/cvctest/buildtest/grouptest.py::'
     'GroupTest::testAddGroupConflicts', (0, 1, 5)),
    ('conary_test/cvctest/buildtest/grouptest.py::'
     'GroupTest::testAddGroupCreatesConflict', (0, 1, 5)),
    ('conary_test/cvctest/buildtest/grouptest.py::'
     'GroupTest::testDepResolveCreatesConflict', (0, 1, 5)),
    ('conary_test/cvctest/buildtest/grouptest.py::'
     'GroupTest::testDepResolveCreatesConflictMultiDeps', (0, 1, 5)),
    ('conary_test/cvctest/buildtest/grouptest.py::'
     'GroupTest::testDepResolveCreatesConflictMultiDepsDebug', (0, 1, 5)),
    ('conary_test/cvctest/buildtest/grouptest.py::'
     'GroupTest::testReplaceCreatesConflict', (2, 3)),
    ('conary_test/cvctest/sourcetest.py::SourceTest::'
     'testSourceFileConflict', (1, 2)),
    ('conary_test/cvctest/buildtest/packagepolicytest.py::UserGroupInfoTest::'
     'testBadGroupInfoContents', (0, 1)),
]


@pytest.mark.parametrize('node,seed', [
    pytest.param(node, seed, id='%s-seed%d' % (node.rsplit('::', 1)[1], seed))
    for node, seeds in CASES for seed in seeds])
def test_conary_test_under_seed(node, seed):
    env = dict(os.environ, PYTHONHASHSEED=str(seed))
    proc = subprocess.run(
        [sys.executable, '-bb', '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
         '--timeout=120', node],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert proc.returncode == 0, proc.stdout[-3000:]
