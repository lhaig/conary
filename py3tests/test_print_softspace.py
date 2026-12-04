"""Py2 `print x,` softspace leftovers: no stray trailing space (Py2 parity)."""
import io

import pytest

from conary import callbacks
from conary.build import cook
from conary.local import schema


class _Tty(io.StringIO):
    def isatty(self):
        return True


def test_lineoutput_del_ends_with_cr_only():
    buf = _Tty()
    out = callbacks.LineOutput(buf)
    out.last = 3
    out.__del__()
    out.last = 0
    assert buf.getvalue().endswith('\r')
    assert not buf.getvalue().endswith('\r ')


def test_schema_message_no_shift(capsys):
    m = object.__new__(schema.SchemaMigration)
    m.msg = 'abc'
    m.message('hello')
    out = capsys.readouterr().out
    assert out == '\r   \rhello'


@pytest.mark.parametrize('flavor,expected', [
    (None, 'Created component: foo:runtime v1'),
    ('is: x86\nuse: a', 'Created component: foo:runtime v1 is: x86 use: a'),
])
def test_created_component_line(flavor, expected):
    line = cook._createdComponentLine('foo:runtime', 'v1', flavor)
    assert line == expected
    assert not line.endswith(' ')
