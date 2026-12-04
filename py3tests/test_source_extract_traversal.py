"""Archive members and ISO entries must not land outside the destination.

Each extractor in conary.build.source is driven through its real code path
with a crafted archive (member names with ../, absolute names pointing into
tmp_path/outside, a symlink out of the destination).  Nothing here writes to
a real absolute path: absolute names point inside tmp_path.
"""
import io
import os
import stat
import subprocess
import tarfile
import zipfile

import pytest

from conary import rpmhelper
from conary.build import macros, source


class _Recipe:
    theMainDir = 'main'
    buildinfo = None
    explicitMainDir = True

    def __init__(self, builddir):
        self.builddir = str(builddir)
        self.macros = macros.Macros()
        self.macros.builddir = str(builddir)
        self.macros.destdir = str(builddir)
        self.macros.tar = 'tar'

    def sourceMap(self, name):
        pass

    def mainDir(self, new=None, explicit=True):
        return 'main'


@pytest.fixture
def world(tmp_path):
    """dest is the extraction directory, outside is where nothing may land."""
    dest = tmp_path / 'dest'
    outside = tmp_path / 'outside'
    dest.mkdir()
    outside.mkdir()
    return tmp_path, dest, outside


def _extract(tmp_path, dest, archive):
    act = source.Archive(_Recipe(tmp_path), archive.name, dir=str(dest))
    act._addActionPathBuildRequires = lambda reqs: None
    act.builddir = str(tmp_path)
    act.doDownload = lambda: str(archive)
    act.do()


def _tree(root):
    """Every path under root, as relative names."""
    found = set()
    for d, dirs, files in os.walk(str(root)):
        for n in dirs + files:
            found.add(os.path.relpath(os.path.join(d, n), str(root)))
    return found


def _assertContained(tmp_path, dest, outside):
    # nothing escaped: tmp_path holds only dest, outside (empty) and the
    # archive built by the test
    assert _tree(outside) == set()
    assert not (tmp_path / 'esc').exists()


# ---- member sets ----------------------------------------------------------

def _tarMembers(tmp_path, outside):
    """(name, kind, target) triples shared by tar-like formats."""
    return [
        ('good.txt', 'file', None),
        ('../esc', 'file', None),
        (str(outside / 'abs'), 'file', None),
        ('l', 'link', str(outside)),
        ('l/x', 'file', None),
    ]


def _buildTar(path, tmp_path, outside, mode='w'):
    with tarfile.open(str(path), mode) as t:
        for name, kind, target in _tarMembers(tmp_path, outside):
            info = tarfile.TarInfo(name)
            data = b'payload'
            if kind == 'link':
                info.type = tarfile.SYMTYPE
                info.linkname = target
                t.addfile(info)
            else:
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))


def _buildZip(path, tmp_path, outside, symlink=False):
    with zipfile.ZipFile(str(path), 'w') as z:
        for name, kind, target in _tarMembers(tmp_path, outside):
            if not symlink and name in ('l', 'l/x'):
                continue
            info = zipfile.ZipInfo(name)
            if kind == 'link':
                info.external_attr = 0o120777 << 16
                z.writestr(info, target)
            else:
                info.external_attr = 0o100644 << 16
                z.writestr(info, 'payload')


def _newc(entries):
    """Hand-written newc cpio stream for (name, data) pairs."""
    out = b''
    for ino, (name, data) in enumerate(entries, 1):
        nameb = name.encode() + b'\0'
        fields = [ino, 0o100644, 0, 0, 1, 0, len(data), 0, 0, 0, 0,
                  len(nameb), 0]
        out += b'070701' + b''.join(b'%08X' % x for x in fields) + nameb
        out += b'\0' * (-(110 + len(nameb)) % 4)
        out += data + b'\0' * (-len(data) % 4)
    nameb = b'TRAILER!!!\0'
    fields = [0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, len(nameb), 0]
    out += b'070701' + b''.join(b'%08X' % x for x in fields) + nameb
    out += b'\0' * (-(110 + len(nameb)) % 4)
    return out


def _cpioEntries(outside):
    return [('good.txt', b'payload'), ('../esc', b'payload'),
            (str(outside / 'abs'), b'payload')]


# ---- extractors ------------------------------------------------------------

