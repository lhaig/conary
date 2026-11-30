"""TroveCache.save writes a "major minor" version header; load must read it.

The header is stored as file contents, so it comes back as bytes.
"""
import pytest

from conary.repository import trovecache


def _saved(tmp_path, cls=trovecache.TroveCache):
    cache = cls(None)
    cache.fileCache = {'marker': 1}
    path = str(tmp_path / 'cache')
    cache.save(path)
    return path


def test_version_round_trips(tmp_path):
    path = _saved(tmp_path)
    loaded = trovecache.TroveCache(None)
    loaded.load(path)
    assert loaded.version == trovecache.TroveCache.VERSION
    assert loaded.fileCache == {'marker': 1}


@pytest.mark.parametrize('version', [(4, 7), (3, 2)])
def test_minor_and_older_major_versions_load(tmp_path, version):
    class Other(trovecache.TroveCache):
        VERSION = version

    path = _saved(tmp_path, Other)
    loaded = trovecache.TroveCache(None)
    loaded.load(path)
    assert loaded.version == version
    assert loaded.fileCache == {'marker': 1}


def test_newer_major_version_is_not_loaded(tmp_path):
    class Newer(trovecache.TroveCache):
        VERSION = (trovecache.TroveCache.VERSION[0] + 1, 0)

    path = _saved(tmp_path, Newer)
    loaded = trovecache.TroveCache(None)
    loaded.load(path)
    assert loaded.version == Newer.VERSION
    assert loaded.fileCache == {}


@pytest.mark.parametrize('attr', [
    '_fileId', '_troveCacheVersionPathId', '_depCachePathId',
    '_depSolutionsPathId', '_findCachePathId', '_timeStampsPathId',
    '_includeFilePathId'])
def test_container_ids_are_bytes(attr):
    # The change set compares container names (bytes) with these ids; a str
    # id only works through makeKey and warns under python -b.
    assert isinstance(getattr(trovecache.TroveCache, attr), bytes)
