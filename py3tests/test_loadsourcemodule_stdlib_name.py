"""util.loadSourceModule must not leave a stdlib-named module in sys.modules.

Component filter files (config/components/base/locale.py) are loaded by file
name.  Left in sys.modules as 'locale', the file shadowed the real module and
gettext (optparse usage()) died with "module 'locale' has no attribute
'normalize'".
"""
import sys

import pytest

from conary.lib import util


def _write(tmp_path, name, body):
    path = tmp_path / (name + '.py')
    path.write_text(body)
    return str(path)


def test_stdlib_named_file_keeps_real_module(tmp_path):
    import locale
    path = _write(tmp_path, 'locale', "filters = ['x']\n")
    mod = util.loadSourceModule('locale', path)
    assert mod.filters == ['x']
    assert sys.modules['locale'] is locale
    assert hasattr(sys.modules['locale'], 'normalize')


def test_stdlib_named_file_not_imported_yet_is_not_left_behind(tmp_path):
    # a stdlib module nobody has imported: the load must not register it
    name = 'this'
    saved = sys.modules.pop(name, None)
    try:
        path = _write(tmp_path, name, "filters = []\n")
        util.loadSourceModule(name, path)
        assert name not in sys.modules
    finally:
        sys.modules.pop(name, None)
        if saved is not None:
            sys.modules[name] = saved


def test_other_names_are_registered(tmp_path):
    path = _write(tmp_path, 'conarytest_plain_mod', "VALUE = 3\n")
    try:
        mod = util.loadSourceModule('conarytest_plain_mod', path)
        assert sys.modules['conarytest_plain_mod'] is mod
    finally:
        sys.modules.pop('conarytest_plain_mod', None)


def test_failed_load_restores_previous(tmp_path):
    import locale
    path = _write(tmp_path, 'locale', "raise RuntimeError('boom')\n")
    with pytest.raises(RuntimeError):
        util.loadSourceModule('locale', path)
    assert sys.modules['locale'] is locale