def test_tar_is_contained(world):
    tmp_path, dest, outside = world
    arc = tmp_path / 'a.tar'
    _buildTar(arc, tmp_path, outside)
    # GNU tar refuses the hostile members and exits 2; the cook now sees
    # that failure instead of ignoring it
    with pytest.raises(source.SourceError, match='exited with status 2'):
        _extract(tmp_path, dest, arc)
    assert (dest / 'good.txt').read_bytes() == b'payload'
    _assertContained(tmp_path, dest, outside)


def test_zip_is_contained(world):
    tmp_path, dest, outside = world
    arc = tmp_path / 'a.zip'
    _buildZip(arc, tmp_path, outside)
    # unzip strips ../ and / and exits 1 (warnings), which util.execute
    # reports; the members stay inside dest
    with pytest.raises(RuntimeError, match='unzip'):
        _extract(tmp_path, dest, arc)
    assert (dest / 'good.txt').read_bytes() == b'payload'
    _assertContained(tmp_path, dest, outside)


def test_zip_symlink_is_contained(world):
    # unzip defers the symlink and then fails on l/x; nothing escapes
    tmp_path, dest, outside = world
    arc = tmp_path / 'a.zip'
    _buildZip(arc, tmp_path, outside, symlink=True)
    with pytest.raises(RuntimeError, match='unzip'):
        _extract(tmp_path, dest, arc)
    _assertContained(tmp_path, dest, outside)


def test_deb_is_contained(world):
    tmp_path, dest, outside = world
    data = tmp_path / 'data.tar.gz'
    _buildTar(data, tmp_path, outside, 'w:gz')
    arc = tmp_path / 'a.deb'
    subprocess.run(['ar', 'rc', str(arc), str(data)], check=True)
    data.unlink()
    # GNU tar refuses the hostile members and exits 2; the cook now sees
    # that failure instead of ignoring it
    with pytest.raises(source.SourceError, match='exited with status 2'):
        _extract(tmp_path, dest, arc)
    assert (dest / 'good.txt').read_bytes() == b'payload'
    _assertContained(tmp_path, dest, outside)


def test_cpio_archive_is_contained(world):
    tmp_path, dest, outside = world
    arc = tmp_path / 'a.cpio'
    arc.write_bytes(_newc(_cpioEntries(outside)))
    _extract(tmp_path, dest, arc)
    assert (dest / 'good.txt').read_bytes() == b'payload'
    _assertContained(tmp_path, dest, outside)


def _fakeRpm(monkeypatch, tmp_path, names, payload):
    """Make _extractFilesFromRPM see a header and a payload we control."""
    modes = [0o100644] * len(names)
    header = {
        rpmhelper.OLDFILENAMES: names,
        rpmhelper.FILEMODES: modes,
        rpmhelper.FILEUSERNAME: ['root'] * len(names),
        rpmhelper.FILEGROUPNAME: ['root'] * len(names),
        rpmhelper.FILESIZES: [0] * len(names),
        rpmhelper.FILERDEVS: [0] * len(names),
        rpmhelper.FILEFLAGS: [0] * len(names),
        rpmhelper.FILEVERIFYFLAGS: [0] * len(names),
        rpmhelper.FILEDIGESTS: [''] * len(names),
        rpmhelper.FILELINKTOS: [''] * len(names),
        rpmhelper.FILEMTIMES: [0] * len(names),
    }
    monkeypatch.setattr(rpmhelper, 'readHeader', lambda f: header)
    monkeypatch.setattr(rpmhelper, 'UncompressedRpmPayload',
                        lambda f: io.BytesIO(payload))
    rpm = tmp_path / 'fake.rpm'
    rpm.write_bytes(b'')
    return str(rpm)


def test_rpm_payload_is_contained(world, monkeypatch):
    tmp_path, dest, outside = world
    entries = _cpioEntries(outside)
    rpm = _fakeRpm(monkeypatch, tmp_path, ['/good.txt'], _newc(entries))
    source._extractFilesFromRPM(rpm, directory=str(dest))
    assert (dest / 'good.txt').read_bytes() == b'payload'
    _assertContained(tmp_path, dest, outside)


