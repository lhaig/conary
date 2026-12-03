"""Host-architecture literals for the arch-specific conary_test tests.

Every expected value is a literal in ARCHES, keyed by major arch name.
Do not derive them from use.Arch, cfg.buildFlavor or elf output at run
time: that would turn the assertions into tautologies.  The module is
deliberately light (no rephelp import) and takes the machine as an
argument so it can be tested for every arch from any host.
"""
from dataclasses import dataclass

from conary.deps import arch
from conary.deps import deps
from testrunner import testhelp


@dataclass(frozen=True)
class ArchInfo:
    name: str               # major arch name, as in use.Arch.<name>
    isName: str             # primary instruction set name
    flavor: str             # 'is:' flavor string for fixtures
    frozenIs: str           # freeze() of a trove flavor holding only the arch
    cookFlavor: str         # str() of a cooked '!builddocs' flavor
    compat: list            # other instruction sets installable alongside
    bits: int
    libDir: str             # %(lib)s
    ldsoConf: str           # /etc/ld.so.conf written for libhelloRecipe
    ldsoConfD: tuple        # (ld.so.conf, conf.d/first.conf) for LdConfD
    elfClass: str
    elfAbi: str             # flags inside the elf soname/abi parentheses
    aclFlags: tuple         # extra x86 flags the acltest flavor carries
    fixtureArch: str        # arch the old is:x86 fixtures use on this host
    foreignArch: str        # an arch this host can never install
    libdirFlavor: str       # flavor of a package with only /usr/lib files
    crossIs: str            # 'is:' value of a cross build flavor for this host
    crossOther: str         # 'target:' value of that flavor
    crossTarget: str        # target triplet prefix of the other arch

    @property
    def multilib(self):
        return bool(self.compat)

    def elfSoname(self, soname):
        return '%s/%s(%s)' % (self.elfClass, soname, self.elfAbi)


_CONFD = 'include /etc/ld.so.conf.d/*.conf\n/opt/foo\n'

ARCHES = {
    'x86': ArchInfo(
        name='x86', isName='x86', flavor='is: x86', frozenIs='1#x86',
        cookFlavor='~!builddocs is: x86(~!3dnow,i486,i586,i686,~!sse2)',
        compat=[], bits=32, libDir='lib',
        ldsoConf='/lib\n/usr/lib\n',
        ldsoConfD=(_CONFD + '/usr/lib\n', '/lib\n'),
        elfClass='ELF32', elfAbi='SysV x86', aclFlags=('mmx',),
        fixtureArch='x86', foreignArch='x86_64', libdirFlavor='is: x86',
        crossIs='x86', crossOther='x86_64', crossTarget='x86_64'),
    'x86_64': ArchInfo(
        name='x86_64', isName='x86_64', flavor='is: x86_64',
        frozenIs='1#x86_64', cookFlavor='~!builddocs is: x86_64(~!nx)',
        compat=['x86'], bits=64, libDir='lib64',
        ldsoConf='/lib64\n/usr/lib64\n',
        ldsoConfD=(_CONFD + '/usr/lib64\n', '/lib64\n'),
        elfClass='ELF64', elfAbi='SysV x86_64', aclFlags=(),
        fixtureArch='x86', foreignArch='x86_64', libdirFlavor='',
        crossIs='x86 x86_64', crossOther='x86', crossTarget='i386'),
    'aarch64': ArchInfo(
        name='aarch64', isName='aarch64', flavor='is: aarch64',
        frozenIs='1#aarch64', cookFlavor='~!builddocs is: aarch64',
        compat=[], bits=64, libDir='lib64',
        ldsoConf='/lib64\n/usr/lib64\n',
        ldsoConfD=(_CONFD + '/usr/lib64\n', '/lib64\n'),
        elfClass='ELF64', elfAbi='SysV aarch64', aclFlags=(),
        fixtureArch='aarch64', foreignArch='x86_64', libdirFlavor='',
        crossIs='aarch64', crossOther='x86_64', crossTarget='x86_64'),
}

_MACHINES = {
    'x86_64': 'x86_64', 'amd64': 'x86_64',
    'aarch64': 'aarch64', 'arm64': 'aarch64',
    'i386': 'x86', 'i486': 'x86', 'i586': 'x86', 'i686': 'x86',
    'x86': 'x86',
}


def hostArch(machine=None):
    """Return the ArchInfo for machine (default: the conary host arch).

    An arch without a table entry skips the test; it never gets defaults."""
    if machine is None:
        machine = arch.baseArch
    try:
        return ARCHES[_MACHINES[machine]]
    except KeyError:
        raise testhelp.SkipTestException(
            'no arch table entry for host arch %s' % machine) from None


def requireArch(testcase, *names, reason='x86 fixture', machine=None):
    """Skip testcase unless the host is one of names (major arch names)."""
    host = hostArch(machine)
    if host.name not in names:
        raise testhelp.SkipTestException(
            'x86-specific: %s; host is %s' % (reason, host.name))


def requireMultilib(testcase, machine=None):
    """Skip testcase unless the host installs x86 and x86_64 together."""
    host = hostArch(machine)
    if not host.multilib:
        raise testhelp.SkipTestException(
            'needs x86_64 multilib (x86 + x86_64); host is %s' % host.name)


def requireX86_64BuildFlavor(testcase, reason=None, machine=None):
    """Skip testcase unless the build flavor is x86_64: on a host without
    x86_64 (multilib, or the named x86_64 fixture) the skip names the host
    arch; on an x86_64 host cooking another flavor it names the flavor."""
    if 'x86_64' in str(testcase.cfg.buildFlavor):
        return
    if reason is None:
        requireMultilib(testcase, machine=machine)
    else:
        requireArch(testcase, 'x86_64', reason=reason, machine=machine)
    raise testhelp.SkipTestException(
        'needs an x86_64 build flavor; buildFlavor is %s'
        % testcase.cfg.buildFlavor)


def buildX86Fixtures(testcase, machine=None, installable=False):
    """Prepare testcase to build and inspect ELF32 x86 fixtures.

    Packagepolicy only emits ELF dependencies for the instruction sets
    being built for, so on a host that cannot build x86 (aarch64) the
    test builds with 'is: x86' instead; the assertions stay x86 ones.
    With installable=True the lookup flavor (cfg.flavor) is switched to x86
    as well, for tests that find the cooked trove again by name.
    Returns the ArchInfo describing what is built: the host's own entry
    on x86-family hosts (x86_64 builds multilib), the x86 entry otherwise.
    """
    host = hostArch(machine)
    if host.name in ('x86', 'x86_64'):
        return host
    testcase.overrideBuildFlavor(ARCHES['x86'].flavor)
    if installable:
        testcase.cfg.flavor = [deps.parseFlavor(ARCHES['x86'].flavor)]
    return ARCHES['x86']
