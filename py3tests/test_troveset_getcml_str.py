"""IncludeAction.getCML yields str lines that cml.CML.parse accepts."""
import io

import pytest

from conary import trove
from conary.conaryclient import cml, troveset

NVF = ('foo:cml', 'ignored-version', 'ignored-flavor')
RAW = [b'# a comment\n', b'search foo=/localhost@rpl:1\n',
       b'install bar\n', b'# caf\xc3\xa9\n']


class FakeCache:
    def __init__(self, cached=None, repos=None):
        self.store = {} if cached is None else dict(cached)
        self.repos = repos

    def getCachedFile(self, key):
        return self.store.get(key)

    def cacheFile(self, key, contents):
        self.store[key] = contents

    def getRepos(self):
        return self.repos


class FakeContents:
    def get(self):
        return io.BytesIO(b''.join(RAW))


class FakeChangeSet:
    def getNewTroveVersion(self, *a):
        return 'trvcs'

    def getFileContents(self, pathId, fileId):
        return ('cfg', FakeContents())


class FakeRepos:
    def createChangeSet(self, *a, **kw):
        return FakeChangeSet()


class FakeTrove:
    def __init__(self, cs):
        pass

    def iterFileList(self):
        return iter([('pid', 'foo.cml', 'fid', 'ver')])


def getCML(cache):
    # IncludeAction.getCML does not use self
    return troveset.IncludeAction.getCML(None, cache, NVF)


def checkParses(lines):
    assert lines
    assert all(isinstance(x, str) for x in lines)
    model = cml.CML(None)
    model.parse(fileData=lines)
    assert model.filedata == lines


def test_cache_miss_decodes(monkeypatch):
    monkeypatch.setattr(trove, 'Trove', FakeTrove)
    cache = FakeCache(repos=FakeRepos())
    lines = getCML(cache)
    checkParses(lines)
    assert lines[3] == '# café\n'
    # what is cached is the decoded form
    assert list(cache.store.values()) == [lines]


@pytest.mark.parametrize('cached', [
    RAW,
    [x.decode('utf-8') for x in RAW],
], ids=['stale-bytes-cache', 'str-cache'])
def test_cache_hit_returns_str(cached):
    cache = FakeCache({"%s=%s[%s]" % NVF: cached})
    lines = getCML(cache)
    checkParses(lines)
    assert lines[3] == '# café\n'
