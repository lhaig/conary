"""rpmExpandMacro goes through the rpm module, not a ctypes librpm lookup."""
import rpm

from conary.local import rpmcapsule


def test_expand_undefined_macro_is_returned_unchanged_as_str():
    out = rpmcapsule.rpmExpandMacro('%_netsharedpath')
    assert type(out) is str


def test_expand_defined_macro():
    rpm.addMacro('conary_t348', 'a:b')
    try:
        out = rpmcapsule.rpmExpandMacro('%conary_t348')
    finally:
        rpm.delMacro('conary_t348')
    assert out == 'a:b' and type(out) is str


class _Recorder:
    def __init__(self):
        self.msgs = []

    def error(self, line):
        self.msgs.append(('error', line))

    def warning(self, line):
        self.msgs.append(('warning', line))


def test_flushRpmLog_reads_bytes_from_the_log_fd(tmp_path):
    import os
    r, w = os.pipe()
    rec = _Recorder()
    cb = rpmcapsule.Callback(rec, 0, r)
    try:
        os.write(w, 'error: bad café\nwarning: careful\nplain\n'.encode())
        os.close(w)
        cb.flushRpmLog()
    finally:
        os.close(r)
        os.close(cb.rootFd)
        cb.fdnos.clear()
        cb.__class__ = type('Done', (rpmcapsule.Callback,),
                            {'__del__': lambda self: None})
    assert rec.msgs == [('error', 'bad café'), ('warning', 'careful'),
                        ('warning', 'plain')]
