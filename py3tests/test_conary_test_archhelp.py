"""conary_test.archhelp: host-arch literals for the arch-specific tests.

The expected values must be literals in the table (never derived from
use.Arch or cfg.buildFlavor), so these tests pin the literals and the
selection logic with the machine passed explicitly."""
import pytest

from conary.deps import deps
from conary_test import archhelp
from testrunner import testhelp


@pytest.mark.parametrize('machine, name', [
    ('x86_64', 'x86_64'),
    ('amd64', 'x86_64'),
    ('aarch64', 'aarch64'),
    ('arm64', 'aarch64'),
    ('i386', 'x86'),
    ('i486', 'x86'),
    ('i586', 'x86'),
    ('i686', 'x86'),
])
def test_machine_selects_arch(machine, name):
    assert archhelp.hostArch(machine).name == name


@pytest.mark.parametrize('machine', ['ppc64', 's390x', 'riscv64', 'sparc64'])
def test_unknown_machine_skips_naming_arch(machine):
    with pytest.raises(testhelp.SkipTestException) as ei:
        archhelp.hostArch(machine)
    assert machine in str(ei.value)


def test_unknown_machine_never_returns_defaults():
    # must not be NotImplementedError and must not hand back some table row
    with pytest.raises(testhelp.SkipTestException):
        archhelp.hostArch('mips')


# name -> (isName, frozen, cookStr, compat, bits, lib, elfClass, abi)
EXPECTED = {
    'x86': ('x86', '1#x86',
            '~!builddocs is: x86(~!3dnow,i486,i586,i686,~!sse2)',
            [], 32, 'lib', 'ELF32', 'SysV x86'),
    'x86_64': ('x86_64', '1#x86_64', '~!builddocs is: x86_64(~!nx)',
               ['x86'], 64, 'lib64', 'ELF64', 'SysV x86_64'),
    'aarch64': ('aarch64', '1#aarch64', '~!builddocs is: aarch64',
                [], 64, 'lib64', 'ELF64', 'SysV aarch64'),
}


@pytest.mark.parametrize('name', sorted(EXPECTED))
def test_table_literals(name):
    isName, frozen, cook, compat, bits, lib, klass, abi = EXPECTED[name]
    a = archhelp.hostArch(name)
    assert a.isName == isName
    assert a.flavor == 'is: ' + isName
    assert a.frozenIs == frozen
    assert a.cookFlavor == cook
    assert a.compat == compat
    assert a.bits == bits
    assert a.libDir == lib
    assert a.elfClass == klass
    assert a.elfAbi == abi
    assert a.elfSoname('libhello.so.0') == '%s/libhello.so.0(%s)' % (klass, abi)


def test_ldsoconf_literals():
    assert archhelp.hostArch('x86').ldsoConf == '/lib\n/usr/lib\n'
    for name in ('x86_64', 'aarch64'):
        assert archhelp.hostArch(name).ldsoConf == '/lib64\n/usr/lib64\n'
    assert archhelp.hostArch('x86').ldsoConfD == (
        'include /etc/ld.so.conf.d/*.conf\n/opt/foo\n/usr/lib\n', '/lib\n')
    assert archhelp.hostArch('aarch64').ldsoConfD == (
        'include /etc/ld.so.conf.d/*.conf\n/opt/foo\n/usr/lib64\n', '/lib64\n')


@pytest.mark.parametrize('name', sorted(EXPECTED))
def test_flavor_strings_round_trip(name):
    a = archhelp.hostArch(name)
    fl = deps.parseFlavor(a.flavor)
    assert fl.freeze() == a.frozenIs
    # the cook flavor is the str() form of a flavor with the same arch
    cook = deps.parseFlavor(a.cookFlavor)
    assert str(cook) == a.cookFlavor


def test_acl_flavor_x86_only_has_mmx():
    assert archhelp.hostArch('x86').aclFlags == ('mmx',)
    assert archhelp.hostArch('x86_64').aclFlags == ()
    assert archhelp.hostArch('aarch64').aclFlags == ()


def test_fixture_and_foreign_arch():
    # x86-family hosts keep the old x86 fixtures; aarch64 uses its own
    assert archhelp.hostArch('x86').fixtureArch == 'x86'
    assert archhelp.hostArch('x86_64').fixtureArch == 'x86'
    assert archhelp.hostArch('aarch64').fixtureArch == 'aarch64'
    for name in EXPECTED:
        a = archhelp.hostArch(name)
        assert a.foreignArch == 'x86_64'
        assert a.foreignArch != a.fixtureArch


