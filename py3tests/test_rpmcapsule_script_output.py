"""rpm scriptlet output reaches the caller's stdout before doApply returns.

rpm 6 runs a lua scriptlet inside the calling process and its io.write goes
through the C stdio buffer.  When stdout is a pipe or file that buffer is only
flushed at process exit, so output that Conary's caller captures around an
update (the conary_test harness, or a wrapper reading Conary's stdout) lands
after the capture has ended.  doApply flushes C stdio once the transaction
has run.

The check runs in a subprocess so stdout is a pipe there, as it is for a
wrapper, and so the buffer starts empty.
"""
import os
import subprocess
import sys
import textwrap

import pytest

pytest.importorskip('rpm')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVE = os.path.join(ROOT, 'conary_test', 'archive')

SCRIPT = textwrap.dedent('''
    import os, sys, tempfile
    from unittest import mock
    sys.path.insert(0, %(root)r)
    sys.path.insert(0, os.path.join(%(root)r, 'py3tests'))
    from conary.local import rpmcapsule
    from test_rpmcapsule_nodeps import _op

    rpmcapsule.SKIP_RPM_VERIFY = True
    rpmcapsule.log.syslog = mock.MagicMock()
    root = sys.argv[1]

    def apply(rpmName):
        path = os.path.join(%(archive)r, rpmName)
        op = _op(root, [(mock.MagicMock(), (b'p', 'path', b'f', b's'))])
        op.doApply({(b'p', b'f'): path})

    apply('tmpwatch-2.9.7-1.1.el5.2.x86_64.rpm')

    # capture fd 1 around the update, as captureOutput does
    saved = os.dup(1)
    tmp = tempfile.TemporaryFile()
    os.dup2(tmp.fileno(), 1)
    try:
        apply('usetmpwatch-1.0-1.x86_64.rpm')
    finally:
        os.dup2(saved, 1)
        os.close(saved)
    tmp.seek(0)
    sys.stdout.write('CAPTURED:%%r\\n' %% tmp.read())
''')


def test_lua_scriptlet_output_is_flushed_inside_doapply(tmp_path):
    script = tmp_path / 'run.py'
    script.write_text(SCRIPT % {'root': ROOT, 'archive': ARCHIVE})
    root = tmp_path / 'root'
    root.mkdir()
    proc = subprocess.run([sys.executable, str(script), str(root)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr
    assert "CAPTURED:b'PRESENT\\n'" in proc.stdout.splitlines(), (
        proc.stdout, proc.stderr)
