"""Python module names for provides and requirements come from one rule.

Python 3 keeps bytecode under __pycache__/NAME.cpython-315.pyc.  The Provides
side strips both, but the requirement side did not, so a .pyc found by the
module finder became "python: __pycache__.X" (and "pkg.__pycache__" for
__pycache__/__init__...), names no trove provides.
"""
import subprocess
from types import SimpleNamespace

import pytest

from conary.build import packagepolicy
from conary.deps import deps

CASES = [
    # (path as the finder reports it, module name)
    ('X/__pycache__/Y.cpython-315.pyc', 'X.Y'),
    ('a/b/__pycache__/c.cpython-315.opt-1.pyc', 'a.b.c'),
    ('pkg/__pycache__/__init__.cpython-315.pyc', 'pkg'),
    ('pkg/sub/__pycache__/__init__.cpython-312.opt-2.pyc', 'pkg.sub'),
    ('module.py', 'module'),
    ('module.pyc', 'module'),
    ('pkg/__init__.py', 'pkg'),
    ('pkg/sub/__init__.py', 'pkg.sub'),
    ('pkg/mod.py', 'pkg.mod'),
    ('pkg/_speedups.cpython-315-aarch64-linux-gnu.so', 'pkg._speedups'),
    ('module.so', 'module'),
    ('pkg/ext.abi3.so', 'pkg.ext'),
]


def _policy(cls):
    pol = object.__new__(cls)
    pol.pythonInterpRE = packagepolicy._pythonModuleTagRE
    return pol


@pytest.mark.parametrize('path,name', CASES)
def test_requires_normalizer(path, name):
    assert _policy(packagepolicy.Requires)._normalizePythonDep(path) == name


@pytest.mark.parametrize('path,name', CASES)
def test_provides_and_requires_agree(tmp_path, path, name):
    pol = _policy(packagepolicy.Provides)
    pol._getPythonFlagsFromPath = lambda p: ['3.15', 'lib64']
    pol.pythonFlagNamespace = None
    pkg = SimpleNamespace(providesMap={})
    macros = SimpleNamespace(destdir=str(tmp_path))
    if path.endswith('.so'):
        # .so files read their dynamic symbols from disk
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / 'src.c').write_text('int x;\n')
        subprocess.run(['gcc', '-shared', '-fPIC', '-o',
                        str(tmp_path / path), str(tmp_path / 'src.c')],
                       check=True)
    pol._addPythonProvidesSingle('/' + path, None, [(pkg, None)], macros,
                                 path)
    provided = {d.name for d in pkg.providesMap['/' + path]
                .iterDepsByClass(deps.PythonDependencies)}
    assert name in provided
    assert _policy(packagepolicy.Requires)._normalizePythonDep(path) == name


def test_no_pycache_in_any_name():
    req = _policy(packagepolicy.Requires)
    for path, _ in CASES:
        assert '__pycache__' not in req._normalizePythonDep(path)
