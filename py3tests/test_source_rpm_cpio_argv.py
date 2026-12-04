"""_extractFilesFromRPM: the skip list must not travel on cpio's argv.

Fedora's `filesystem` rpm lists ~21000 directories; the three skip patterns
per directory made a ~1.6 MB argv and execl failed with E2BIG, which the
forked child swallowed (reported only as 'cpio returned failure 1').  These
tests drive the real function with a hand-made header and newc payload.
"""
import os
import stat

import pytest

from conary import rpmhelper
from conary.build import source

from test_source_extract_traversal import _fakeRpm


def _newcEntries(entries):
    """newc stream for (name, mode, data) triples."""
    out = b''
    for ino, (name, mode, data) in enumerate(entries, 1):
        nameb = name.encode() + b'\0'
        fields = [ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(nameb), 0]
        out += b'070701' + b''.join(b'%08X' % x for x in fields) + nameb
        out += b'\0' * (-(110 + len(nameb)) % 4)
        out += data + b'\0' * (-len(data) % 4)
    nameb = b'TRAILER!!!\0'
    fields = [0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, len(nameb), 0]
    out += b'070701' + b''.join(b'%08X' % x for x in fields) + nameb
    out += b'\0' * (-(110 + len(nameb)) % 4)
    return out


def _rpm(monkeypatch, tmp_path, names, modes, entries):
    rpm = _fakeRpm(monkeypatch, tmp_path, names, _newcEntries(entries))
    rpmhelper.readHeader(None)[rpmhelper.FILEMODES] = modes
    return rpm


def _snapshot(root):
    """{relative path: (type, permission bits)} for everything under root."""
    found = {}
    for d, dirs, files in os.walk(str(root)):
        for n in dirs + files:
            p = os.path.join(d, n)
            st = os.lstat(p)
            kind = 'dir' if stat.S_ISDIR(st.st_mode) else (
                'file' if stat.S_ISREG(st.st_mode) else 'other')
            found[os.path.relpath(p, str(root))] = (
                kind, stat.S_IMODE(st.st_mode))
    return found


@pytest.fixture
def dest(tmp_path):
    d = tmp_path / 'dest'
    d.mkdir()
    return d


def test_skip_list_does_not_exceed_arg_max(monkeypatch, tmp_path, dest):
    # sized from the running system, so a big stack rlimit cannot make this
    # pass vacuously: the old argv held 3 forms of every directory
    argMax = os.sysconf('SC_ARG_MAX')
    nameLen = 70
    count = argMax // (3 * (nameLen + 8)) + 2000
    dirs = ['/d/%s%d' % ('x' * (nameLen - 8), i) for i in range(count)]
    oldArgv = sum(3 * (len(d) + 1 + 8) for d in dirs)
    assert oldArgv > argMax
    names = ['/d'] + dirs + [dirs[-1] + '/f.txt']
    modes = [0o040755] * (1 + count) + [0o100644]
    # the payload holds only a few entries: cpio tests each against every
    # pattern, so a full payload would take minutes
    entries = [('./d', 0o040700, b''), ('.' + dirs[0], 0o040700, b''),
               ('.' + dirs[-1], 0o040700, b''),
               ('.' + dirs[-1] + '/f.txt', 0o100644, b'payload')]
    rpm = _rpm(monkeypatch, tmp_path, names, modes, entries)
    source._extractFilesFromRPM(rpm, directory=str(dest))
    assert (dest / dirs[-1][1:] / 'f.txt').read_bytes() == b'payload'
    assert (dest / dirs[0][1:]).is_dir()
    # the dir entries in the payload were skipped, so mkdirChain's modes stay
    assert stat.S_IMODE((dest / 'd').stat().st_mode) != 0o700


def test_normal_rpm_extracted_set_is_unchanged(monkeypatch, tmp_path, dest):
    names = ['/usr', '/usr/share', '/usr/share/my dir', '/usr/share/my dir/a',
             '/usr/share/b.txt', '/dev/null']
    modes = [0o040755, 0o040755, 0o040755, 0o100644, 0o100600, 0o020666]
    entries = [
        ('./usr', 0o040700, b''),
        ('./usr/share', 0o040700, b''),
        ('./usr/share/my dir', 0o040700, b''),
        ('./usr/share/my dir/a', 0o100644, b'A'),
        ('./usr/share/b.txt', 0o100600, b'B'),
    ]
    rpm = _rpm(monkeypatch, tmp_path, names, modes, entries)
    owners = source._extractFilesFromRPM(rpm, directory=str(dest))
    assert [o[0] for o in owners] == names
    # directories are made by mkdirChain (umask modes), never from the
    # payload's 0700; files keep their payload mode
    snap = _snapshot(dest)
    umaskDir = 0o777 & ~_umask()
    assert snap == {
        'usr': ('dir', umaskDir),
        'usr/share': ('dir', umaskDir),
        'usr/share/my dir': ('dir', umaskDir),
        'usr/share/my dir/a': ('file', 0o644),
        'usr/share/b.txt': ('file', 0o600),
    }
    assert (dest / 'usr/share/b.txt').read_bytes() == b'B'


def test_no_directories_means_no_skip_args(monkeypatch, tmp_path, dest):
    rpm = _rpm(monkeypatch, tmp_path, ['/a.txt'], [0o100644],
               [('./a.txt', 0o100644, b'A')])
    source._extractFilesFromRPM(rpm, directory=str(dest))
    assert (dest / 'a.txt').read_bytes() == b'A'


def test_targetfile_mode_extracts_that_file(monkeypatch, tmp_path, dest):
    # no directories in the header: no -f, so only the named member is taken
    # (cpio matches names literally, hence 'one' and not './one')
    rpm = _rpm(monkeypatch, tmp_path, ['/one', '/two'], [0o100644] * 2,
               [('one', 0o100644, b'1'), ('two', 0o100644, b'2')])
    target = dest / 'one'
    source._extractFilesFromRPM(rpm, targetfile=str(target))
    assert target.read_bytes() == b'1'
    assert not (dest / 'two').exists()


def test_targetfile_with_skip_list_keeps_negation_quirk(monkeypatch, tmp_path,
                                                        dest):
    # pre-existing behaviour, kept on purpose: with a skip list cpio -f also
    # negates the target name on argv, so the target is not extracted
    rpm = _rpm(monkeypatch, tmp_path, ['/d', '/d/one'], [0o040755, 0o100644],
               [('./d', 0o040700, b''), ('./d/one', 0o100644, b'1')])
    with pytest.raises(IOError, match='failed to extract source one'):
        source._extractFilesFromRPM(rpm, targetfile=str(dest / 'one'))


def _umask():
    old = os.umask(0)
    os.umask(old)
    return old


def test_exec_failure_reports_real_error(monkeypatch, tmp_path, dest):
    rpm = _rpm(monkeypatch, tmp_path, ['/a.txt'], [0o100644],
               [('./a.txt', 0o100644, b'A')])
    monkeypatch.setattr(source, '_CPIO', str(tmp_path / 'no-such-cpio'),
                        raising=False)
    with pytest.raises(IOError, match='No such file or directory'):
        source._extractFilesFromRPM(rpm, directory=str(dest))


def test_header_path_with_newline_is_refused(monkeypatch, tmp_path, dest):
    # the skip patterns go one per line in a file, so a newline in a
    # directory name cannot be expressed
    rpm = _rpm(monkeypatch, tmp_path, ['/bad\ndir'], [0o040755], [])
    with pytest.raises(source.SourceError, match='newline'):
        source._extractFilesFromRPM(rpm, directory=str(dest))
