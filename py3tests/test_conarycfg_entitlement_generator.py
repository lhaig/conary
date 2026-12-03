import os
import sys

import pytest

from conary import conarycfg, errors

SCRIPT = """#!/bin/bash
cat <<EOFEOF
%s
EOFEOF
"""


def _load(tmp_path, content, execable=True):
    path = tmp_path / 'localhost'
    path.write_text(content)
    os.chmod(path, 0o755 if execable else 0o644)
    return str(path), conarycfg.loadEntitlement(str(tmp_path), 'localhost')


def _err(tmp_path, content, execable=True):
    with pytest.raises(errors.ConaryError) as ei:
        _load(tmp_path, content, execable)
    return str(ei.value)


def test_exec_failure_reports_traceback(tmp_path):
    # a non-script file: exec fails in the child, which must print the
    # traceback on stderr before exiting
    msg = _err(tmp_path, '<server><')
    first = msg.split('\n')[0]
    assert first == ('Entitlement generator at "%s/localhost" died with '
                     'exit status 1 - stderr output follows:' % tmp_path)
    assert 'Traceback' in msg
    assert 'no output on stderr' not in msg


def test_exit_status_stderr(tmp_path):
    script = (SCRIPT % '<server><') + "echo 'foo' > /dev/stderr\nexit 22"
    assert _err(tmp_path, script) == (
        'Entitlement generator at "%s/localhost" died with exit status 22 - '
        'stderr output follows:\nfoo\n' % tmp_path)


def test_signal_stderr(tmp_path):
    script = ('#!%s\nimport os, sys\nprint("foo\\n", file=sys.stderr)\n'
              'os.kill(os.getpid(), 9)\n' % sys.executable)
    assert _err(tmp_path, script) == (
        'Entitlement generator at "%s/localhost" died with signal 9 - '
        'stderr output follows:\nfoo\n\n' % tmp_path)


def test_non_utf8_stderr_does_not_raise(tmp_path):
    script = ("#!/bin/bash\nprintf '\\xff\\xfe' >&2\nexit 3\n")
    msg = _err(tmp_path, script)
    assert 'died with exit status 3' in msg


def test_multibyte_split_across_chunks(tmp_path):
    # 1023 ascii bytes then a 2 byte char straddles the 1024 byte read
    script = ("#!%s\nimport os,sys\nos.write(2, b'a'*1023 + "
              "'\\u00e9'.encode() + b'z')\nsys.exit(4)\n" % sys.executable)
    msg = _err(tmp_path, script)
    assert msg.endswith('a' * 1023 + 'éz')


def test_valid_generator(tmp_path):
    xml = ('<server>localhost</server><class>cls</class><key>k</key>')
    _, ent = _load(tmp_path, SCRIPT % xml)
    assert ent == ('localhost', 'cls', 'k')


def test_malformed_output(tmp_path):
    msg = _err(tmp_path, SCRIPT % '<server><')
    assert msg == ('Malformed entitlement at %s/localhost: not well-formed '
                   '(invalid token): line 1, column 22' % tmp_path)
