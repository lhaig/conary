"""conary_test C fixtures and interpreter-version strings stay valid on modern toolchains.

GCC 14 turns implicit declarations and return-type mismatches into errors,
and ``sys.version[0:3]`` yields "3.1" on Python 3.10+.  These guard the
fixture text only; production code takes pyver from sys.version_info.
"""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST = os.path.join(ROOT, 'conary_test')


def _read(rel):
    with open(os.path.join(TEST, rel), encoding='utf-8') as f:
        return f.read()


def test_libhello_fixture_is_valid_c99():
    from conary_test import recipes
    pre = recipes.libhelloRecipePreface
    assert 'int return_one(void) {' in pre
    assert 'void return_one' not in pre
    # user.c calls return_one(), so it needs a prototype
    assert 'int return_one(void);\nint main()' in pre


@pytest.mark.parametrize('header', ['fcntl.h', 'string.h', 'unistd.h'])
def test_tag_handler_includes_headers(header):
    from conary_test import recipes
    assert '#include <%s>' % header in recipes.simpleTagHandler
    assert 'return 0;\n}\nEOF' in recipes.simpleTagHandler


@pytest.mark.parametrize('rel', [
    'cvctest/buildtest/packagepolicytest.py',
])
def test_useshlib_has_prototype_and_int_return(rel):
    src = _read(rel)
    assert 'return ;}' not in src
    assert src.count('void shlib(void); int main(void) { shlib(); return 0;}') == 2


@pytest.mark.parametrize('rel', ['cvctest/buildtest/buildtest.py'])
def test_no_sys_version_slicing(rel):
    assert not re.search(r'sys\.version\[', _read(rel))


def test_pyver_macro_uses_version_info():
    from conary.build import packagerecipe
    import inspect
    src = inspect.getsource(packagerecipe)
    assert 'sys.version_info[0]' in src and 'sys.version_info[1]' in src
    assert 'sys.version[' not in src
