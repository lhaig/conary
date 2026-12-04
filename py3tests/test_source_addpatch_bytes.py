"""r.addPatch applies patches as bytes.

A patch is payload: the patch program reads it on a binary pipe, and the
patched file may hold bytes that are not UTF-8.  doFile reads the patch
(plain or through zcat/bzcat/xzcat and an optional filter) as bytes, expands
macros through the surrogateescape pair, and feeds bytes to _applyPatch.
"""
import bz2
import gzip
import lzma
import os
import shutil

import pytest

from conary.build import macros, source

BEFORE = b'line1\n\xff\xfe old\nline3\n'
AFTER = b'line1\n\xff\xfe new\nline3\n'

PATCH = (b'--- a/f.bin\n+++ b/f.bin\n@@ -1,3 +1,3 @@\n line1\n'
         b'-\xff\xfe old\n+\xff\xfe new\n line3\n')
MACRO_PATCH = PATCH.replace(b'+\xff\xfe new', b'+\xff\xfe %(word)s')

pytestmark = pytest.mark.skipif(shutil.which('patch') is None,
                                reason='needs the patch program')


class _Recipe:
    theMainDir = 'main'
    buildinfo = None

    def __init__(self, builddir):
        self.builddir = str(builddir)
        self.macros = macros.Macros()
        self.macros.builddir = str(builddir)
        self.macros.word = 'new'

    def sourceMap(self, name):
        pass


def _action(tmp_path, name, **kw):
    action = source.addPatch(_Recipe(tmp_path), name, **kw)
    action._addActionPathBuildRequires = lambda reqs: None
    action.builddir = str(tmp_path)
    main = tmp_path / 'main'
    main.mkdir(exist_ok=True)
    return action, main


def _write(path, data):
    path.write_bytes(data)
    return str(path)


COMPRESSORS = [
    ('p.patch', lambda b: b),
    ('p.patch.gz', gzip.compress),
    ('p.patch.bz2', bz2.compress),
    ('p.patch.xz', lzma.compress),
]


@pytest.mark.parametrize('name, pack', COMPRESSORS)
def test_patch_with_non_utf8_bytes(tmp_path, name, pack):
    action, main = _action(tmp_path, name)
    (main / 'f.bin').write_bytes(BEFORE)
    action.doFile(_write(tmp_path / name, pack(PATCH)))
    assert (main / 'f.bin').read_bytes() == AFTER


def test_macros_expand_without_mangling_bytes(tmp_path):
    action, main = _action(tmp_path, 'p.patch', macros=True)
    (main / 'f.bin').write_bytes(BEFORE)
    action.doFile(_write(tmp_path / 'p.patch', MACRO_PATCH))
    assert (main / 'f.bin').read_bytes() == AFTER


def test_filter_output_is_read_as_bytes(tmp_path):
    action, main = _action(tmp_path, 'p.patch', filter='cat')
    (main / 'f.bin').write_bytes(BEFORE)
    action.doFile(_write(tmp_path / 'p.patch', PATCH))
    assert (main / 'f.bin').read_bytes() == AFTER


def test_non_utf8_file_name_in_patch_output(tmp_path):
    """patch echoes the file name into the log file; reading it must not fail"""
    name = os.fsdecode(b'\xff.bin')
    patch = PATCH.replace(b'f.bin', b'\xff.bin')
    action, main = _action(tmp_path, 'p.patch', level=1)
    (main / name).write_bytes(BEFORE)
    action.doFile(_write(tmp_path / 'p.patch', patch))
    assert (main / name).read_bytes() == AFTER


def test_wrong_level_reports_and_fails(tmp_path):
    action, main = _action(tmp_path, 'p.patch', level=0)
    (main / 'f.bin').write_bytes(BEFORE)
    with pytest.raises(source.SourceError, match='could not apply patch'):
        action.doFile(_write(tmp_path / 'p.patch', PATCH))
    assert (main / 'f.bin').read_bytes() == BEFORE


def test_level_guessing_finds_level_zero(tmp_path):
    action, main = _action(tmp_path, 'p.patch')
    (main / 'f.bin').write_bytes(BEFORE)
    patch = PATCH.replace(b'a/f.bin', b'f.bin').replace(b'b/f.bin', b'f.bin')
    action.doFile(_write(tmp_path / 'p.patch', patch))
    assert (main / 'f.bin').read_bytes() == AFTER


def test_corrupt_compressed_patch_is_an_error(tmp_path):
    action, main = _action(tmp_path, 'p.patch.gz')
    (main / 'f.bin').write_bytes(BEFORE)
    with pytest.raises(RuntimeError, match='exited with exit code'):
        action.doFile(_write(tmp_path / 'p.patch.gz', b'not gzip data'))
    assert (main / 'f.bin').read_bytes() == BEFORE


def test_failing_filter_is_an_error(tmp_path):
    action, main = _action(tmp_path, 'p.patch', filter='false')
    (main / 'f.bin').write_bytes(BEFORE)
    with pytest.raises(RuntimeError, match='exited with exit code'):
        action.doFile(_write(tmp_path / 'p.patch', PATCH))


def test_applypatch_takes_bytes_only(tmp_path, monkeypatch):
    action, main = _action(tmp_path, 'p.patch')
    (main / 'f.bin').write_bytes(BEFORE)
    real = source.subprocess.Popen

    def popen(*args, **kw):
        raise AssertionError('patch started for a str patch')
    monkeypatch.setattr(source.subprocess, 'Popen', popen)
    with pytest.raises(TypeError):
        action._applyPatch(1, PATCH.decode('latin-1'), str(main))
    monkeypatch.setattr(source.subprocess, 'Popen', real)
    failed, logFile = action._applyPatch(1, PATCH, str(main))
    logFile.close()
    assert not failed


@pytest.mark.parametrize('expand', [True, False])
def test_addsource_copies_non_utf8_file(tmp_path, expand):
    """addSource(macros=True) rewrote the file through text mode"""
    action = source.addSource(_Recipe(tmp_path), 'in.dat', macros=expand)
    action._addActionPathBuildRequires = lambda reqs: None
    action.builddir = str(tmp_path)
    (tmp_path / 'main').mkdir()
    src = tmp_path / 'in.dat'
    src.write_bytes(b'\xff\xfe %(word)s\n' if expand else b'\xff\xfe %(x\n')
    action.doDownload = lambda: str(src)
    action.do()
    want = b'\xff\xfe new\n' if expand else b'\xff\xfe %(x\n'
    assert (tmp_path / 'main' / 'in.dat').read_bytes() == want


@pytest.mark.parametrize('name', ["a b.patch", "it's.patch", "x$(touch MARKER).patch"])
def test_patch_path_with_space_and_quote(tmp_path, name, monkeypatch):
    monkeypatch.chdir(tmp_path)
    action, main = _action(tmp_path, name)
    (main / 'f.bin').write_bytes(BEFORE)
    action.doFile(_write(tmp_path / name, PATCH))
    assert (main / 'f.bin').read_bytes() == AFTER
    assert not (tmp_path / 'MARKER').exists()
