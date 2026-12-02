"""Config._fileIsBinary scans the file as bytes (NUL, 0xFFFF, 0xFF without a
newline) and then checks that it decodes as UTF-8 or Windows-1252."""
import pytest

from conary.build import packagepolicy


class _Msgs:
    def __init__(self):
        self.warnings = []
        self.errors = []


def _policy():
    p = packagepolicy.Config.__new__(packagepolicy.Config)
    p.msgs = _Msgs()
    p.warn = lambda fmt, *a: p.msgs.warnings.append(fmt % a)
    p.error = lambda fmt, *a: p.msgs.errors.append(fmt % a)
    return p


@pytest.mark.parametrize('data,isBinary,warn,err', [
    (b'# plain\n', False, [], []),
    ('# café €\n'.encode('utf-8'), False, [], []),
    (b'f\0o\n', True, ['/c: file contains NULL byte'], []),
    (b'\xff\xff\xff\xff', True, ['/c: file contains 0xFFFF sequence'], []),
    # a lone 0xFF is an error (error() raises in a real build) and not UTF-8,
    # but is valid Windows-1252
    (b'\xff', False, ["/c: 'utf-8' codec can't decode byte 0xff in position"
                      " 0: invalid start byte"],
     ['/c: found 0xFF without newline']),
    # open/close quotes in Windows code page 1252 are text
    (b'# \x93foo\x94\n', False,
     ["/c: 'utf-8' codec can't decode byte 0x93 in position 2:"
      " invalid start byte"], []),
    (b'\x81\n', True,
     ["/c: 'utf-8' codec can't decode byte 0x81 in position 0:"
      " invalid start byte",
      "/c: 'charmap' codec can't decode byte 0x81 in position 0:"
      " character maps to <undefined>"], []),
])
def test_file_is_binary(tmp_path, data, isBinary, warn, err):
    fn = tmp_path / 'c'
    fn.write_bytes(data)
    p = _policy()
    assert p._fileIsBinary('/c', str(fn)) is isBinary
    assert p.msgs.warnings == warn
    assert p.msgs.errors == err
