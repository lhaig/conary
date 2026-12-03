"""UpdateJob._loadFrozenRepr turns a damaged job file into DecodingError.

The handler named util.xmlrpclib, which the port's util never had, so any
ResponseError became AttributeError.
"""
import pytest

from conary.local import database


def _job():
    job = database.UpdateJob.__new__(database.UpdateJob)
    job._dumpVersion = 1
    return job


def test_round_trip(tmp_path):
    job = _job()
    path = str(tmp_path / 'jobfile')
    drep = {'dumpVersion': 1, 'name': 'x', 'none': None}
    job._saveFrozenRepr(path, drep)
    assert job._loadFrozenRepr(path) == drep


def test_truncated_file_is_decoding_error(tmp_path):
    path = tmp_path / 'jobfile'
    path.write_text('<?xml version="1.0"?>\n<methodResponse><params>')
    with pytest.raises(database.DecodingError):
        _job()._loadFrozenRepr(str(path))
