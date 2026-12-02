"""Reports that used to follow set/dict (hash seed) order.

The real GroupPathConflicts, ProcessGroupInfoPackage.parseInfoFile and
Recipe.sourceMap/fetchAllSources are called with their inputs in two
different orders (and, for the subprocess cases, under several hash
seeds); the text must be identical.
"""
import os
import random

import pytest

from conary import versions
from conary.build import errors, packagepolicy, recipe
from conary.build.errors import RecipeFileError
from conary.deps import deps

FLAVOR = deps.parseFlavor('is: x86')


def _tup(name, rev):
    return (name, versions.ThawVersion(
        '/localhost@rpl:linux/%d.0:%s-1-1' % (1000 + int(rev[0]), rev)),
        FLAVOR)


class _Group:
    def getReasonString(self, n, v, f):
        return 'why %s' % n


# 6 troves so that a set/hash order cannot match by chance
TROVES = [_tup('bar:run', '1'), _tup('bar:run', '2'), _tup('foo:run', '1'),
          _tup('foo:run', '2'), _tup('foo:run', '10'), _tup('zed:run', '3')]
SET_A = TROVES[:3]
SET_B = TROVES[3:]


@pytest.mark.parametrize('seed', range(6))
def test_group_path_conflicts_order_is_chosen(seed):
    rng = random.Random(seed)
    sets = [(list(SET_A), ['/a', '/b']), (list(SET_B), ['/c'])]
    groups = [('group-b', sets), ('group-a', [(list(SET_B), ['/c'])])]
    for conflictSet, _ in sets:
        rng.shuffle(conflictSet)
    rng.shuffle(sets)
    rng.shuffle(groups)
    conflicts = dict(groups)
    groupDict = {'group-a': _Group(), 'group-b': _Group()}
    msg = str(errors.GroupPathConflicts(conflicts, groupDict))

    ref = str(errors.GroupPathConflicts(
        {'group-a': [(list(SET_B), ['/c'])],
         'group-b': [(list(SET_A), ['/a', '/b']), (list(SET_B), ['/c'])]},
        groupDict))
    assert msg == ref
    # groups by name, and troves by (name, version string, flavor)
    assert msg.index('group-a:') < msg.index('group-b:')
    first = msg.index('bar:run=/localhost@rpl:linux/1-1-1')
    assert first < msg.index('bar:run=/localhost@rpl:linux/2-1-1')
    assert msg.index('foo:run=/localhost@rpl:linux/10-1-1') < \
        msg.index('foo:run=/localhost@rpl:linux/2-1-1')


class _InfoStub:
    legalKeys = ['PREFERRED_GID', 'USER']
    component = 'group'
    parseError = False

    def __init__(self):
        self.errors = []

    def error(self, msg):
        self.errors.append(msg)


BAD_KEYS = ['ZZZ', 'PREFERRED_UID', 'HOMEDIR', 'UNKNOWN', 'ALPHA', 'MID',
            'AAA']


@pytest.mark.parametrize('legal', [None, ('USER', 'PREFERRED_GID')])
@pytest.mark.parametrize('order', ['file', 'reversed'])
def test_info_file_illegal_keys_in_file_order(tmp_path, order, legal):
    keys = list(BAD_KEYS)
    if order == 'reversed':
        keys.reverse()
    lines = ['%s=x' % k for k in keys]
    if legal:
        lines.insert(2, '%s=1' % legal[0])
        lines.insert(5, '%s=1' % legal[1])
    path = tmp_path / 'broken'
    path.write_text('\n'.join(lines))
    stub = _InfoStub()
    data = packagepolicy.ProcessGroupInfoPackage.parseInfoFile(stub, str(path))
    assert stub.errors == [
        '%s is not is not a valid value for info-broken:group' % k
        for k in keys]
    assert stub.parseError
    assert list(data) == [l.split('=')[0] for l in lines]


def test_info_file_unparseable(tmp_path):
    path = tmp_path / 'broken'
    path.write_text('ZZZ=1\ntrash')
    stub = _InfoStub()
    packagepolicy.ProcessGroupInfoPackage.parseInfoFile(stub, str(path))
    assert stub.errors == ["Unable to parse info file for 'info-broken:group'"]


class _RecipeStub:
    sourceMap = recipe.Recipe.sourceMap
    fetchAllSources = recipe.Recipe.fetchAllSources

    def __init__(self):
        self.sourcePathMap = {}
        self.pathConflicts = {}


def _conflict_message(paths):
    stub = _RecipeStub()
    for p in paths:
        stub.sourceMap(p)
    with pytest.raises(RecipeFileError) as err:
        stub.fetchAllSources()
    return str(err.value)


@pytest.mark.parametrize('order', [
    ['foo', 'http://localhost/foo', 'ftp://h/foo', 'x/bar',
     'http://localhost/bar', 'https://h/bar'],
    ['x/bar', 'foo', 'http://localhost/bar', 'http://localhost/foo',
     'https://h/bar', 'ftp://h/foo'],
])
def test_source_conflicts_follow_appearance_order(order, monkeypatch):
    monkeypatch.setattr(os.path, 'exists', lambda p: False)
    msg = _conflict_message(order)
    names = msg.split(':\n   ', 1)[1].split('\n   ')
    # each basepath group in order of appearance, groups ordered by the
    # first appearance of their basepath
    seen = {}
    for p in order:
        seen.setdefault(os.path.basename(p), []).append(p)
    expected = [p for group in seen.values() if len(group) > 1
                for p in group]
    assert names == expected
