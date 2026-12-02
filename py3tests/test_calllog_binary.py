"""The call log is a binary file of frozen records (pickle + length)."""
import os

import pytest

from conary.repository import calllog
from conary.repository.netrepos import reposlog


def _clientLog(path, readOnly=False):
    return calllog.ClientCallLogger(path, readOnly=readOnly)


def _repoLog(path, readOnly=False):
    return reposlog.RepositoryCallLogger(path, ['localhost'],
                                         readOnly=readOnly)


def _writeClient(logger):
    logger.log('http://h/', None, 'meth', ('a', 1), 'res', latency=0.5)


def _writeRepo(logger):
    logger.log('1.2.3.4', ('user', 'pw', [(0, 'ent')], None), 'meth',
               ('a',), {'k': 1}, latency=0.5)


@pytest.mark.parametrize('make,write,attr,expected', [
    (_clientLog, _writeClient, 'methodName', 'meth'),
    (_repoLog, _writeRepo, 'methodName', 'meth'),
])
def testRoundTrip(tmp_path, make, write, attr, expected):
    path = str(tmp_path / 'log')
    writer = make(path)
    write(writer)
    write(writer)
    writer.close()
    entries = list(make(path, readOnly=True))
    assert len(entries) == 2
    assert getattr(entries[0], attr) == expected


@pytest.mark.parametrize('make,write', [
    (_clientLog, _writeClient), (_repoLog, _writeRepo)])
def testGetEntry(tmp_path, make, write):
    path = str(tmp_path / 'log')
    writer = make(path)
    write(writer)
    reader = make(path, readOnly=True)
    assert reader.getEntry().methodName == 'meth'


def testEmptyRepoLogIterates(tmp_path):
    path = str(tmp_path / 'log')
    _repoLog(path).close()
    assert list(_repoLog(path, readOnly=True)) == []


def testRotationReopens(tmp_path):
    path = str(tmp_path / 'log')
    writer = _repoLog(path)
    _writeRepo(writer)
    old = writer.fobj
    os.rename(path, path + '.1')
    _writeRepo(writer)
    assert old.closed
    assert len(list(_repoLog(path, readOnly=True))) == 1
    assert len(list(_repoLog(path + '.1', readOnly=True))) == 1
