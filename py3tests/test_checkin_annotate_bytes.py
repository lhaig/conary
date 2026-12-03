"""cvc annotate prints repository file lines, which are bytes on Python 3.

checkin._printAnnotatedLine decodes them (sha1helper.toStr), expands tabs and,
like Py2's "print x,", adds a separating space only after a line that does
not end in a newline.
"""
import pytest

from conary import checkin


@pytest.mark.parametrize('line, expected', [
    (b'line1\n', '1.0-1 (Tset): line1\n'),
    (b'a\tb\n', '1.0-1 (Tset): a        b\n'),
    (b'no newline', '1.0-1 (Tset): no newline '),
    ('café\n'.encode(), '1.0-1 (Tset): café\n'),
])
def test_print_annotated_line(capsys, line, expected):
    checkin._printAnnotatedLine(5, '1.0-1', '(Tset):', line)
    assert capsys.readouterr().out == expected
