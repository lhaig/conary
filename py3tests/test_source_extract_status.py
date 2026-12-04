"""Archive extraction failures are reported, and plain data.tar debs work.

The tar/cpio pipelines used to run through os.popen with the close status
ignored, so a corrupt archive or a missing uncompressor extracted nothing
and cooked on.  Every stage's status is checked now.
"""
import gzip
import os
import shutil
import io
import subprocess
import tarfile

import pytest

from conary.build import source
from py3tests.test_source_archive_shell_quoting import (
    _run, _tarBytes, _deb, _cwd, dest)
from py3tests.test_source_extract_traversal import _newc

assert _cwd and dest  # fixtures imported for pytest


def _paxWarning():
    """GNU tar warns about the unknown keyword but exits 0."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w', format=tarfile.PAX_FORMAT) as t:
        info = tarfile.TarInfo('f.txt')
        info.size = 7
        info.pax_headers = {'weird': 'x'}
        t.addfile(info, io.BytesIO(b'payload'))
    return buf.getvalue()


TAR = _tarBytes()
NEWC = _newc([('f.txt', b'payload')])

BAD = [
    ('corrupt.tar.gz', b'\x1f\x8b\x08\x00' + b'garbage' * 50),
    ('truncated.tar', TAR[:300]),
    ('garbage.tar', b'this is not a tar archive' * 40),
    ('corrupt.cpio', b'garbage' * 100),
    ('corrupt.cpio.gz', gzip.compress(b'garbage' * 100)[:-8] + b'xxxxxxxx'),
    ('corrupt.tar.bz2', b'BZh9' + b'garbage' * 50),
    ('corrupt.tar.xz', b'\xfd7zXZ\x00' + b'garbage' * 50),
]


@pytest.mark.parametrize('name, data', BAD, ids=[b[0] for b in BAD])
def test_corrupt_archive_is_a_source_error(tmp_path, dest, name, data):
    arc = tmp_path / name
    arc.write_bytes(data)
    with pytest.raises(source.SourceError, match='exited with status'):
        _run(tmp_path, dest, arc)


def test_missing_uncompressor_is_a_source_error(tmp_path, dest, monkeypatch):
    arc = tmp_path / 'a.tar.xz'
    arc.write_bytes(TAR)
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    for tool in ('tar', 'sh'):
        os.symlink(shutil.which(tool), str(bindir / tool))
    monkeypatch.setenv('PATH', str(bindir))
    with pytest.raises(source.SourceError, match='status 127'):
        _run(tmp_path, dest, arc)


def test_upstream_failure_with_good_tar_is_reported(tmp_path, dest):
    # a valid tar stream behind a .gz name: gzip fails, tar sees nothing
    arc = tmp_path / 'a.tar.gz'
    arc.write_bytes(TAR)
    with pytest.raises(source.SourceError):
        _run(tmp_path, dest, arc)


GOOD = [
    ('warn.tar', _paxWarning()),
    ('padded.tar.gz', gzip.compress(TAR) + b'\0' * 100),
    ('trailing.tar.gz', gzip.compress(TAR) + b'junk'),
    ('plain.tar', TAR),
    ('big-trailer.tar', TAR + b'\0' * 1024 * 1024),
    ('big-trailer.tar.gz', gzip.compress(TAR + b'x' * 10 * 1024 * 1024)),
    ('plain.cpio', NEWC),
    ('plain.cpio.gz', gzip.compress(NEWC)),
]


@pytest.mark.parametrize('name, data', GOOD, ids=[g[0] for g in GOOD])
def test_tolerated_archives_still_extract(tmp_path, dest, name, data):
    arc = tmp_path / name
    arc.write_bytes(data)
    _run(tmp_path, dest, arc)
    assert (dest / 'f.txt').read_bytes() == b'payload'


def test_plain_data_tar_deb(tmp_path, dest):
    arc = tmp_path / 'a.deb'
    data = tmp_path / 'data.tar'
    data.write_bytes(TAR)
    subprocess.run(['ar', 'rc', str(arc), str(data)], check=True)
    _run(tmp_path, dest, arc)
    assert (dest / 'f.txt').read_bytes() == b'payload'


def test_gz_deb_still_works(tmp_path, dest):
    arc = tmp_path / 'a.deb'
    _deb(tmp_path, arc, 'data.tar.gz')
    _run(tmp_path, dest, arc)
    assert (dest / 'f.txt').read_bytes() == b'payload'


def test_owner_listing_still_parsed(tmp_path, dest, monkeypatch):
    """The cpio owner listing reaches the parser as the same text."""
    seen = []
    orig = source.Archive._cpioOwners
    monkeypatch.setattr(source.Archive, '_cpioOwners', staticmethod(
        lambda out: seen.append(out) or orig(out)))
    arc = tmp_path / 'a.cpio'
    arc.write_bytes(NEWC)
    _run(tmp_path, dest, arc, preserveOwnership=True)
    assert len(seen) == 1 and 'f.txt' in seen[0]
