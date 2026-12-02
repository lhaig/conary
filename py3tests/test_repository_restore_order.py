"""configRestoreList entries sort None-oldfile first and never compare File
objects (Python 2 ordered None first; File has no ordering)."""
from conary import files
from conary.repository import repository


def _file(pathId):
    return files.RegularFile(pathId)


def _entry(pathId, fileId, sha1, oldfile):
    return (pathId, fileId, sha1, oldfile, fileId, None, None, 'contents')


def test_config_restore_sort_none_oldfile_first():
    f1, f2 = _file(b'1' * 16), _file(b'2' * 16)
    entries = [_entry(b'p', b'f', b's', f1),
               _entry(b'p', b'f', b's', None),
               _entry(b'p', b'f', b's', f2)]
    entries.sort(key=repository.configRestoreKey)
    # None first; the two File entries tie and keep their existing order
    assert entries[0][3] is None
    assert entries[1][3] is f1 and entries[2][3] is f2


def test_config_restore_sort_orders_by_ids_first():
    entries = [_entry(b'b', b'f', b's', None), _entry(b'a', b'g', b's', None),
               _entry(b'a', b'f', b's', None)]
    entries.sort(key=repository.configRestoreKey)
    assert [(e[0], e[1]) for e in entries] == [(b'a', b'f'), (b'a', b'g'),
                                               (b'b', b'f')]
