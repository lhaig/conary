"""Allowed path conflicts are str paths, the type the file update code looks
them up with (the frozen StringStream items are bytes)."""
import types

from conary import streams, versions
from conary.deps import deps
from conary.local import database, update


def _tup(name):
    return (name, versions.VersionFromString('/localhost@rpl:linux/1.0-1-1'),
            deps.parseFlavor(''))


def _collection(*paths):
    c = streams.StringOrderedStreamCollection()
    for p in paths:
        c.append(p)
    return c


def _build(installed, newInfo, jobs):
    fake = types.SimpleNamespace(db=types.SimpleNamespace(
        getAllTroveInfo=lambda tag: installed))
    return database.Database.buildPathConflictExceptions(
        fake, jobs, newInfo.get)


def test_new_group_path_conflicts_are_str_and_match_replaceManagedFiles():
    new = _tup('group-dist')
    job = ('group-dist', (None, None), new[1:], False)
    got = _build([], {new: _collection('/file', '/etc/x')}, [job])
    assert got == {'/file', '/etc/x'}
    flags = update.UpdateFlags(replaceManagedSet=got)
    assert flags.replaceManagedFiles('/file')
    assert not flags.replaceManagedFiles('/other')


def test_untouched_installed_group_conflicts_are_not_honored():
    # Py2 added the characters of the frozen blob, which never matched a
    # path; honoring installed groups' exceptions would widen what is allowed.
    old = _tup('group-old')
    frozen = _collection('/installed').freeze()
    got = _build([(old, frozen)], {}, [])
    assert got == set()
    assert not update.UpdateFlags(
        replaceManagedSet=got).replaceManagedFiles('/installed')


def test_erased_group_conflicts_are_dropped():
    old = _tup('group-old')
    frozen = _collection('/installed').freeze()
    job = ('group-old', old[1:], (None, None), False)
    assert _build([(old, frozen)], {}, [job]) == set()
