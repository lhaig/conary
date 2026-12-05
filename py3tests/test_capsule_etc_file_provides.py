"""A capsule's files under /etc provide file: dependencies.

rpm satisfies a "/etc/crypto-policies/back-ends/krb5.config" requirement from
any file of any package.  Conary exports file: provides only for files in
binary directories (CNY-930), so krb5-libs' requirement had no provider even
though crypto-policies ships the path (as a symlink).  The distribution rule
that created the file lists (createrepo's primary filelist) covers /etc/* and
the bin directories, and Fedora's guidelines allow file requirements on those
paths only, so capsule files under sysconfdir are exported too.  Directories
are not (CNY-1721) and neither are other capsule paths or files built from
source.
"""
from types import SimpleNamespace

import pytest

from conary import files
from conary.build import packagepolicy
from conary.deps import deps


class _Flags(object):
    def __init__(self):
        self.target = False

    def isPathDependencyTarget(self, val=None):
        if val is not None:
            self.target = val
        return self.target


class _Dir(files.Directory):
    def __init__(self):
        self.flags = _Flags()


def _file():
    return SimpleNamespace(flags=_Flags())


def _provided(path, isdir, capsule):
    pol = object.__new__(packagepolicy.Provides)
    pol.binDirs = frozenset(['/usr/bin', '/usr/sbin', '/bin', '/sbin',
                             '/usr/libexec'])
    pol.sysconfDirs = frozenset(['/etc'])
    pol.recipe = SimpleNamespace(
        _getCapsulePathsForFile=lambda p: ['x.rpm'] if capsule else None)
    pkg = SimpleNamespace(provides=deps.DependencySet())
    f = _Dir() if isdir else _file()
    dirpath = path.rsplit('/', 1)[0]
    pol.addPathDeps(path, dirpath, [(pkg, f)])
    return {d.name for d in pkg.provides.iterDepsByClass(
        deps.FileDependencies)}


@pytest.mark.parametrize('path,isdir,capsule,provided', [
    # the krb5-libs case: a (symlink) file under /etc in a capsule
    ('/etc/crypto-policies/back-ends/krb5.config', False, True, True),
    ('/etc/pam.d/system-auth', False, True, True),
    ('/etc/profile', False, True, True),
    # directories never, in a capsule or not
    ('/etc/crypto-policies', True, True, False),
    # not a sysconfdir path, not a bin directory
    ('/usr/share/crypto-policies/DEFAULT/krb5.txt', False, True, False),
    ('/etcetera/file', False, True, False),
    ('/var/etc/file', False, True, False),
    # built from source: no change
    ('/etc/foo.conf', False, False, False),
    # bin directories, as before
    ('/usr/bin/tool', False, True, True),
    ('/usr/bin/tool', False, False, True),
    ('/usr/bin', True, True, False),
])
def test_file_provides(path, isdir, capsule, provided):
    assert (path in _provided(path, isdir, capsule)) is provided
