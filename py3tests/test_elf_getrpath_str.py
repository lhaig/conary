"""elf.getRPATH returns str (UTF-8, surrogateescape) and magic exposes it."""
import os
import subprocess

import pytest

from conary.lib import elf, magic

CASES = [
    (['-Wl,-rpath,/foo'], '/foo'),
    (['-Wl,-rpath,/foo', '-Wl,-rpath,/bar'], '/foo:/bar'),
    (['-Wl,-rpath,/foo', '-Wl,--enable-new-dtags'], '/foo'),
    (['-Wl,-rpath,'], ''),
]


@pytest.fixture
def build(tmp_path):
    src = tmp_path / 'foo.c'
    src.write_text('int main(void) { return 0; }\n')

    def _build(flags):
        out = tmp_path / 'foo'
        subprocess.run(['gcc', '-o', str(out), str(src)] + flags, check=True)
        return str(out)
    return _build


@pytest.mark.parametrize('flags,expected', CASES)
def test_get_rpath_is_str(build, flags, expected):
    path = build(flags)
    rpath = elf.getRPATH(path)
    assert type(rpath) is str
    assert rpath == expected


def test_get_rpath_none_without_rpath(build):
    assert elf.getRPATH(build([])) is None


def test_get_rpath_non_utf8_roundtrips(build):
    path = build([os.fsdecode(b'-Wl,-rpath,/foo\xff')])
    rpath = elf.getRPATH(path)
    assert type(rpath) is str
    assert rpath == '/foo\udcff'


def test_magic_contents_rpath_is_str(build):
    m = magic.magic(build(['-Wl,-rpath,/foo', '-Wl,-rpath,/bar']))
    assert type(m.contents['RPATH']) is str
    assert m.contents['RPATH'].split(':') == ['/foo', '/bar']
