"""ChangeSetJobSource.iterFilesInJob(sortByPath=True) with a None path.

Changed-file entries of a trove changeset carry path None when only the
contents changed.  Py2 sorted None first; Py3 raised
``TypeError: '<' not supported between 'str' and 'NoneType'``
(showchangesettest testChangedFiles)."""
import pytest

from conary.repository import trovesource


class _Source(trovesource.ChangeSetJobSource):
    def __init__(self, entries):         # no changeset needed
        self._entries = entries

    def _iterFilesInJob(self, job, withFiles=False, withOldFiles=False):
        return iter(self._entries)


JOB = ('foo:run', (None, None), (None, None), False)


def _entry(pathId, path):
    return (pathId, path, b'\x00' * 20, None)


@pytest.mark.parametrize('paths, expected', [
    (['/b', None, '/a'], [None, '/a', '/b']),
    ([None, '/a', None], [None, None, '/a']),
    (['/b', '/a'], ['/a', '/b']),
    ([None], [None]),
])
def test_sort_by_path_puts_none_first(paths, expected):
    entries = [_entry(bytes([i]) * 16, p) for i, p in enumerate(paths)]
    src = _Source(entries)
    got = src.iterFilesInJob(JOB, withFiles=True, sortByPath=True)
    assert [x[1] for x in got] == expected


def test_none_paths_keep_input_order():
    entries = [_entry(b'\x02' * 16, None), _entry(b'\x01' * 16, None)]
    got = _Source(entries).iterFilesInJob(JOB, sortByPath=True)
    assert [x[0] for x in got] == [b'\x02' * 16, b'\x01' * 16]


def test_unsorted_passes_through():
    entries = [_entry(b'\x01' * 16, '/b'), _entry(b'\x02' * 16, None)]
    got = _Source(entries).iterFilesInJob(JOB)
    assert [x[1] for x in got] == ['/b', None]
