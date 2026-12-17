"""devenv/rmake_src.sh: resolves the rmake checkout for devenv/run
(it is sourced by devenv/run). Run through bash, as the script sources it."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(ROOT, 'devenv', 'rmake_src.sh')

SNIPPET = ('. "$1"; for a in ${rmake_args[@]+"${rmake_args[@]}"}; do'
           ' echo "arg=$a"; done; echo "head=$rmake_head"')


def source(root, **env):
    full = {'PATH': os.environ['PATH']}
    full.update(env)
    return subprocess.run(
        ['bash', '-c', 'set -eu; ROOT=$2; ' + SNIPPET, 'bash', HELPER,
         str(root)], env=full, capture_output=True, text=True)


@pytest.fixture
def layout(tmp_path):
    root = tmp_path / 'conary'
    root.mkdir()
    return tmp_path, root


def mkrmake(path):
    (path / 'rmake').mkdir(parents=True)
    (path / 'rmake' / '__init__.py').write_text('')
    return path


def test_default_present(layout):
    base, root = layout
    pol = mkrmake(base / 'rmake')
    r = source(root)
    assert r.returncode == 0, r.stderr
    real = os.path.realpath(pol)
    assert r.stdout.splitlines() == [
        'arg=-v', 'arg=%s:/rmake' % real, 'head=unknown']


def test_default_absent_runs_with_one_stderr_line(layout):
    base, root = layout
    r = source(root)
    assert r.returncode == 0
    assert r.stdout.splitlines() == ['head=absent']
    assert len(r.stderr.strip().splitlines()) == 1


def test_override_used(layout):
    base, root = layout
    pol = mkrmake(base / 'elsewhere')
    mkrmake(base / 'rmake')
    r = source(root, CONARY_RMAKE_SRC=str(pol))
    assert r.returncode == 0, r.stderr
    assert 'arg=%s:/rmake' % os.path.realpath(pol) in r.stdout.splitlines()


@pytest.mark.parametrize('name', ['missing', 'a:b', 'a,b', 'a b'])
def test_bad_override_exits_2(layout, name):
    base, root = layout
    mkrmake(base / 'rmake')
    target = base / name
    if name == 'missing':
        pass
    else:
        mkrmake(target)
    r = source(root, CONARY_RMAKE_SRC=str(target))
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert r.stdout == ''
    assert r.stderr.strip()


def test_override_without_package_exits_2(layout):
    base, root = layout
    (base / 'empty').mkdir()
    r = source(root, CONARY_RMAKE_SRC=str(base / 'empty'))
    assert r.returncode == 2


def test_unsafe_after_realpath_exits_2(layout):
    base, root = layout
    real = mkrmake(base / 'a:b')
    link = base / 'link'
    link.symlink_to(real)
    r = source(root, CONARY_RMAKE_SRC=str(link))
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert r.stdout == ''
