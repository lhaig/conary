"""Provides policy: python extension modules provide their init symbol.

Py2 modules export initNAME, Py3 modules export PyInit_NAME.  The symbol name
deliberately differs from the file name so that the file-name provide cannot
mask a broken symbol match.
"""
import subprocess
from types import SimpleNamespace

import pytest

from conary.build import packagepolicy
from conary.deps import deps


def _build_so(directory, relpath, symbol):
    src = directory / 'src.c'
    src.write_text('int %s(void) { return 0; }\n' % symbol)
    out = directory / relpath
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['gcc', '-shared', '-fPIC', '-o', str(out), str(src)],
                   check=True)
    return out


def _policy(tmp_path):
    pol = object.__new__(packagepolicy.Provides)
    # run the real preProcess so the production regex is what is tested;
    # it only interpolates the (empty) sonameSubtrees set
    pol.sonameSubtrees = set()
    packagepolicy._dependency.preProcess(pol)
    pol.pythonFlagNamespace = None
    pol.macros = SimpleNamespace(destdir=str(tmp_path))
    # skip flag discovery, which needs a python interpreter and database
    pol._getPythonFlagsFromPath = lambda path: ['3.12', 'lib64']
    return pol


def _names(pkg, path):
    ds = pkg.providesMap[path]
    return {d.name for d in ds.iterDepsByClass(deps.PythonDependencies)}


def _provided(pol, path, depPath, **kw):
    pkg = SimpleNamespace(providesMap={})
    pol._addPythonProvidesSingle(path, None, [(pkg, None)], pol.macros,
                                 depPath, **kw)
    return _names(pkg, path)


@pytest.mark.parametrize('relpath,depPath,symbol,version,expected,absent', [
    ('foo.so', 'foo.so', 'PyInit_bar', '3.12', {'foo', 'bar'}, set()),
    ('pkg/foo.so', 'pkg/foo.so', 'PyInit_bar', '3.12',
        {'pkg.foo', 'pkg.bar'}, set()),
    ('foo.so', 'foo.so', 'initbaz', '2.7', {'foo', 'baz'}, set()),
    ('foo.so', 'foo.so', 'initbaz', '3.12', {'foo'}, {'baz'}),
    ('foo.so', 'foo.so', 'PyInit_bar', '2.7', {'foo'}, {'bar'}),
    ('foo.so', 'foo.so', 'PyInit_bar', None, {'foo', 'bar'}, set()),
    ('foo.so', 'foo.so', 'initbaz', None, {'foo', 'baz'}, set()),
    ('foo.so', 'foo.so', 'PyInit_bar', '', {'foo', 'bar'}, set()),
    ('foo.so', 'foo.so', 'PyInit_', '3.12', {'foo'}, {''}),
])
def test_single(tmp_path, relpath, depPath, symbol, version, expected, absent):
    _build_so(tmp_path, relpath, symbol)
    pol = _policy(tmp_path)
    names = _provided(pol, '/' + relpath, depPath,
                      pythonVersion=version)
    assert expected <= names
    assert not (absent & names)


def test_add_python_provides_passes_version(tmp_path):
    _build_so(tmp_path, 'usr/lib64/python3.12/site-packages/foo.so',
              'PyInit_bar')
    pol = _policy(tmp_path)
    pol._isPythonModuleCandidate = lambda path: True
    sysPath = '/usr/lib64/python3.12/site-packages'
    pol._getPythonProvidesSysPath = lambda path: ([sysPath], '3.12')
    # version 3.12 resolves to PyInit_ only; the symbol is PyInit_bar
    pkg = SimpleNamespace(providesMap={})
    path = sysPath + '/foo.so'
    pol._addPythonProvides(path, None, [(pkg, None)], pol.macros)
    names = _names(pkg, path)
    assert {'foo', 'bar'} <= names


def test_add_python_provides_version_restricts(tmp_path):
    """Version passthrough: a 2.7 interpreter does not accept PyInit_."""
    _build_so(tmp_path, 'usr/lib64/python2.7/site-packages/foo.so',
              'PyInit_bar')
    pol = _policy(tmp_path)
    pol._isPythonModuleCandidate = lambda path: True
    sysPath = '/usr/lib64/python2.7/site-packages'
    pol._getPythonProvidesSysPath = lambda path: ([sysPath], '2.7')
    pkg = SimpleNamespace(providesMap={})
    path = sysPath + '/foo.so'
    pol._addPythonProvides(path, None, [(pkg, None)], pol.macros)
    names = _names(pkg, path)
    assert 'foo' in names and 'bar' not in names
