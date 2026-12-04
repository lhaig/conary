"""Output and ordering paths that mixed bytes with text or compared objects
that have no ordering."""
import io
import sys

import pytest

from conary import display, versions
from conary.repository import changeset


class _Tie(object):
    """Stands in for a Trove: no ordering."""
    def __init__(self, name):
        self.name = name


# --- display: file contents are bytes on stdout --------------------------

def _textStdout():
    raw = io.BytesIO()
    return raw, io.TextIOWrapper(raw, encoding='utf-8', write_through=False)


def test_copy_to_stdout_keeps_order_with_text(monkeypatch):
    raw, out = _textStdout()
    monkeypatch.setattr(sys, 'stdout', out)
    print('header')
    display._copyToStdout(io.BytesIO(b'body\n' * 500))
    print('trailer')
    out.flush()
    data = raw.getvalue()
    assert data == b'header\n' + b'body\n' * 500 + b'trailer\n'


def test_copy_to_stdout_binary_bytes(monkeypatch):
    raw, out = _textStdout()
    monkeypatch.setattr(sys, 'stdout', out)
    display._copyToStdout(io.BytesIO(b'\xff\xfe\x00bin'))
    assert raw.getvalue() == b'\xff\xfe\x00bin'


def test_copy_to_stdout_without_buffer(monkeypatch):
    out = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', out)
    display._copyToStdout(io.BytesIO('café\n'.encode('utf-8')))
    assert out.getvalue() == 'café\n'


# --- changeset exploder restore order ------------------------------------

def test_restore_list_ties_do_not_compare_troves():
    a, b = _Tie('a'), _Tie('b')
    lst = [(b'2', b'f', 'p', a), (b'1', b'f', 'p', b), (b'1', b'f', 'p', a),
           (b'1', b'e', 'q', b)]
    changeset._sortRestoreList(lst)
    # ordered by (pathId, fileId, path); equal keys keep visiting order
    assert lst == [(b'1', b'e', 'q', b), (b'1', b'f', 'p', b),
                   (b'1', b'f', 'p', a), (b'2', b'f', 'p', a)]


# --- VersionSequence ordering of labels (CNY-2020) -----------------------

def _seq(name):
    return versions.VersionSequence([versions.Label(name)])


def test_version_sequence_labels_order_by_name():
    v1, v2 = _seq('foo@bar:baz'), _seq('foo@bar:beep')
    assert v1 < v2 and v2 > v1
    assert not v1 > v2
    assert versions.cmp(v1, v2) == -1
    assert versions.cmp(v2, v1) == 1
    assert versions.cmp(v1, v1) == 0
    assert sorted([v2, v1]) == [v1, v2]


def test_version_sequence_other_classes_stay_unordered():
    v1 = _seq('foo@bar:baz')
    v3 = versions.VersionSequence([versions.Revision('1-1-1')])
    with pytest.raises(TypeError):
        v1 < v3
    with pytest.raises(TypeError):
        v1 < 'abc'


def test_label_itself_stays_unordered():
    # the fix is local to VersionSequence; Label keeps no ordering
    with pytest.raises(TypeError):
        versions.Label('a@b:c') < versions.Label('a@b:d')


def test_copy_to_stdout_text_fallback_keeps_split_characters(monkeypatch):
    # a two-byte character straddling the 1024-byte chunk boundary
    import io
    import sys
    from conary import display
    data = b'a' * 1023 + 'é'.encode('utf-8') + b'z'
    out = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', out)
    display._copyToStdout(io.BytesIO(data))
    assert out.getvalue() == 'a' * 1023 + 'éz'
