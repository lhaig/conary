"""Capsule installs leave dependency checks to Conary, not to rpm.

Conary records a capsule's rpm requires/provides as Conary deps and resolves
them itself.  rpm 6 aborts the whole transaction in ts.run() once ts.check()
has seen an unmet requirement and has no NODEPS filter, so doApply must not
call ts.check().  Every other problem run() reports still raises.
"""
import os
from unittest import mock

import pytest

rpm = pytest.importorskip('rpm')

from conary.local import rpmcapsule  # noqa: E402

ARCHIVE = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'conary_test', 'archive')


@pytest.fixture(autouse=True)
def _quiet_syslog(monkeypatch):
    # log.syslog is only set once the conary logger is opened
    monkeypatch.setattr(rpmcapsule.log, 'syslog', mock.MagicMock(),
                        raising=False)


def _op(root, installs=()):
    op = object.__new__(rpmcapsule.RpmCapsuleOperation)
    op.root = str(root)
    op.installs = list(installs)
    op.removes = []
    op.callback = mock.MagicMock()
    op.fsJob = mock.MagicMock()
    op.fsJob.getRestoreSize.return_value = 0
    op.db = mock.MagicMock()
    op.db.findByNames.return_value = []
    op.db.iterTroves.return_value = []
    return op


class FakeTransactionSet:
    def __init__(self, runResult):
        self.runResult = runResult
        self.checkCalled = False

    def dbMatch(self):
        return []

    def setFlags(self, flags):
        pass

    def setProbFilter(self, flags):
        pass

    def getKeyring(self):
        return None

    def setKeyring(self, keyring):
        pass

    def check(self):
        self.checkCalled = True
        return [('x', (rpm.RPMPROB_REQUIRES, 'x', 0))]

    def order(self):
        pass

    def getKeys(self):
        return None

    def run(self, cb, data):
        return self.runResult


@pytest.mark.parametrize('probType', [
    rpm.RPMPROB_DISKSPACE, rpm.RPMPROB_FILE_CONFLICT, rpm.RPMPROB_BADARCH])
def test_non_dependency_problem_still_raises(tmp_path, monkeypatch, probType):
    ts = FakeTransactionSet([('x', (probType, '', 0))])
    monkeypatch.setattr(rpm, 'TransactionSet', lambda *a, **k: ts)
    with pytest.raises(ValueError, match=str(probType)):
        _op(tmp_path).doApply({})
    assert not ts.checkCalled


def test_no_problems_and_no_check(tmp_path, monkeypatch):
    ts = FakeTransactionSet(None)
    monkeypatch.setattr(rpm, 'TransactionSet', lambda *a, **k: ts)
    _op(tmp_path).doApply({})
    assert not ts.checkCalled


def test_real_rpm_installs_despite_unmet_requires(tmp_path, monkeypatch):
    # the archive rpms carry no digest; the conary test harness opts out too
    monkeypatch.setattr(rpmcapsule, 'SKIP_RPM_VERIFY', True)
    # failpost requires /bin/sh and aaa_first, neither is in the empty root
    rpmPath = os.path.join(ARCHIVE, 'failpost-1.0-1.noarch.rpm')
    op = _op(tmp_path, [(mock.MagicMock(), (b'p', 'path', b'f', b's'))])
    op.doApply({(b'p', b'f'): rpmPath}, noScripts=True)
    ts = rpm.TransactionSet(str(tmp_path), rpm._RPMVSF_NOSIGNATURES)
    names = sorted(h['name'] for h in ts.dbMatch())
    assert names == ['failpost']
