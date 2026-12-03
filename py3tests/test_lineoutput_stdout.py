"""callbacks.LineOutput writes to the sys.stdout current at construction.

The default was bound at import time (def __init__(self, f=sys.stdout)), so a
caller that replaced sys.stdout afterwards (captured output, a redirected
cvc/conary run) never saw "Applying update job" lines.
"""
import io
import sys

from conary import callbacks


def test_default_is_current_stdout(monkeypatch):
    buf = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', buf)
    out = callbacks.LineOutput()
    assert out.out is buf
    out.out.write('hello\n')
    assert buf.getvalue() == 'hello\n'
    out.last = 0   # keep __del__ quiet


def test_explicit_stream_is_used(monkeypatch):
    mine = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', io.StringIO())
    out = callbacks.LineOutput(mine)
    assert out.out is mine
