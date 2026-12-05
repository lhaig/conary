"""A shared library with a DT_SONAME under a binary directory provides it.

noProvDirs holds the test and debug directories plus every binDir, and
libexecdir is a binDir.  sudo keeps libsudo_util.so.0 in /usr/libexec/sudo and
its plugins find it through RUNPATH, so the requirement is the path-qualified
"ELF64/usr/libexec/sudo/libsudo_util.so.0" while nothing provided it.  A PIE
program is ET_DYN too, but has no DT_SONAME and is still not a provider.
"""
import subprocess
from types import SimpleNamespace

import pytest

from conary.build import packagepolicy
from conary.lib import magic

SRC = 'int f(void) { return 1; }\nint main(void) { return 0; }\n'


def _gcc(tmp_path, relpath, *args):
    src = tmp_path / 'src.c'
    src.write_text(SRC)
    out = tmp_path / relpath
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['gcc'] + list(args) + ['-o', str(out), str(src)],
                   check=True)
    return out


def _policy():
    pol = object.__new__(packagepolicy.Provides)
    macros = SimpleNamespace(
        bindir='/usr/bin', sbindir='/usr/sbin', essentialbindir='/bin',
        essentialsbindir='/sbin', libexecdir='/usr/libexec',
        testdir='/usr/src/tests', debuglibdir='/usr/lib/debug')
    pol.binDirs = frozenset(
        getattr(macros, n) for n in (
            'bindir', 'sbindir', 'essentialbindir', 'essentialsbindir',
            'libexecdir'))
    pol.noLibProvDirs = frozenset((macros.testdir, macros.debuglibdir))
    pol.noProvDirs = pol.noLibProvDirs.union(pol.binDirs)
    return pol


def _provides(tmp_path, relpath, *args):
    out = _gcc(tmp_path, relpath, *args)
    m = magic.magic(str(out))
    return _policy()._isELFProvider('/' + relpath, m)


SHARED_SONAME = ('-shared', '-fPIC', '-Wl,-soname,libt.so.0')


@pytest.mark.parametrize('relpath,args,expected', [
    # the sudo case: a library with a soname in a libexec subdirectory
    ('usr/libexec/sudo/libt.so.0', SHARED_SONAME, True),
    ('usr/bin/libt.so.0', SHARED_SONAME, True),
    ('usr/lib64/libt.so.0', SHARED_SONAME, True),
    # a PIE program and a shared object without soname in those directories
    ('usr/libexec/sudo/prog', ('-pie', '-fPIE'), False),
    ('usr/bin/prog', ('-pie', '-fPIE'), False),
    ('usr/libexec/sudo/libn.so', ('-shared', '-fPIC'), False),
    # ET_EXEC never provides
    ('usr/libexec/sudo/exe', ('-no-pie',), False),
    ('usr/lib64/exe', ('-no-pie',), False),
    # test and debug directories stay excluded, soname or not
    ('usr/src/tests/libt.so.0', SHARED_SONAME, False),
    ('usr/lib/debug/libt.so.0', SHARED_SONAME, False),
    # outside every excluded directory the old behaviour holds
    ('usr/lib64/libn.so', ('-shared', '-fPIC'), True),
    ('usr/lib64/prog', ('-pie', '-fPIE'), True),
])
def test_is_elf_provider(tmp_path, relpath, args, expected):
    assert _provides(tmp_path, relpath, *args) is expected


def test_non_elf_is_not_a_provider(tmp_path):
    f = tmp_path / 'text'
    f.write_text('hello\n')
    assert _policy()._isELFProvider('/usr/lib64/text',
                                    magic.magic(str(f))) is False
