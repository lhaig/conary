"""Archive paths from the source never reach a shell unquoted.

A file name with a quote or $() and a .deb member name with a shell
metacharacter must be extracted like any other, and must not run commands.
"""
import gzip
import io
import os
import subprocess
import tarfile
import zipfile

import pytest

from conary.build import source
from py3tests.test_source_extract_traversal import _Recipe, _newc


def _run(tmp_path, dest, archive, **kw):
    act = source.Archive(_Recipe(tmp_path), os.path.basename(archive),
                         dir=str(dest), **kw)
    act._addActionPathBuildRequires = lambda reqs: None
    act.builddir = str(tmp_path)
    act.doDownload = lambda: str(archive)
    act.do()


def _tarBytes(mode='w'):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode=mode) as t:
        info = tarfile.TarInfo('f.txt')
        info.size = 7
        t.addfile(info, io.BytesIO(b'payload'))
    return buf.getvalue()


# The injected command is a relative "touch MARKER"; the shell inherits the
# working directory, which the fixture sets to tmp_path.
@pytest.fixture(autouse=True)
def _cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def _hostile(tmp_path, suffix):
    return tmp_path / 'MARKER', tmp_path / ("x'$(touch MARKER)'%s" % suffix)


@pytest.fixture
def dest(tmp_path):
    d = tmp_path / 'dest'
    d.mkdir()
    return d


@pytest.mark.parametrize('suffix', ['.tar', '.tar.gz', '.cpio', '.zip'])
def test_hostile_archive_name(tmp_path, dest, suffix):
    marker, arc = _hostile(tmp_path, suffix)
    if suffix == '.tar':
        arc.write_bytes(_tarBytes())
    elif suffix == '.tar.gz':
        arc.write_bytes(gzip.compress(_tarBytes()))
    elif suffix == '.cpio':
        arc.write_bytes(_newc([('f.txt', b'payload')]))
    else:
        with zipfile.ZipFile(str(arc), 'w') as z:
            z.writestr('f.txt', 'payload')
    _run(tmp_path, dest, arc)
    assert not marker.exists()
    assert (dest / 'f.txt').read_bytes() == b'payload'


def _deb(tmp_path, arc, member):
    data = tmp_path / member
    data.write_bytes(gzip.compress(_tarBytes()))
    subprocess.run(['ar', 'rc', str(arc), str(data)], check=True)
    data.unlink()


def test_hostile_deb_name(tmp_path, dest):
    marker, arc = _hostile(tmp_path, '.deb')
    _deb(tmp_path, arc, 'data.tar.gz')
    _run(tmp_path, dest, arc)
    assert not marker.exists()
    assert (dest / 'f.txt').read_bytes() == b'payload'


def test_deb_member_name_is_not_shell_interpreted(tmp_path, dest):
    # unquoted, the shell would run `touch MARKER.gz` from the member name
    marker = tmp_path / 'MARKER.gz'
    arc = tmp_path / 'a.deb'
    _deb(tmp_path, arc, 'data.tar;touch MARKER.gz')
    # the member is found by prefix; ar p on the quoted name works
    _run(tmp_path, dest, arc)
    assert not marker.exists()
    assert (dest / 'f.txt').read_bytes() == b'payload'


def test_deb_listing_failure_is_a_source_error(tmp_path, dest):
    arc = tmp_path / 'bad.deb'
    arc.write_bytes(b'not an ar archive')
    with pytest.raises(source.SourceError, match='ar could not list'):
        _run(tmp_path, dest, arc)


@pytest.mark.parametrize('name', ['a.tar', 'a.cpio', 'a.zip'])
def test_hostile_destination_dir(tmp_path, name):
    marker = tmp_path / 'MARKER'
    dest = tmp_path / "d'$(touch MARKER)'"
    dest.mkdir()
    arc = tmp_path / name
    if name == 'a.tar':
        arc.write_bytes(_tarBytes())
    elif name == 'a.cpio':
        arc.write_bytes(_newc([('f.txt', b'payload')]))
    else:
        with zipfile.ZipFile(str(arc), 'w') as z:
            z.writestr('f.txt', 'payload')
    _run(tmp_path, dest, arc)
    assert not marker.exists()
    assert (dest / 'f.txt').read_bytes() == b'payload'
