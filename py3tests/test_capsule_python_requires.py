"""Requires does not scan python or ruby files that came from a capsule.

The rpm header already carries python3.15dist(...) and python(abi)
requirements that Fedora's generators wrote, and Conary checks them as rpm:
dependencies.  Scanning the capsule's files as well repeated them as
"python: NAME" requirements and added imports that are not requirements of
the package at all: python3-referencing's tests import pytest, and
python3-libs's __pycache__ files came out as "python: __pycache__.X".  The
file: requirement for a script's interpreter is not affected.
"""
import re
from types import SimpleNamespace

import pytest

from conary.build import packagepolicy


def _policy(capsule, calls):
    pol = object.__new__(packagepolicy.Requires)
    pol.included = {}
    pol.allowableIsnSets = ()
    pol.warn = lambda *a, **k: None
    pol._checkInclusion = lambda *a, **k: True
    pol._addRequirement = lambda path, info, flags, pkgFiles, depClass: \
        calls.append(('req', info))
    pol._addPythonRequirements = lambda *a: calls.append(('python', a[0]))
    pol._addRubyRequirements = lambda *a, **k: calls.append(('ruby', a[0]))
    pol._isPython = lambda path: path.endswith('.py')
    pol._isCIL = lambda m: False
    pol.CILPolicyRE = re.compile(r'^$')
    pol._isJava = lambda m, tag: False
    pol._getDb = lambda: None
    pol._isPerl = lambda path, m, f: False
    pol.whiteOut = lambda path, pkgFiles: None
    pol.unionDeps = lambda path, pkgFiles: None
    inode = SimpleNamespace(perms=lambda: 0o755)
    f = SimpleNamespace(inode=inode)
    pol.recipe = SimpleNamespace(
        macros=SimpleNamespace(destdir='/nonexistent'),
        autopkg=SimpleNamespace(
            findComponents=lambda path: [SimpleNamespace(
                getFile=lambda p: f)]),
        magic={},
        _getCapsulePathsForFile=lambda path: ['x.rpm'] if capsule else None)
    return pol


def _script(interp):
    return SimpleNamespace(name='script', contents={'interpreter': interp})


@pytest.mark.parametrize('path,kind,interp', [
    ('/usr/lib64/python3.15/site-packages/pkg/mod.py', 'python', None),
    ('/usr/bin/tool', 'python', '/usr/bin/python3'),
    ('/usr/lib/ruby/vendor_ruby/lib.rb', 'ruby', None),
    ('/usr/bin/rtool', 'ruby', '/usr/bin/ruby'),
])
@pytest.mark.parametrize('capsule', [True, False])
def test_scan_only_for_non_capsule_files(path, kind, interp, capsule):
    calls = []
    pol = _policy(capsule, calls)
    pol.recipe.magic = {path: _script(interp) if interp else None}
    pol.doFile(path)
    scanned = [c for c in calls if c[0] == kind]
    assert bool(scanned) is (not capsule), calls
    # the interpreter's file: requirement is independent of the scan
    if interp:
        assert ('req', interp) in calls
