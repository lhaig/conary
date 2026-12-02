"""Rollback listings sort (name, oldVer, oldFlv, newVer, newFlv) tuples whose
old fields are None for installs; Py2 ordered None first."""
import io
import types

import pytest

from conary import conarycfg, versions
from conary.cmds import rollbacks
from conary.deps import deps

V1 = versions.VersionFromString('/localhost@rpl:linux/1.0-1-1')
V2 = versions.VersionFromString('/localhost@rpl:linux/2.0-1-1')
F = deps.parseFlavor('')


def _pkg(name, oldV, oldF, newV, newF):
    return types.SimpleNamespace(
        getName=lambda: name, getOldVersion=lambda: oldV,
        getOldFlavor=lambda: oldF, getNewVersion=lambda: newV,
        getNewFlavor=lambda: newF)


def _rollback():
    cs = types.SimpleNamespace(
        iterNewTroveList=lambda: iter([_pkg('foo', V1, F, V2, F),
                                       _pkg('foo', None, None, V2, F)]),
        getOldTroveList=lambda: [])
    return types.SimpleNamespace(iterChangeSets=lambda: iter([cs]))


@pytest.fixture
def cfg():
    cfg = conarycfg.ConaryConfiguration(False)
    cfg.installLabel = V2.branch().label()
    return cfg


def test_formatRollbacks_same_name_install_and_update(cfg):
    out = io.StringIO()
    rollbacks.formatRollbacks(cfg, [('r.0', _rollback())], stream=out)
    lines = [l.split()[0] for l in out.getvalue().splitlines()
             if 'foo' in l]
    # the install (old None) sorts first
    assert lines == ['erased:', 'updated:']


def test_formatRollbacksAsUpdate_same_name_install_and_update(cfg, capsys):
    rollbacks.formatRollbacksAsUpdate(cfg, [_rollback()])
    lines = [l.split()[0] for l in capsys.readouterr().out.splitlines()
             if 'foo' in l]
    assert lines == ['Install', 'Update']