def test_rpm_header_directory_is_contained(world, monkeypatch):
    tmp_path, dest, outside = world
    rpm = _fakeRpm(monkeypatch, tmp_path, ['/../esc/d'], _newc([]))
    header = rpmhelper.readHeader(None)
    header[rpmhelper.FILEMODES] = [0o040755]
    with pytest.raises(source.SourceError):
        source._extractFilesFromRPM(rpm, directory=str(dest))
    _assertContained(tmp_path, dest, outside)


# ---- ISO ---------------------------------------------------------------

ISO_FAKE = """#!/bin/sh
case "$*" in
  *" -d "*|"-d "*) echo "Joliet with UCS level 3 found" ;;
  *" -f"*) printf '%s\\n' __ENTRIES__ ;;
  *" -x "*) printf 'payload' ;;
esac
"""


def _fakeIso(tmp_path, monkeypatch, entries):
    bindir = tmp_path / 'bin'
    bindir.mkdir(exist_ok=True)
    script = bindir / 'isoinfo'
    quoted = ' '.join("'%s'" % e for e in entries)
    script.write_text(ISO_FAKE.replace('__ENTRIES__', quoted))
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv('PATH', str(bindir) + os.pathsep + os.environ['PATH'])


@pytest.mark.parametrize('entry', [
    '/../esc',
    '/a/../../esc',
    '../esc',
])
def test_iso_traversal_is_refused(world, monkeypatch, entry):
    tmp_path, dest, outside = world
    _fakeIso(tmp_path, monkeypatch, [entry])
    with pytest.raises(source.SourceError, match='outside'):
        source._extractFilesFromISO('fake.iso', str(dest))
    assert not (tmp_path / 'esc').exists()


def test_iso_symlinked_parent_is_refused(world, monkeypatch):
    tmp_path, dest, outside = world
    os.symlink(str(outside), str(dest / 'link'))
    _fakeIso(tmp_path, monkeypatch, ['/link/x'])
    with pytest.raises(source.SourceError, match='outside'):
        source._extractFilesFromISO('fake.iso', str(dest))
    assert _tree(outside) == set()


def test_iso_final_symlink_is_refused(world, monkeypatch):
    tmp_path, dest, outside = world
    (outside / 'victim').write_bytes(b'keep')
    os.symlink(str(outside / 'victim'), str(dest / 'x'))
    _fakeIso(tmp_path, monkeypatch, ['/x'])
    with pytest.raises(source.SourceError, match='outside'):
        source._extractFilesFromISO('fake.iso', str(dest))
    assert (outside / 'victim').read_bytes() == b'keep'


def test_iso_traversal_does_not_remove_outside_file(world, monkeypatch):
    tmp_path, dest, outside = world
    # dirName of the entry is tmp_path/outside, a directory; use a file
    # one level up so the os.remove branch would delete it
    victim = tmp_path / 'victim'
    victim.write_bytes(b'keep')
    _fakeIso(tmp_path, monkeypatch, ['/../victim/x'])
    with pytest.raises(source.SourceError, match='outside'):
        source._extractFilesFromISO('fake.iso', str(dest))
    assert victim.read_bytes() == b'keep'


def test_iso_inside_symlink_is_followed(world, monkeypatch):
    tmp_path, dest, outside = world
    (dest / 'real').mkdir()
    os.symlink('real', str(dest / 'link'))
    _fakeIso(tmp_path, monkeypatch, ['/link/x'])
    source._extractFilesFromISO('fake.iso', str(dest))
    assert (dest / 'real' / 'x').read_bytes() == b'payload'


def test_iso_directory_entry_then_contents(world, monkeypatch):
    tmp_path, dest, outside = world
    _fakeIso(tmp_path, monkeypatch, ['/d', '/d/f'])
    source._extractFilesFromISO('fake.iso', str(dest))
    assert (dest / 'd' / 'f').read_bytes() == b'payload'


def test_iso_through_symlinked_root(world, monkeypatch):
    tmp_path, dest, outside = world
    alias = tmp_path / 'alias'
    os.symlink(str(dest), str(alias))
    _fakeIso(tmp_path, monkeypatch, ['/f'])
    source._extractFilesFromISO('fake.iso', str(alias))
    assert (dest / 'f').read_bytes() == b'payload'
