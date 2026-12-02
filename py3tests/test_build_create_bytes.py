"""r.Create accepts bytes contents (a compiled .pyc, for instance), writes
them byte-identical plus a trailing newline, and leaves str contents alone."""
import pytest

from conary.build import build


class _Macros(dict):
    __getattr__ = dict.__getitem__


class _Cfg:
    debugRecipeExceptions = True


class _Recipe:
    def __init__(self):
        self.macros = _Macros()
        self.cfg = _Cfg()
        self.buildinfo = None

    def isatty(self):
        return False


def _create(tmp_path, name, **kw):
    obj = build.Create(_Recipe(), str(tmp_path / name), **kw)
    obj.manifest = None
    # components and modes need a real recipe; only the written file matters
    obj.setComponents = lambda *a: None
    obj.chmod = lambda *a, **k: None
    obj.do(_Macros(destdir=str(tmp_path), builddir=str(tmp_path)))
    return (tmp_path / name).read_bytes()


@pytest.mark.parametrize('contents,expected', [
    (b'\x03\xf3\r\n\x00\xff\x8b', b'\x03\xf3\r\n\x00\xff\x8b\n'),
    (b'abc\n', b'abc\n'),
    (b'abc', b'abc\n'),
])
def test_create_bytes_contents(tmp_path, contents, expected):
    assert _create(tmp_path, 'f', contents=contents, macros=False) == expected


@pytest.mark.parametrize('contents,expected', [
    ('#!/usr/bin/python', b'#!/usr/bin/python\n'),
    ('x\n', b'x\n'),
    ('', b''),
])
def test_create_str_contents_unchanged(tmp_path, contents, expected):
    assert _create(tmp_path, 'f', contents=contents) == expected
