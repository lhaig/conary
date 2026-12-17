"""loadSourceModule with a str subclass path (a config Path) and bytecode
caching on: the subclass must not reach the code object's co_filename, which
marshal refuses ("unmarshallable object")."""
import sys

import pytest

from conary.lib import cfgtypes, util


@pytest.fixture(autouse=True)
def _bytecode_on(monkeypatch):
    monkeypatch.setattr(sys, 'dont_write_bytecode', False)
    sys.modules.pop('tmpmodule', None)
    yield
    sys.modules.pop('tmpmodule', None)


def test_path_subclass_with_bytecode_caching(tmp_path):
    f = tmp_path / 'macros'
    f.write_text("lib = 'lib'\n")
    mod = util.loadSourceModule('tmpmodule', cfgtypes._Path(str(f)))
    assert mod.lib == 'lib'
    # the second load reads the cached bytecode back
    sys.modules.pop('tmpmodule', None)
    assert util.loadSourceModule('tmpmodule', cfgtypes._Path(str(f))).lib == 'lib'
