"""Entitlement keys through a real repository.

The module runs on whichever backend CONARY_TEST_DB selects (sqlite by
default); `devenv/run env CONARY_TEST_DB=postgresql python3 -bb -m pytest`
runs it on PostgreSQL.  Every test asserts the backend it ran on, so a
fallback to sqlite cannot pass for PostgreSQL.
"""
import os

from conary_test import rephelp
from testutils import sqlharness

KEYS = ['plain-key', 'kéy-ünï']


def _backend():
    want = os.environ.get('CONARY_TEST_DB', 'sqlite') or 'sqlite'
    harness = sqlharness.start()
    kind = ('postgresql'
            if isinstance(harness, sqlharness.PostgreSQLHarness)
            else 'sqlite')
    assert kind == want
    return kind


class EntitlementListTest(rephelp.RepositoryHelper):

    def testListEntitlementsReturnsStr(self):
        kind = _backend()
        repos = self.openRepository()
        db = sqlharness.start().getDB('testdb')
        assert db.driver == kind
        self.addUserAndRole(repos, 'localhost', 'entuser', 'pw')
        repos.addEntitlementClass('localhost', 'ec', 'entuser')
        repos.addEntitlementKeys('localhost', 'ec', KEYS)
        got = repos.listEntitlementKeys('localhost', 'ec')
        assert type(got) is list
        assert all(type(x) is str for x in got)
        assert sorted(got) == sorted(KEYS)

    def testWireValuesAreStrAndDecodeToKeys(self):
        _backend()
        repos = self.openRepository()
        self.addUserAndRole(repos, 'localhost', 'entuser', 'pw')
        repos.addEntitlementClass('localhost', 'ec', 'entuser')
        repos.addEntitlementKeys('localhost', 'ec', KEYS)
        raw = repos.c['localhost'].listEntitlementKeys('ec')
        # the wire values are str (as on sqlite) and decode to the keys
        assert all(type(x) is str for x in raw)
        assert sorted(repos.toEntitlement(x) for x in raw) == sorted(KEYS)
        assert all(type(repos.toEntitlement(x)) is str for x in raw)
