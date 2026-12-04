"""TestCase.fakeChroot (trove-script tests run scripts with host-absolute
paths under a faked chroot) and PreScriptError text."""
import os

import pytest

from conary.lib import log
from conary.local import database, update
from testrunner import testhelp


class Case(testhelp.TestCase):
    def runTest(self):
        pass


# Tests take (monkeypatch, tc) in that order so tc.realRoot() runs before
# monkeypatch restores os.chroot; the other order restores the failing stub.
@pytest.fixture
def tc():
    t = Case()
    t.setUp()
    yield t
    t.realRoot()
    t.tearDown()


def _forkRun(fn):
    pid = os.fork()
    if pid == 0:
        try:
            fn()
        except BaseException:
            os._exit(3)
        os._exit(0)
    return os.waitpid(pid, 0)[1]


def _script(root, marker):
    p = root / 's.sh'
    p.write_text('#!/bin/sh\ntouch %s\n' % marker)
    p.chmod(0o700)


def _failingChroot(path):
    raise OSError('real chroot must not be called')


def test_fake_chroot_execs_inside_root_without_real_chroot(monkeypatch, tc, tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    marker = tmp_path / 'marker'
    _script(root, marker)
    monkeypatch.setattr(os, 'chroot', _failingChroot)
    tc.fakeChroot()

    def child():
        os.chroot(str(root))
        os.execve('/s.sh', ['/s.sh'], dict(os.environ))

    status = _forkRun(child)
    assert os.WIFEXITED(status)
    assert marker.exists()


def test_fake_chroot_runs_real_runTroveScript(monkeypatch, tc, tmp_path):
    root = tmp_path / 'root'
    (root / 'tmp').mkdir(parents=True)
    marker = tmp_path / 'marker2'
    monkeypatch.setattr(os, 'chroot', _failingChroot)
    monkeypatch.setattr(log, 'syslog', lambda *a, **kw: None)
    tc.mimicRoot()
    tc.fakeChroot()

    class CB:
        def __getattr__(self, name):
            return lambda *a, **kw: None

    script = ('#!/bin/sh\ntouch %s\nexit 0\n' % marker).encode()
    rc = update.runTroveScript(('foo:runtime', (None, None), (None, None),
                                False),
                               script, None, '/tmp', str(root),
                               CB(), isPre=True, scriptId='foo preupdate',
                               oldCompatClass=None, newCompatClass=None)
    assert rc == 0
    assert marker.exists()


def test_fake_chroot_dot_resets_prefix(monkeypatch, tc, tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    marker = tmp_path / 'marker3'
    _script(tmp_path, marker)
    monkeypatch.setattr(os, 'chroot', _failingChroot)
    tc.fakeChroot()

    def child():
        os.chroot(str(root))
        os.chroot('.')
        os.execve(str(tmp_path / 's.sh'), ['s.sh'], dict(os.environ))

    _forkRun(child)
    assert marker.exists()


def test_real_root_restores_originals(tc):
    chroot, execve, execl = os.chroot, os.execve, os.execl
    tc.fakeChroot()
    assert os.chroot is not chroot and os.execve is not execve
    tc.realRoot()
    assert os.chroot is chroot
    assert os.execve is execve
    assert os.execl is execl


def test_prescript_error_shows_text():
    s = str(database.PreScriptError(b'#!/bin/sh\nexit 5\n', 5, 'msg'))
    assert '#!/bin/sh' in s
    assert "b'" not in s
    assert 'Return Code=5' in s


def test_prescript_error_invalid_utf8():
    s = str(database.PreScriptError(b'#!/bin/sh\n\xff\n', 5, 'msg'))
    assert '#!/bin/sh' in s


def test_run_prescripts_message(monkeypatch):
    class UJob:
        def iterJobPreScripts(self):
            yield (('foo:runtime', (None, None), (None, None), False),
                   b'#!/bin/sh\nexit 5\n', 0, 1, 'preupdate')

        def wasPreScriptRun(self, action, job):
            return False

        def recordPreScriptRun(self, action, job):
            pass

    monkeypatch.setattr(update, 'runTroveScript', lambda *a, **kw: 5)
    db = database.Database.__new__(database.Database)
    db.root = '/'
    with pytest.raises(database.PreScriptError) as ei:
        db.runPreScripts(UJob(), None, abortOnError=True, tmpDir='/tmp')
    msg = str(ei.value)
    assert '#!/bin/sh\nexit 5' in msg
    assert "b'" not in msg
    assert 'Return Code=5' in msg
