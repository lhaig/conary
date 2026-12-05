"""A capsule's library in a private directory also provides its bare soname.

systemd-shared provides "ELF64/usr/lib64/systemd/libsystemd-shared-262.so",
with the directory.  systemd's libsystemd-core, in the same directory and
without RUNPATH, requires "ELF64/libsystemd-shared-262.so"; each capsule is
cooked alone, so Requires cannot find the library to qualify the name, and
nothing provided the bare one (rpm provides the soname wherever the file is).
"""
import subprocess
from types import SimpleNamespace

import pytest

from conary.build import packagepolicy
from conary.deps import deps
from conary.lib import magic

SHARED_SONAME = ('-shared', '-fPIC', '-Wl,-soname,libt.so.0')


def _provides(tmp_path, relpath, args, capsule):
    src = tmp_path / 'src.c'
    src.write_text('int f(void) { return 1; }\nint main(void) { return 0; }\n')
    out = tmp_path / relpath
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['gcc'] + list(args) + ['-o', str(out), str(src)],
                   check=True)
    pol = object.__new__(packagepolicy.Provides)
    pol.sonameSubtrees = {'/usr/lib64', '/lib64', '/usr/lib', '/lib'}
    pol.macros = {}
    packagepolicy._dependency.preProcess(pol)
    pol.recipe = SimpleNamespace(
        Requires=lambda **kw: None,
        _getCapsulePathsForFile=lambda p: ['x.rpm'] if capsule else None)
    pkg = SimpleNamespace(providesMap={})
    path = '/' + relpath
    m = magic.magic(str(out))
    dirpath = path.rsplit('/', 1)[0]
    pol._ELFAddProvide(path, m, [(pkg, None)], basedir=dirpath)
    pol._ELFAddCapsuleProvide(path, m, [(pkg, None)], dirpath)
    return {d.name for d in pkg.providesMap[path]
            .iterDepsByClass(deps.SonameDependencies)}


@pytest.mark.parametrize('relpath,args,capsule,expected', [
    # the systemd-shared case: both the qualified and the bare soname
    ('usr/lib64/systemd/libt.so.0', SHARED_SONAME, True,
     {'ELF64/usr/lib64/systemd/libt.so.0', 'ELF64/libt.so.0'}),
    # a system library directory: only the bare one, as always
    ('usr/lib64/libt.so.0', SHARED_SONAME, True, {'ELF64/libt.so.0'}),
    # built from source: the qualified one only
    ('usr/lib64/systemd/libt.so.0', SHARED_SONAME, False,
     {'ELF64/usr/lib64/systemd/libt.so.0'}),
    # no DT_SONAME (a python extension, a plugin): qualified only
    ('usr/lib64/py/ext.so', ('-shared', '-fPIC'), True,
     {'ELF64/usr/lib64/py/ext.so'}),
])
def test_bare_soname(tmp_path, relpath, args, capsule, expected):
    assert _provides(tmp_path, relpath, args, capsule) == expected
