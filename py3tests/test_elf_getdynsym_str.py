"""elf.getDynSym returns symbol names as str (UTF-8, surrogateescape)."""
import subprocess

import pytest

from conary.lib import elf


@pytest.fixture
def probe_so(tmp_path):
    src = tmp_path / 'probe.c'
    src.write_text('int conary_probe(void) { return 1; }\n')
    out = tmp_path / 'probe.so'
    subprocess.run(['gcc', '-shared', '-fPIC', '-o', str(out), str(src)],
                   check=True)
    return str(out)


def test_get_dyn_sym_is_str(probe_so):
    syms = elf.getDynSym(probe_so)
    assert syms
    assert all(type(x) is str for x in syms)
    assert 'conary_probe' in syms


def test_get_dyn_sym_real_module():
    syms = elf.getDynSym(elf.__file__)
    assert all(type(x) is str for x in syms)
    assert 'PyInit_elf' in syms
    assert any(x.startswith('PyInit_') for x in syms)


def test_get_dyn_sym_non_elf_raises(tmp_path):
    f = tmp_path / 'plain'
    f.write_text('not an elf file\n')
    with pytest.raises(elf.error):
        elf.getDynSym(str(f))
