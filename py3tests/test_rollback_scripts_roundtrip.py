"""_RollbackScripts.save/load keeps trove scripts as bytes."""
import pytest

from conary import versions
from conary.cmds import rollbacks
from conary.deps import deps


def _job():
    v = versions.VersionFromString('/localhost@rpl:linux/1.0-1-1')
    return ('foo:run', (None, None), (v, deps.parseFlavor('')), False)


@pytest.mark.parametrize('script', [
    b'#!/bin/sh\necho hi\n',
    b'#!/bin/sh\necho caf\xc3\xa9 \x80\xff\n',
    '#!/bin/sh\necho café\n',
])
def test_save_load_roundtrip_bytes(tmp_path, script):
    rbs = rollbacks._RollbackScripts()
    rbs.add(_job(), script, 1, 2)
    rbs.save(str(tmp_path))
    loaded = list(rollbacks._RollbackScripts.load(str(tmp_path)))
    assert len(loaded) == 1
    idx, job, got, old, new = loaded[0]
    assert isinstance(got, bytes)
    expect = script.encode('utf-8') if isinstance(script, str) else script
    assert got == expect
    assert (old, new) == (1, 2)
    assert job[0] == 'foo:run'

