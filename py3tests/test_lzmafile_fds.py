"""LZMAFile must work when the parent has fd 0 or 1 closed.

The child used to close fds 0 and 1 before it looked at the input file; with
stdin closed the input file itself sat on fd 0, so the decompressor saw no
data (read() returned b'') and its pipe could be confused with the standard
descriptors.  A test run that leaves fd 0 closed made
testPreferXZoverUNLZMA fail intermittently.
"""
import os
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT = textwrap.dedent('''
    import os, sys
    sys.path.insert(0, %(root)r)
    from conary.lib import util
    for fd in %(closed)r:
        os.close(fd)
    f = open(%(data)r, 'rb')
    lz = util.LZMAFile(f)
    got = lz.read()
    lz.close()
    sys.exit(0 if got == b'Feed dog to cat' else 3)
''')


def _run(tmp_path, closed):
    tool = tmp_path / 'xz'
    tool.write_text('#!/bin/bash\n\n/bin/cat')
    tool.chmod(0o755)
    data = tmp_path / 'data'
    data.write_bytes(b'Feed dog to cat')
    script = SCRIPT % dict(root=ROOT, closed=closed, data=str(data))
    env = dict(os.environ, PATH=str(tmp_path))
    return subprocess.run([sys.executable, '-bb', '-c', script], env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, timeout=60)


@pytest.mark.parametrize('closed', [[], [0], [1], [0, 1]],
                         ids=['none', 'stdin', 'stdout', 'stdin-stdout'])
def test_read_with_standard_fds_closed(tmp_path, closed):
    proc = _run(tmp_path, closed)
    assert proc.returncode == 0, proc.stderr.decode()
