"""The dynamic loader provides the Linux ABI flag that requirers synthesize.

An ELF with OSABI GNU/Linux (STB_GNU_UNIQUE, IFUNC: libstdc++, glibc itself)
makes Requires add "ELF64/ld-linux-aarch64.so.1(Linux SysV aarch64)".  The
loader is a SysV-OSABI object, so nothing provided the Linux flag unless the
glibc recipe called r.Provides('soname: ld-linux-x86-64.so.2(Linux)') by hand
(see testLinuxAbiProvides).  A capsule cannot do that, so the Provides side
adds the flag to the loader's own soname, for the matching instruction set.
"""
from types import SimpleNamespace

import pytest

from conary.build import packagepolicy
from conary.deps import deps

LOADERS = [
    ('ELF32', 'x86', 'ld-linux.so.2'),
    ('ELF64', 'x86_64', 'ld-linux-x86-64.so.2'),
    ('ELF64', 'aarch64', 'ld-linux-aarch64.so.1'),
    ('ELF64', 'riscv64', 'ld-linux-riscv64-lp64d.so.1'),
]


def _policy():
    pol = object.__new__(packagepolicy._dependency)
    pol.warn = lambda *a, **k: None
    pol.error = lambda *a, **k: (_ for _ in ()).throw(AssertionError(a))
    return pol


def _magic(elfClass, isnset, osabi='SysV'):
    return SimpleNamespace(contents={'abi': (elfClass, (osabi, isnset)),
                                     'isnset': isnset})


def _sonames(depset):
    return {d.name: {f for f in d.flags}
            for d in depset.iterDepsByClass(deps.SonameDependencies)}


def _provide(elfClass, isnset, soname, flags=('GLIBC_2.17',)):
    m = _magic(elfClass, isnset)
    return _policy()._createELFDepSet(
        m, [('soname', soname, flags)], isProvides=True)


@pytest.mark.parametrize('elfClass,isnset,loader', LOADERS)
def test_loader_provides_linux(elfClass, isnset, loader):
    got = _sonames(_provide(elfClass, isnset, loader))
    assert got['%s/%s' % (elfClass, loader)] >= {'Linux', 'SysV', isnset,
                                                 'GLIBC_2.17'}


@pytest.mark.parametrize('elfClass,isnset,loader', LOADERS)
def test_loader_provide_satisfies_synthesized_requirement(
        elfClass, isnset, loader):
    """The requirement a GNU/Linux-OSABI library gets is met by the loader."""
    prov = _provide(elfClass, isnset, loader)
    m = SimpleNamespace(contents={
        'abi': (elfClass, ('Linux', isnset)), 'isnset': isnset})
    req = _policy()._createELFDepSet(
        m, [('soname', 'libfoo.so.1', ('GLIBC_2.17',))], isProvides=False)
    name = '%s/%s' % (elfClass, loader)
    linuxReq = deps.DependencySet()
    linuxReq.addDep(deps.SonameDependencies, [
        d for d in req.iterDepsByClass(deps.SonameDependencies)
        if d.name == name][0])
    assert prov.satisfies(linuxReq)
    assert not _provide(elfClass, isnset, 'libc.so.6').satisfies(linuxReq)


@pytest.mark.parametrize('soname', ['libc.so.6', 'libm.so.6', 'libfoo.so.1',
                                    'ld-linux.so.3'])
def test_other_sonames_do_not_get_linux(soname):
    got = _sonames(_provide('ELF64', 'aarch64', soname))
    assert all('Linux' not in f for f in got.values()), got


@pytest.mark.parametrize('elfClass,isnset,loader', [
    ('ELF64', 'x86_64', 'ld-linux-aarch64.so.1'),
    ('ELF64', 'aarch64', 'ld-linux-x86-64.so.2'),
    ('ELF32', 'x86', 'ld-linux-aarch64.so.1'),
    ('ELF64', 'aarch64', 'ld-linux.so.2'),
])
def test_loader_name_of_another_isnset_does_not_get_linux(
        elfClass, isnset, loader):
    got = _sonames(_provide(elfClass, isnset, loader))
    assert all('Linux' not in f for f in got.values()), got


def test_explicit_linux_flag_is_idempotent():
    """glibc recipes that already add Linux by hand still work."""
    prov = _provide('ELF64', 'x86_64', 'ld-linux-x86-64.so.2',
                    flags=('GLIBC_2.2.5', 'Linux'))
    flags = _sonames(prov)['ELF64/ld-linux-x86-64.so.2']
    assert 'Linux' in flags


def test_requires_side_unchanged():
    """A requirer of the loader soname does not gain Linux by itself."""
    m = _magic('ELF64', 'aarch64')
    req = _policy()._createELFDepSet(
        m, [('soname', 'ld-linux-aarch64.so.1', ('GLIBC_2.17',))],
        isProvides=False)
    assert 'Linux' not in _sonames(req)['ELF64/ld-linux-aarch64.so.1']
