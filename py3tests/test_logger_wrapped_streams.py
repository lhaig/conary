"""When sys.stdout/sys.stderr are wrappers over some other fd (pytest
capture), the build log still receives what Python code writes to them and
what conary.lib.log emits; the wrappers are back after the log is closed.
The real log slave runs in a child process, so this runs in a subprocess."""
import os
import signal
import subprocess
import sys
import textwrap

import pytest

pytest.importorskip('termios')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT = textwrap.dedent('''
    import sys
    sys.path.insert(0, %(root)r)
    plain, xml, sub, outcap, errcap = sys.argv[1:6]
    # like pytest capture: wrappers over files that are not fds 1 and 2
    origOut = sys.stdout = open(outcap, 'w')
    origErr = sys.stderr = open(errcap, 'w')
    from conary.lib import log, logger
    lgr = logger.startLog(plain, xml, sub, withStdin=False)
    try:
        print('printed-to-stdout')
        print('printed-to-stderr', file=sys.stderr)
        log.warning('warned-through-log')
        lgr.synchronize()
    finally:
        lgr.close()
    assert sys.stdout is origOut and sys.stderr is origErr, 'not restored'
    print('after-close-stdout')
    log.warning('after-close-log')
    origOut.flush()
    origErr.flush()
''')


@pytest.fixture(scope='module')
def run(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp('wrapped')
    script = tmp_path / 'run.py'
    script.write_text(SCRIPT % {'root': ROOT})
    names = ('plain', 'xml', 'sub', 'outcap', 'errcap')
    paths = [str(tmp_path / n) for n in names]
    errfile = tmp_path / 'stderr'
    with open(errfile, 'wb') as err:
        proc = subprocess.Popen([sys.executable, '-bb', str(script)] + paths,
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=err,
                                start_new_session=True)
        try:
            rc = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            pytest.fail('logger child run timed out')
    assert rc == 0, errfile.read_bytes()
    return dict(zip(names, (open(p, 'rb').read() for p in paths)))


@pytest.mark.parametrize('text', [
    b'printed-to-stdout', b'printed-to-stderr', b'warned-through-log'])
def test_build_log_receives_wrapper_writes(run, text):
    assert text in run['plain']


def test_streams_restored_after_close(run):
    assert b'after-close-stdout' in run['outcap']
    assert b'after-close-log' in run['errcap']
    assert b'after-close' not in run['plain']
