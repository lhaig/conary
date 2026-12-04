"""cvc explain output must not depend on whether the compiler dedents docstrings.

Python 3.13+ strips docstring indentation at compile time; <=3.12 keeps it.
Pinned form: the body is indented 4 spaces, the first (blank) line is kept and
the trailing whitespace-only line becomes ''.
"""
import pydoc

import pytest

from conary import conarycfg
from conary.build import explain


def _capture(monkeypatch):
    got = []
    monkeypatch.setattr(pydoc, 'pager', got.append)
    return got


class Compiled:
    """
    NAME
    ====
    B{Dummy} text
    """


class Indented12:
    pass


Indented12.__doc__ = ('\n            NAME\n            ====\n'
                      '            B{Dummy} text\n            ')


class Dedented:
    pass


Dedented.__doc__ = '\nNAME\n====\nB{Dummy} text\n'

EXPECTED = ('Conary API Documentation: \x1b[1mX.%s\x1b[21m\n\n'
            '\x1b[1mNAME\x1b[21m\n'
            '    \x1b[1mDummy\x1b[21m text\n')


@pytest.mark.parametrize('klass', [Compiled, Indented12, Dedented])
def test_formatdoc_independent_of_compiler(monkeypatch, klass):
    got = _capture(monkeypatch)
    explain._formatDoc('X', klass)
    assert got == [EXPECTED % klass.__name__]


@pytest.mark.parametrize('doc', [
    '\n    a\n    b\n    ',
    '\na\nb\n',
    '\n        a\n        b\n        ',
])
def test_normalize(doc):
    assert explain._normalizeDocString(doc) == '\n    a\n    b\n'


def test_normalize_keeps_nested_indent():
    assert explain._normalizeDocString('\n  a\n    b\n') == '\n    a\n      b\n'


def test_docclass_headers_stay_at_column_zero(monkeypatch):
    got = _capture(monkeypatch)
    explain.docClass(conarycfg.ConaryConfiguration(False), 'GroupSetRecipe')
    text = got[0]
    assert '\n\x1b[1mBuild Actions\x1b[21m:\n    ' in text
    assert '\n    \x1b[1mBuild Actions' not in text
