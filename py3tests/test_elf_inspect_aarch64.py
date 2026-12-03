"""elf.inspect / packagepolicy record ELF dependencies for aarch64 objects.

Real objects are built with gcc and inspected through the C extension.  The
soname and symbol names are distinctive so that a reverted fix cannot pass
through another path.
"""
import os
import shutil
import subprocess

import pytest

from conary.build import packagepolicy
from conary.deps import deps
from conary.lib import elf, magic

pytestmark = pytest.mark.skipif(
    os.uname().machine != 'aarch64' or shutil.which('gcc') is None,
    reason='needs an aarch64 host with gcc')

SONAME = 'libt369probe.so.1'


def _gcc(*args):
    subprocess.run(['gcc'] + [str(a) for a in args], check=True)


@pytest.fixture(scope='module')
def objs(tmp_path_factory):
    d = tmp_path_factory.mktemp('t369')
    (d / 'lib.c').write_text('int t369_probe_fn(void) { return 7; }\n')
    (d / 'main.c').write_text(
        'int t369_probe_fn(void);\n'
        'int main(void) { return t369_probe_fn(); }\n')
    (d / 'plain.c').write_text('int main(void) { return 0; }\n')
    (d / 'ifunc.c').write_text(
        'static int t369_impl(void) { return 1; }\n'
        'static int (*t369_resolve(void))(void) { return t369_impl; }\n'
        'int t369_ifunc(void) __attribute__((ifunc("t369_resolve")));\n'
        'int main(void) { return t369_ifunc(); }\n')
    _gcc('-shared', '-fPIC', '-Wl,-soname,' + SONAME, '-o', d / SONAME,
         d / 'lib.c')
    _gcc('-o', d / 'user', d / 'main.c', '-L' + str(d), '-l:' + SONAME,
         '-Wl,-rpath,' + str(d))
    _gcc('-o', d / 'plain', d / 'plain.c')
    _gcc('-o', d / 'ifunc', d / 'ifunc.c')
    return d


def _sonames(entries):
    return {e[1] for e in entries if e[0] == 'soname'}


def test_shared_library_provides_soname(objs):
    requires, provides = elf.inspect(str(objs / SONAME))
    assert ('soname', SONAME, ()) in provides


def test_executable_requires_probe_soname_and_abi(objs):
    requires, provides = elf.inspect(str(objs / 'user'))
    assert SONAME in _sonames(requires)
    assert 'libc.so.6' in _sonames(requires)
    assert ('abi', 'ELF64', ('SysV', 'aarch64')) in requires


def test_plain_executable_requires_libc(objs):
    requires, provides = elf.inspect(str(objs / 'plain'))
    assert 'libc.so.6' in _sonames(requires)
    assert ('abi', 'ELF64', ('SysV', 'aarch64')) in requires


def test_magic_sets_isnset(objs):
    m = magic.magic(str(objs / 'user'))
    assert m.contents['isnset'] == 'aarch64'
    assert SONAME in _sonames(m.contents['requires'])


def _policy():
    pol = object.__new__(packagepolicy.Requires)
    pol.errors = []
    pol.error = lambda msg, *a: pol.errors.append(msg % a)
    return pol


def test_linux_abi_object_gets_ld_linux_aarch64(objs):
    m = magic.magic(str(objs / 'ifunc'))
    assert 'Linux' in m.contents['abi'][1], 'ifunc object must be OSABI GNU'
    pol = _policy()
    depSet = pol._createELFDepSet(m, m.contents['requires'])
    assert pol.errors == []
    names = {d.getName()[0]
             for d in depSet.iterDepsByClass(deps.SonameDependencies)}
    assert 'ELF64/ld-linux-aarch64.so.1' in names
