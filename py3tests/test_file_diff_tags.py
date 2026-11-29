"""Single-byte tag compares on frozen file streams use slices."""
import os
import types

import pytest

from conary import files
from conary.local import update

PATHID = b'\x01' * 16


def _regular(tmp_path, name, data, perms):
    p = tmp_path / name
    p.write_bytes(data)
    os.chmod(str(p), perms)
    return files.FileFromFilesystem(str(p), PATHID, assumeRoot=True)


def _merge(base, head, diff):
    # only the headChanges-is-None branch touches self
    return update.FilesystemJob._mergeFile(
        types.SimpleNamespace(callback=None), base, head.fileId(), diff,
        PATHID)


def test_merge_applies_stored_diff(tmp_path):
    base = _regular(tmp_path, 'a', b'one', 0o644)
    head = _regular(tmp_path, 'b', b'one', 0o600)
    diff = head.diff(base)
    assert diff[0:1] == b'\x01'
    assert files.fieldsChanged(diff) != ['type']
    merged = _merge(base, head, diff)
    assert merged is not base
    assert merged.fileId() == head.fileId()
    assert merged.fileId() != base.fileId()


def test_merge_thaws_frozen_on_type_change(tmp_path):
    base = _regular(tmp_path, 'a', b'one', 0o644)
    d = tmp_path / 'd'
    d.mkdir()
    head = files.FileFromFilesystem(str(d), PATHID, assumeRoot=True)
    assert isinstance(head, files.Directory)
    diff = head.diff(base)
    assert diff[0:1] != b'\x01'
    merged = _merge(base, head, diff)
    assert isinstance(merged, files.Directory)
    assert merged.fileId() == head.fileId()


@pytest.mark.parametrize('stream,expected', [
    (b'\x01-', True),
    (b'\x01', True),
    (b'-abc', False),
    (b'dabc', False),
    (b'', False),
])
def test_fileStreamIsDiff(stream, expected):
    assert files.fileStreamIsDiff(stream) is expected
