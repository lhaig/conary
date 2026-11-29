"""The logger marker protocol: bytes on the pty, str in the Lexer/writers.
The real log slave and Lexer run in a child process (startLog dup2's
fds 0-2)."""
import os
import signal
import subprocess
import sys
import textwrap

import pytest

from conary.lib import logger

pytest.importorskip('termios')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT = textwrap.dedent('''
    import sys
    sys.path.insert(0, %(root)r)
    from conary.lib import logger
    plain, xml, sub = sys.argv[1:4]
    lgr = logger.startLog(plain, xml, sub, withStdin=False)
    try:
        lgr.pushDescriptor('d1')
        lgr.addRecordData('foo', 'bar')
        lgr.write('msg1\\n')
        lgr.subscribe('.*match.*')
        lgr.write('match me\\n')
        lgr.write(b'\\xffraw\\n')
        lgr.write('f\\u00f6\\u00f6\\n')
        lgr.synchronize()
        lgr.popDescriptor('d1')
    finally:
        lgr.close()
''')


@pytest.fixture(scope='module')
def logs(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp('logger')
    script = tmp_path / 'run.py'
    script.write_text(SCRIPT % {'root': ROOT})
    paths = [str(tmp_path / n) for n in ('plain', 'xml', 'sub')]
    # Output goes to a file, not a pipe: a stuck log child would keep a
    # pipe open and defeat the timeout.  The whole session is killed on
    # timeout so no log child is orphaned.
    errfile = tmp_path / 'stderr'
    with open(errfile, 'wb') as err:
        proc = subprocess.Popen([sys.executable, '-bb', str(script)] + paths,
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=err,
                                start_new_session=True)
        try:
            rc = proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            pytest.fail('logger child run timed out')
    assert rc == 0, errfile.read_bytes()
    return [open(p, 'rb').read() for p in paths]


def test_plain_log(logs):
    plain = logs[0]
    assert b'msg1' in plain
    assert 'f\u00f6\u00f6'.encode() in plain
    assert b'\xffraw' in plain
    for word in (b'pushDescriptor', b'subscribe', b'addRecordData',
                 b'popDescriptor'):
        assert word not in plain


def test_xml_log_records_commands(logs):
    xml = logs[1]
    assert b'<foo>bar</foo>' in xml
    assert b'<descriptor>d1</descriptor>' in xml
    assert b'msg1' in xml


def test_subscription_log(logs):
    sub = logs[2]
    assert b'match me' in sub
    assert b'msg1' not in sub


def test_marker_is_str():
    lgr = logger.Logger()
    assert type(lgr.marker) is str
    assert lgr.marker == lgr.lexer.marker


class _Recorder:
    def __init__(self):
        self.chunks = []
        self.closed = False

    def write(self, text):
        self.chunks.append(text)

    def close(self):
        self.closed = True


@pytest.mark.parametrize('data', [
    'f\u00f6\u00f6'.encode(),
    '\u20ac'.encode(),
    b'a\xffb',
    b'tail\xe2\x82',  # truncated sequence at EOF
])
def test_child_logger_decodes_incrementally(monkeypatch, data):
    """One byte per read: multibyte characters must survive the split."""
    monkeypatch.setattr(logger, 'BUFFER', 1)
    master, slave = os.openpty()
    import tty
    tty.setraw(slave)
    rec = _Recorder()
    child = logger._ChildLogger(master, rec, False, False)
    os.write(slave, data)
    os.close(slave)
    try:
        child.log()
    finally:
        os.close(master)
    out = ''.join(rec.chunks)
    assert all(isinstance(c, str) for c in rec.chunks)
    # the decoded text itself, not just a round trip: surrogate escapes of
    # a split character would round trip too
    assert out == data.decode('utf-8', 'surrogateescape')
