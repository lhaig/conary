"""The revision control sources pass hostile values to the tools intact.

A URL, tag, revision or directory holding a space, a single quote or $()
must arrive as one argument and must not run a command.  The VCS binaries
are stubs on PATH that log their argv.
"""
import os
import shutil

import pytest

from conary.build import source
from py3tests.test_source_extract_traversal import _Recipe

HOSTILE = "a b'c$(touch MARKER)"
STUBS = ['git', 'hg', 'svn', 'bzr', 'cvs', 'tar']


@pytest.fixture
def vcs(tmp_path, monkeypatch):
    """Put logging stubs first on PATH; return a reader for the log."""
    monkeypatch.chdir(tmp_path)
    bindir = tmp_path / 'stubbin'
    bindir.mkdir()
    log = tmp_path / 'argv.log'
    for name in STUBS:
        stub = bindir / name
        stub.write_text("#!/bin/sh\nprintf '%s\\0' \"$@\" >> '" + str(log)
                        + "'\nprintf 'END\\0' >> '" + str(log) + "'\n")
        stub.chmod(0o755)
    assert shutil.which('bzip2'), 'the git snapshot pipes into bzip2'
    monkeypatch.setenv('PATH', str(bindir) + os.pathsep + os.environ['PATH'])

    def calls():
        if not log.exists():
            return []
        out, cur = [], []
        for item in log.read_bytes().decode().split('\0')[:-1]:
            if item == 'END':
                out.append(cur)
                cur = []
            else:
                cur.append(item)
        return out
    return calls


def _recipe(tmp_path, name=HOSTILE):
    r = _Recipe(tmp_path)
    r.name = name
    return r


def _dir(tmp_path, label):
    d = tmp_path / (label + HOSTILE)
    d.mkdir()
    return str(d)


def _noMarker(tmp_path):
    assert not (tmp_path / 'MARKER').exists()


def test_git(tmp_path, vcs):
    act = source.addGitSnapshot(_recipe(tmp_path), 'url ' + HOSTILE,
                                tag='t ' + HOSTILE, branch='b ' + HOSTILE)
    url, tag, br = act.url, act.tag, act.branch
    la = str(tmp_path / ('la' + HOSTILE))
    act.createArchive(la)
    act.showInfo(la)
    target = str(tmp_path / ('target' + HOSTILE))
    act.createSnapshot(la, target)
    assert vcs() == [
        ['init', '--bare', '-q'],
        ['fetch', '-q', url, '+%s:%s' % (br, br)],
        ['--no-pager', 'log', '-1', br],
        ['archive', '--prefix=%s-%s/' % (HOSTILE, tag), tag],
    ]
    assert os.path.exists(target)
    _noMarker(tmp_path)


def test_hg(tmp_path, vcs):
    act = source.addMercurialSnapshot(_recipe(tmp_path), 'url ' + HOSTILE,
                                      tag='t ' + HOSTILE)
    la = _dir(tmp_path, 'la')
    clone = str(tmp_path / ('clone' + HOSTILE))
    target = str(tmp_path / ('target' + HOSTILE))
    act.createArchive(clone)
    act.updateArchive(la)
    act.showInfo(la)
    act.createSnapshot(la, target)
    assert vcs() == [
        ['-q', 'clone', '-U', act.url, clone],
        ['-q', 'pull', act.url],
        ['log', '--limit', '1'],
        ['archive', '-r', act.tag, '-t', 'tbz2', target],
    ]
    _noMarker(tmp_path)


def test_cvs(tmp_path, vcs):
    act = source.addCvsSnapshot(_recipe(tmp_path), 'root ' + HOSTILE,
                                'proj ' + HOSTILE, tag='t ' + HOSTILE)
    target = str(tmp_path / ('target' + HOSTILE))
    act.createSnapshot(_dir(tmp_path, 'la'), target)
    assert vcs() == [
        ['-Q', '-d', act.root, 'export', '-r', act.tag, act.project],
        ['cjf', target, act.project],
    ]
    _noMarker(tmp_path)


def test_cvs_percent_in_value(tmp_path, vcs):
    # values go in after macro expansion, so a literal % is harmless
    act = source.addCvsSnapshot(_recipe(tmp_path), 'root', 'p', tag='t')
    act.root = 'r%s%(x)s'
    act.createSnapshot(_dir(tmp_path, 'la'), str(tmp_path / 'out'))
    assert vcs()[0][2] == 'r%s%(x)s'


def test_svn(tmp_path, vcs):
    act = source.addSvnSnapshot(_recipe(tmp_path), 'http://h/u ' + HOSTILE,
                                project='proj ' + HOSTILE,
                                revision='r ' + HOSTILE)
    la = str(tmp_path / ('la' + HOSTILE))
    target = str(tmp_path / ('target' + HOSTILE))
    act.createArchive(la)
    act.updateArchive(la)
    act.showInfo(la)
    act.createSnapshot(la, target)
    base = act.project + '--' + act.url.split('/')[-1]
    got = vcs()
    assert got[:3] == [
        ['--quiet', 'checkout', '--revision', act.revision, act.url, la],
        ['--quiet', 'update', '--revision', act.revision],
        ['log', '--limit', '1', la],
    ]
    export, tar = got[3:]
    assert export[:4] == ['--quiet', 'export', '--revision', act.revision]
    assert export[4] == la and export[5].endswith('/' + base)
    assert tar == ['cjf', target, base]
    _noMarker(tmp_path)


@pytest.mark.parametrize('tag', ['t ' + HOSTILE, None])
def test_bzr(tmp_path, vcs, tag):
    act = source.addBzrSnapshot(_recipe(tmp_path), 'url ' + HOSTILE, tag=tag)
    la = _dir(tmp_path, 'la')
    clone = str(tmp_path / ('clone' + HOSTILE))
    target = str(tmp_path / ('target' + HOSTILE))
    act.createArchive(clone)
    act.updateArchive(la)
    act.showInfo(la)
    act.createSnapshot(la, target)
    rev = ['-r', tag] if tag else []
    assert vcs() == [
        ['branch', act.url, clone],
        ['pull', act.url, '--overwrite'] + rev,
        ['update'],
        ['log', '-r', tag or '-1', '--long', la],
        ['export'] + rev + [target],
    ]
    _noMarker(tmp_path)
