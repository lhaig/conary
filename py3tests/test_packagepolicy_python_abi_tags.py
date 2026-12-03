"""Python ABI-tagged module names in the Provides and Requires policies.

PEP 3147/488/3149 add interpreter, ABI and platform tags to compiled module
file names (foo.cpython-312-x86_64-linux-gnu.so, foo.cpython-312.opt-1.pyc,
foo.abi3.so).  These must map back to the plain module name.  PyPy tags
(pypy311-pp73-...) and Windows .pyd are out of scope.
"""
import subprocess
from types import SimpleNamespace

import pytest

from conary.build import packagepolicy
from conary.deps import deps


def _requires():
    pol = object.__new__(packagepolicy.Requires)
    pol.sonameSubtrees = set()
    packagepolicy._dependency.preProcess(pol)
    return pol


def _provides(tmp_path):
    pol = object.__new__(packagepolicy.Provides)
    pol.sonameSubtrees = set()
    packagepolicy._dependency.preProcess(pol)
    pol.pythonFlagNamespace = None
    pol.macros = SimpleNamespace(destdir=str(tmp_path))
    pol._getPythonFlagsFromPath = lambda path: ['3.12', 'lib64']
    return pol


# (file path as seen by the policy, expected module name)
CASES = [
    # py3 tags
    ('foo.cpython-312.pyc', 'foo'),
    ('foo.cpython-39.pyc', 'foo'),
    ('foo.cpython-34m.so', 'foo'),
    ('foo.cpython-313t-x86_64-linux-gnu.so', 'foo'),
    ('foo.cpython-312d-aarch64-linux-gnu.so', 'foo'),
    ('foo.cpython-312-x86_64-linux-gnu.so', 'foo'),
    ('foo.cpython-310-arm-linux-gnueabihf.so', 'foo'),
    ('foo.abi3.so', 'foo'),
    ('foo.cpython-312.opt-1.pyc', 'foo'),
    ('foo.cpython-312.opt-2.pyc', 'foo'),
    ('pkg/__init__.cpython-312.pyc', 'pkg'),
    ('pkg/sub/bar.cpython-310-x86_64-linux-gnu.so', 'pkg.sub.bar'),
    ('pkg/foomodule.cpython-312-x86_64-linux-gnu.so', 'pkg.foomodule'),
    # py2 names are unchanged
    ('foo.so', 'foo'),
    ('foo.py', 'foo'),
    ('pkg/__init__.py', 'pkg'),
    ('pkg/foo.pyc', 'pkg.foo'),
    ('foomodule.so', 'foomodule'),
    # names that look tag-like mid-path stay unchanged
    ('pkg/abi3/x.py', 'pkg.abi3.x'),
    ('py2/foo.py', 'py2.foo'),
    ('a.cpython-312/x.py', 'a.cpython-312.x'),
]


@pytest.mark.parametrize('path,expected', CASES)
def test_requires_normalize(path, expected):
    assert _requires()._normalizePythonDep(path) == expected


@pytest.mark.parametrize('path,expected', CASES)
def test_provides_file_name(tmp_path, monkeypatch, path, expected):
    # no real ELF here; the symbol provides are covered by the gcc test below
    def noElf(fname):
        raise packagepolicy.elf.error('not elf')
    monkeypatch.setattr(packagepolicy.elf, 'getDynSym', noElf)
    pol = _provides(tmp_path)
    pkg = SimpleNamespace(providesMap={})
    depPath = path
    if '__pycache__' not in depPath and depPath.endswith('.pyc'):
        depPath = depPath.rsplit('/', 1)
        depPath = '/'.join(depPath[:-1] + ['__pycache__', depPath[-1]])
    pol._addPythonProvidesSingle('/' + path, None, [(pkg, None)], pol.macros,
                                 depPath)
    names = {d.name for d in
             pkg.providesMap['/' + path].iterDepsByClass(
                 deps.PythonDependencies)}
    assert names == {expected}


@pytest.mark.parametrize('depPath,expected', [
    ('pkg/__pycache__/foo.cpython-312.pyc', 'pkg.foo'),
    ('__pycache__/foo.cpython-312.opt-1.pyc', 'foo'),
    ('pkg/__pycache__/__init__.cpython-312.pyc', 'pkg'),
])
def test_provides_pycache(tmp_path, depPath, expected):
    pol = _provides(tmp_path)
    pkg = SimpleNamespace(providesMap={})
    pol._addPythonProvidesSingle('/x.pyc', None, [(pkg, None)], pol.macros,
                                 depPath)
    names = {d.name for d in
             pkg.providesMap['/x.pyc'].iterDepsByClass(
                 deps.PythonDependencies)}
    assert names == {expected}


@pytest.mark.parametrize('relpath,symbol,expected', [
    ('pkg/foo.cpython-312-x86_64-linux-gnu.so', 'PyInit_bar',
        {'pkg.foo', 'pkg.bar'}),
    ('pkg/foo.cpython-313t-aarch64-linux-gnu.so', 'PyInit_bar',
        {'pkg.foo', 'pkg.bar'}),
    ('foo.abi3.so', 'PyInit_bar', {'foo', 'bar'}),
])
def test_provides_so_symbol(tmp_path, relpath, symbol, expected):
    src = tmp_path / 'src.c'
    src.write_text('int %s(void) { return 0; }\n' % symbol)
    out = tmp_path / relpath
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['gcc', '-shared', '-fPIC', '-o', str(out), str(src)],
                   check=True)
    pol = _provides(tmp_path)
    pkg = SimpleNamespace(providesMap={})
    path = '/' + relpath
    pol._addPythonProvidesSingle(path, None, [(pkg, None)], pol.macros,
                                 relpath, pythonVersion='3.12')
    names = {d.name for d in
             pkg.providesMap[path].iterDepsByClass(deps.PythonDependencies)}
    assert names == expected


@pytest.mark.parametrize('version,expected', [
    ('3.12', ('PyInit_',)),
    ('3.9', ('PyInit_',)),
    ('2.7', ('init',)),
    ('python3.12', ('PyInit_',)),
    ('python2.7', ('init',)),
    ('python', ('PyInit_', 'init')),
    ('', ('PyInit_', 'init')),
    (None, ('PyInit_', 'init')),
])
def test_init_prefixes(version, expected):
    assert packagepolicy.Provides._pythonInitPrefixes(version) == expected
