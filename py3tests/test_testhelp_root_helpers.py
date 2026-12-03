"""testhelp.TestCase root helpers: owner/group, findUnknownIds and the
mimicRoot mknod-then-chmod tolerance (filestest testBlock/testChar/testSocket/
testCachePlusId/testUnknownUser)."""
import grp
import os
import pwd

import pytest

from testrunner import testhelp


class Case(testhelp.TestCase):
    def runTest(self):
        pass


@pytest.fixture
def tc(tmp_path):
    t = Case()
    t.setUp()
    yield t
    t.realRoot()
    t.tearDown()


def test_owner_group_are_current_names(tc):
    assert tc.owner == pwd.getpwuid(os.getuid()).pw_name
    assert tc.group == grp.getgrgid(os.getgid()).gr_name


def test_find_unknown_ids_have_no_entry(tc):
    uid, gid = tc.findUnknownIds()
    assert isinstance(uid, int) and isinstance(gid, int)
    with pytest.raises(KeyError):
        pwd.getpwuid(uid)
    with pytest.raises(KeyError):
        grp.getgrgid(gid)


def test_find_unknown_ids_deterministic(tc):
    assert tc.findUnknownIds() == tc.findUnknownIds()


def test_mimic_root_mknod_then_chmod_tolerated(tc, tmp_path):
    tc.mimicRoot()
    path = str(tmp_path / 'node')
    os.mknod(path, 0o600)
    os.chmod(path, 0o644)           # no ENOENT despite the fake mknod
    assert tc.mknodLog and tc.mknodLog[0][0] == path
    assert tc.chmodLog == [(path, 0o644)]
    assert not os.path.exists(path)


def test_mimic_root_chmod_missing_path_still_raises(tc, tmp_path):
    tc.mimicRoot()
    with pytest.raises(FileNotFoundError):
        os.chmod(str(tmp_path / 'never-mknodded'), 0o644)


def test_mimic_root_chmod_existing_file_runs(tc, tmp_path):
    tc.mimicRoot()
    f = tmp_path / 'f'
    f.write_text('x')
    os.chmod(str(f), 0o600)
    assert os.stat(str(f)).st_mode & 0o777 == 0o600


def test_mimic_root_utime_after_mknod_tolerated(tc, tmp_path):
    tc.mimicRoot()
    path = str(tmp_path / 'node')
    os.mknod(path, 0o600)
    os.utime(path, (1, 1))


def test_mimic_root_utime_missing_path_still_raises(tc, tmp_path):
    tc.mimicRoot()
    with pytest.raises(FileNotFoundError):
        os.utime(str(tmp_path / 'never-mknodded'), (1, 1))


def test_real_root_restores_utime(tc, tmp_path):
    real = os.utime
    tc.mimicRoot()
    assert os.utime is not real
    tc.realRoot()
    assert os.utime is real
