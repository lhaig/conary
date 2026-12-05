"""util.genExcepthook formats the trace as text.

formatTrace writes str; the hook used to collect it in the bytes-only
BoundedStringIO, so every unexpected error ended in a TypeError that hid the
real traceback.  The stack file is bytes, syslog/debug take str.
"""
import io
import os
import re
import sys

from conary.lib import log, util


def _failing_frame_marker_for_test():
    raise ValueError("boom é sentinel")


def _run_hook(debug=False):
    hook = util.genExcepthook(debug=debug, prefix='py3test-excepthook-')
    try:
        _failing_frame_marker_for_test()
    except ValueError:
        typ, value, tb = sys.exc_info()
    err = io.StringIO()
    oldErr, oldArgv = sys.stderr, sys.argv
    oldHook = sys.excepthook
    sys.stderr = err
    sys.argv = ['/usr/bin/conary', 'update']
    try:
        hook(typ, value, tb)
    finally:
        sys.stderr, sys.argv = oldErr, oldArgv
        sys.excepthook = oldHook
    return err.getvalue()


def test_hook_reports_error_and_writes_stack_file(monkeypatch):
    monkeypatch.setattr(log, 'getVerbosity', lambda: log.WARNING)
    message = _run_hook()
    assert 'ValueError' in message
    stackfile = re.search(r'file\n(\S+py3test-excepthook-\S+\.txt)', message)
    assert stackfile, message
    path = stackfile.group(1)
    try:
        with open(path, 'rb') as fh:
            data = fh.read().decode('utf-8')
    finally:
        os.unlink(path)
    assert '_failing_frame_marker_for_test' in data
    assert 'Full stack:' in data
    assert 'boom é sentinel' in data


def test_hook_with_debug_verbosity_logs_text(monkeypatch):
    monkeypatch.setattr(log, 'getVerbosity', lambda: log.DEBUG)
    seen = []
    monkeypatch.setattr(log, 'debug', lambda msg, *a: seen.append(msg))
    _run_hook()
    assert seen and isinstance(seen[0], str)
    assert 'Full stack:' in seen[0]
