"""getPackageBranchPathIds / getTrovesByPaths round-trip str paths end to end
against the real SQLite test repository."""
import os

import pytest

from conary.repository import xmlshims
from conary_test import rephelp
from testutils import sqlharness


class _Fixture(rephelp.RepositoryHelper):

    def _noTraceback(self):
        server = self.servers.getServer(0)
        with open(server.appServer.errorLog) as f:
            assert 'Traceback' not in f.read()


PATHS = ['/usr/bin/foo', '/usr/share/café/bar']


class PathIdsTest(_Fixture):

    def _commit(self, version='1.0', paths=PATHS):
        repos = self.openRepository()
        trv = self.addComponent(
            'foo:runtime', version,
            fileContents=[(p, 'contents of %s\n' % p) for p in paths])
        self.addComponent('foo:source', version)
        return repos, trv

    def _expected(self, trv):
        return dict((path, (pathId, trv.getVersion(), fileId))
                    for pathId, path, fileId, _ in trv.iterFileList())

    def _call(self, repos, trv, **kw):
        branch = trv.getVersion().branch()
        return repos.getPackageBranchPathIds('foo:source', branch, **kw)

    def testRoundTripStrPaths(self):
        repos, trv = self._commit()
        res = self._call(repos, trv, dirnames=['/usr/bin', '/usr/share/café'])
        assert set(res) == set(PATHS)
        for k in res:
            assert type(k) is str
        exp = self._expected(trv)
        for path, (pathId, ver, fileId) in res.items():
            assert type(pathId) is bytes and len(pathId) == 16
            assert type(fileId) is bytes and len(fileId) == 20
            assert pathId == exp[path][0]
            assert fileId == exp[path][2]
            assert ver == exp[path][1]
        self._noTraceback()

    def testDirnameFilter(self):
        repos, trv = self._commit()
        res = self._call(repos, trv, dirnames=['/usr/bin'])
        assert list(res) == ['/usr/bin/foo']
        res = self._call(repos, trv, dirnames=['/usr/share/café'])
        assert list(res) == ['/usr/share/café/bar']
        res = self._call(repos, trv, dirnames=['/nowhere'])
        assert res == {}
        self._noTraceback()

    def testFileIdPreference(self):
        # on CONARY_TEST_DB=postgresql this runs against PostgreSQL; make
        # sure a fallback to sqlite cannot pass for it
        want = os.environ.get('CONARY_TEST_DB', 'sqlite') or 'sqlite'
        assert sqlharness.start().getDB('testdb').driver == want
        repos, trv1 = self._commit('1.0')
        trv2 = self.addComponent(
            'foo:runtime', '2.0',
            fileContents=[(p, 'different %s\n' % p) for p in PATHS])
        self.addComponent('foo:source', '2.0')
        fileIds1 = dict((p, f) for _, p, f, _ in trv1.iterFileList())
        fileIds2 = dict((p, f) for _, p, f, _ in trv2.iterFileList())
        assert fileIds1['/usr/bin/foo'] != fileIds2['/usr/bin/foo']
        dirs = ['/usr/bin', '/usr/share/café']
        res = self._call(repos, trv1, dirnames=dirs)
        assert res['/usr/bin/foo'][2] == fileIds2['/usr/bin/foo']
        res = self._call(repos, trv1, dirnames=dirs,
                         fileIds=[fileIds1['/usr/bin/foo']])
        assert res['/usr/bin/foo'][2] == fileIds1['/usr/bin/foo']
        assert res['/usr/bin/foo'][1] == trv1.getVersion()
        assert res['/usr/share/café/bar'][2] == \
            fileIds2['/usr/share/café/bar']
        self._noTraceback()

    def testSurrogateEscapedPath(self):
        path = '/usr/share/x\udcff'
        repos, trv = self._commit(paths=['/usr/bin/foo', path])
        res = self._call(repos, trv, dirnames=['/usr/share'])
        assert list(res) == [path]
        self._noTraceback()

    def testGetTrovesByPaths(self):
        repos, trv = self._commit()
        for path in PATHS:
            res = repos.getTroveLeavesByPath([path], self.defLabel)
            assert [x[0] for x in res[path]] == ['foo:runtime'], path
            res = repos.getTroveVersionsByPath([path], self.defLabel)
            assert [x[0] for x in res[path]] == ['foo:runtime'], path
        res = repos.getTroveLeavesByPath(['/no/such'], self.defLabel)
        assert res == {'/no/such': []}
        self._noTraceback()


@pytest.mark.parametrize('path', ['/usr/bin/foo', '/usr/share/café/bar',
                                  '/x\udcff'])
def testToPathRoundTrip(path):
    shims = xmlshims.NetworkConvertors()
    out = shims.toPath(shims.fromPath(path))
    assert type(out) is str
    assert out == path


@pytest.mark.parametrize('data', ['Y2Fmw6k=', b'Y2Fmw6k='])
def testUnmarshallerBase64AcceptsStrAndBytes(data):
    from conary.lib import util
    u = util.XMLRPCUnmarshaller()
    u.end_base64(data)
    assert u._stack == [b'caf\xc3\xa9']
