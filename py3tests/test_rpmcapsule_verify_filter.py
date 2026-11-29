"""rpm's own digest verification stays on unless the test harness opts out."""
import rpm

from conary.local import rpmcapsule


def test_production_default_keeps_rpm_verify(monkeypatch):
    monkeypatch.setattr(rpmcapsule, 'SKIP_RPM_VERIFY', False)
    flags = rpmcapsule.rpmProbFilter()
    assert not flags & rpm.RPMPROB_FILTER_VERIFY
    assert flags & rpm.RPMPROB_FILTER_REPLACEPKG


def test_module_default_is_off():
    import importlib
    import sys
    saved = sys.modules.pop('conary.local.rpmcapsule')
    try:
        fresh = importlib.import_module('conary.local.rpmcapsule')
        assert fresh.SKIP_RPM_VERIFY is False
    finally:
        sys.modules['conary.local.rpmcapsule'] = saved


def test_harness_opt_out_adds_verify_filter(monkeypatch):
    monkeypatch.setattr(rpmcapsule, 'SKIP_RPM_VERIFY', True)
    assert rpmcapsule.rpmProbFilter() & rpm.RPMPROB_FILTER_VERIFY
