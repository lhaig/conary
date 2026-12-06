"""The server suites select their backend through the harness only.

Runs on whichever backend CONARY_TEST_DB selects; every test asserts the
backend it ran on.  CONARY_REPOS_DB is a Py2-era selector the harness no
longer reads, so a conary_test branch on it silently believes it is on
sqlite under CONARY_TEST_DB=postgresql.
"""
import os
import re

from conary_test import dbstoretest, rephelp
from testutils import sqlharness

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _want():
    return os.environ.get('CONARY_TEST_DB', 'sqlite') or 'sqlite'


def test_dbstoretest_does_not_read_the_legacy_selector():
    path = os.path.join(ROOT, 'conary_test', 'dbstoretest.py')
    with open(path, encoding='utf-8') as f:
        src = f.read()
    assert not re.search(r"environ[^\n]*['\"]CONARY_REPOS_DB['\"]", src)


class RepositoryBackendTest(rephelp.RepositoryHelper):

    def testRepositoryServerRunsOnSelectedBackend(self):
        want = _want()
        repos = self.openRepository()
        server = self.servers.getServer(0)
        assert server.reposDB.driver == want
        assert isinstance(sqlharness.start(), sqlharness.PostgreSQLHarness) \
            == (want == 'postgresql')
        # the repository answers through that database
        trv = self.addComponent('foo:runtime', '1.0')
        assert repos.hasTrove(*trv.getNameVersionFlavor())

    def testDbstoreUtf8UsesDriverOfTheOpenDatabase(self):
        want = _want()
        case = dbstoretest.DBStoreTest('testUTF8')
        case.setUp()
        try:
            db = case.getDB()
            assert db.driver == want
            case.testUTF8()
        finally:
            case.tearDown()