def test_multilib_pairing():
    assert archhelp.hostArch('x86_64').multilib
    assert not archhelp.hostArch('aarch64').multilib
    assert not archhelp.hostArch('x86').multilib


def test_host_default_uses_arch_baseArch(monkeypatch):
    from conary.deps import arch
    monkeypatch.setattr(arch, 'baseArch', 'aarch64')
    assert archhelp.hostArch().name == 'aarch64'
    monkeypatch.setattr(arch, 'baseArch', 'x86_64')
    assert archhelp.hostArch().name == 'x86_64'


class _Case:
    pass


def test_requireArch_passes_on_listed_arch():
    archhelp.requireArch(_Case(), 'x86', 'x86_64', machine='x86_64')


def test_requireArch_skips_with_reason_naming_both():
    with pytest.raises(testhelp.SkipTestException) as ei:
        archhelp.requireArch(_Case(), 'x86_64', reason='needs x86 multilib',
                             machine='aarch64')
    msg = str(ei.value)
    assert msg == 'x86-specific: needs x86 multilib; host is aarch64'


def test_requireArch_unknown_host_skips():
    with pytest.raises(testhelp.SkipTestException):
        archhelp.requireArch(_Case(), 'x86_64', machine='ppc')


def test_requireMultilib_message_and_pass():
    archhelp.requireMultilib(_Case(), machine='x86_64')
    for host in ('aarch64', 'x86'):
        with pytest.raises(testhelp.SkipTestException) as ei:
            archhelp.requireMultilib(_Case(), machine=host)
        assert str(ei.value) == (
            'needs x86_64 multilib (x86 + x86_64); host is ' + host)


class _Cfg:
    flavor = None


class _Recorder:
    def __init__(self):
        self.flavors = []
        self.cfg = _Cfg()

    def overrideBuildFlavor(self, flavor):
        self.flavors.append(flavor)


@pytest.mark.parametrize('machine, built, overrides', [
    ('x86', 'x86', []),
    ('x86_64', 'x86_64', []),
    ('aarch64', 'x86', ['is: x86']),
])
def test_buildX86Fixtures(machine, built, overrides):
    case = _Recorder()
    info = archhelp.buildX86Fixtures(case, machine=machine)
    assert info.name == built
    assert case.flavors == overrides


def test_buildX86Fixtures_unknown_host_skips():
    with pytest.raises(testhelp.SkipTestException):
        archhelp.buildX86Fixtures(_Recorder(), machine='ppc64')


@pytest.mark.parametrize('name, crossIs, other, target', [
    ('x86', 'x86', 'x86_64', 'x86_64'),
    ('x86_64', 'x86 x86_64', 'x86', 'i386'),
    ('aarch64', 'aarch64', 'x86_64', 'x86_64'),
])
def test_cross_literals(name, crossIs, other, target):
    a = archhelp.hostArch(name)
    assert (a.crossIs, a.crossOther, a.crossTarget) == (crossIs, other, target)


@pytest.mark.parametrize('machine, expected', [
    ('x86', None), ('x86_64', None), ('aarch64', 'is: x86'),
])
def test_buildX86Fixtures_installable_sets_lookup_flavor(machine, expected):
    case = _Recorder()
    archhelp.buildX86Fixtures(case, machine=machine, installable=True)
    if expected is None:
        assert case.cfg.flavor is None
    else:
        assert case.cfg.flavor == [deps.parseFlavor(expected)]


class _FlavorCfg:
    def __init__(self, buildFlavor):
        self.buildFlavor = buildFlavor


class _FlavorCase:
    def __init__(self, buildFlavor):
        self.cfg = _FlavorCfg(buildFlavor)


@pytest.mark.parametrize('machine, buildFlavor, reason, skipText', [
    ('x86_64', 'is: x86_64', None, None),
    ('x86_64', 'is: x86', None, 'needs an x86_64 build flavor'),
    ('x86_64', 'is: x86', 'ld fixture', 'needs an x86_64 build flavor'),
    ('aarch64', 'is: aarch64', None, 'needs x86_64 multilib'),
    ('aarch64', 'is: aarch64', 'ld fixture', 'x86-specific: ld fixture'),
])
def test_require_x86_64_build_flavor(machine, buildFlavor, reason, skipText):
    case = _FlavorCase(buildFlavor)
    if skipText is None:
        archhelp.requireX86_64BuildFlavor(case, reason=reason,
                                          machine=machine)
        return
    with pytest.raises(testhelp.SkipTestException) as info:
        archhelp.requireX86_64BuildFlavor(case, reason=reason,
                                          machine=machine)
    assert skipText in str(info.value)
