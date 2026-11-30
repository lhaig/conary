"""The pydeps helper process must not run with conary/lib on sys.path."""
import os
import subprocess
import sys

import pytest

from conary.lib import pydeps

LIBDIR = os.path.dirname(os.path.abspath(pydeps.__file__))


def _stdlibDirs():
    return [os.path.dirname(os.__file__)]


def _write(path, text):
    with open(path, 'w') as f:
        f.write(text)
    return str(path)


@pytest.fixture
def finder(tmp_path):
    pkg = tmp_path / 'pkg'
    pkg.mkdir()
    errors = []
    proxy = pydeps.moduleFinderProxy(
        sys.executable, str(tmp_path), '/usr/lib',
        [str(pkg)] + _stdlibDirs(), lambda *a: errors.append(a))
    try:
        yield proxy, pkg
    finally:
        proxy.close()
    assert not errors


def _deps(proxy, path):
    proxy.load_file(path)
    return proxy.getDepsForPath(path)


def test_discovers_dependencies(finder):
    proxy, pkg = finder
    a = _write(pkg / 'a.py', 'import b\nimport os\n')
    _write(pkg / 'b.py', 'x = 1\n')
    data = _deps(proxy, a)
    assert data['result'] == 'ok'
    paths = {os.path.basename(p) for p in data['paths']}
    assert {'b.py', 'os.py'} <= paths
    assert not data['missing']


def test_missing_module(finder):
    proxy, pkg = finder
    c = _write(pkg / 'c.py', 'import bogus_not_here\n')
    data = _deps(proxy, c)
    assert data['result'] == 'ok'
    # get_missing returns module names (str), collected into a set
    assert isinstance(data['missing'], set)
    assert all(type(m) is str for m in data['missing'])
    assert 'bogus_not_here' in data['missing']


def test_syntax_error_is_invalid(finder):
    proxy, pkg = finder
    d = _write(pkg / 'd.py', 'def (:\n')
    assert _deps(proxy, d) == {'result': 'invalid'}


def test_helper_argv_keeps_script_dir_off_sys_path(tmp_path):
    # a stdlib-named module next to the script (as conary/lib/enum.py sits
    # next to pydeps.py) must not shadow the stdlib in the helper
    _write(tmp_path / 'enum.py', 'raise ImportError("shadowed")\n')
    probe = _write(tmp_path / 'probe.py',
        'import sys, enum\n'
        'print(enum.__file__)\n'
        'print(sys.argv[0])\n'
        'print(__name__)\n'
        'print(repr(sys.path))\n')
    out = subprocess.run(pydeps._helperArgv(sys.executable, probe),
                         cwd=str(tmp_path), capture_output=True, text=True,
                         check=True).stdout.splitlines()
    assert os.path.dirname(out[0]) == os.path.dirname(os.__file__)
    assert out[1] == probe
    assert out[2] == '__main__'
    assert LIBDIR not in out[3]
    assert str(tmp_path) not in out[3]
    assert "''" not in out[3]


def test_helper_argv_does_not_mention_sys_path(tmp_path):
    # bootstrap python wrappers answer "sys.path" queries by matching the
    # argument text; the helper start must not look like one
    argv = pydeps._helperArgv('/usr/conary/bin/python3', '/x/pydeps.py')
    assert 'sys.path' not in ' '.join(argv)
    assert argv[-1] == '/x/pydeps.py'


def test_search_path_without_stdlib(tmp_path):
    # a bootstrap python reports only its own tree; the helper must still
    # find the packaged modules (modulefinder imports stdlib lazily)
    lp = tmp_path / 'lp'
    (lp / 'logging').mkdir(parents=True)
    _write(lp / 'logging' / '__init__.py', '')
    _write(lp / 'logging' / 'handlers.py', '')
    boot = _write(tmp_path / 'boot', 'from logging import handlers\n')
    proxy = pydeps.moduleFinderProxy(
        sys.executable, str(tmp_path), '/usr/lib', [str(lp)],
        lambda *a: None)
    try:
        data = _deps(proxy, boot)
    finally:
        proxy.close()
    assert data['result'] == 'ok'
    assert not data['missing']
    assert {os.path.relpath(p, str(lp)) for p in data['paths']} == {
        'logging/__init__.py', 'logging/handlers.py'}
