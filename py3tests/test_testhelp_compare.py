"""TestCase.compareFileContents / compareFileModes return explicit bools."""
import os

import pytest

from testrunner import testhelp


class _T(testhelp.TestCase):
    def runTest(self):
        pass


@pytest.fixture
def tc():
    return _T()


def test_contents(tc, tmp_path):
    a, b, c = (tmp_path / n for n in 'abc')
    a.write_bytes(b'x\x80')
    b.write_bytes(b'x\x80')
    c.write_bytes(b'x\x81')
    assert tc.compareFileContents(str(a), str(b)) is True
    assert tc.compareFileContents(str(a), str(c)) is False
    assert tc.compareFileContents(str(a), str(tmp_path / 'missing')) is False


def test_modes(tc, tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    a.write_text('x')
    b.write_text('x')
    os.chmod(a, 0o644)
    os.chmod(b, 0o644)
    assert tc.compareFileModes(str(a), str(b)) is True
    os.chmod(b, 0o755)
    assert tc.compareFileModes(str(a), str(b)) is False
    assert tc.compareFileModes(str(a), str(tmp_path / 'missing')) is False
