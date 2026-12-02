"""Policy.do() hands files to doFile in sorted order (so log lines such as
ReadableDocs warnings come out the same on every filesystem), for both the
one-level listdir walk and the recursive os.walk."""
import os

import pytest

from conary.build import policy


class _Recorder(policy.DestdirPolicy):
    recursive = False
    seen = None

    def _pathAllowed(self, path):
        return True

    def doFile(self, path):
        self.seen.append(path)


class _Recursive(_Recorder):
    recursive = True


def _make(cls, root):
    p = cls.__new__(cls)
    p.seen = []
    p.rootdir = str(root)
    p.macros = {}
    p.subtrees = None
    p.invariantsubtrees = ['/']
    return p


def _reverse_os(monkeypatch):
    """Make the filesystem report entries in reverse-sorted order."""
    realListdir = os.listdir
    realWalk = os.walk

    def listdir(path='.'):
        return sorted(realListdir(path), reverse=True)

    def walk(top, *a, **kw):
        for dirpath, dirs, files in realWalk(top, *a, **kw):
            yield dirpath, sorted(dirs, reverse=True), \
                    sorted(files, reverse=True)

    monkeypatch.setattr(os, 'listdir', listdir)
    monkeypatch.setattr(os, 'walk', walk)


@pytest.mark.parametrize('cls', [_Recorder, _Recursive])
def test_do_visits_names_in_sorted_order(tmp_path, monkeypatch, cls):
    for name in ('executable', 'README', 'a', 'Zed'):
        (tmp_path / name).write_text('x')
    p = _make(cls, tmp_path)
    _reverse_os(monkeypatch)
    p.do()
    assert p.seen == ['/README', '/Zed', '/a', '/executable']


def test_recursive_do_sorts_each_directory(tmp_path, monkeypatch):
    (tmp_path / 'sub').mkdir()
    for name in ('sub/z', 'sub/b', 'top2', 'top1'):
        (tmp_path / name).write_text('x')
    p = _make(_Recursive, tmp_path)
    _reverse_os(monkeypatch)
    p.do()
    assert p.seen == ['/sub', '/top1', '/top2', '/sub/b', '/sub/z']
