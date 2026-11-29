"""Config-file diffs are bytes end to end (fileContentsDiff -> patch.patch),
and RegularFile.restore builds str temp paths on the accelerated path."""
import gzip
import os

import pytest

from conary import files
from conary.lib import patch, util
from conary.repository import changeset, filecontents

PATHID = b'\x02' * 16
NO_NL = b'\\ No newline at end of file\n'


def _config(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    f = files.FileFromFilesystem(str(p), PATHID, assumeRoot=True)
    f.flags.isConfig(set=True)
    return f, filecontents.FromString(data)


PAIRS = [
    pytest.param(b'one\ntwo\nthree\n', b'one\ntwo\xc3\xa9\nthree\n',
                 False, id='utf8'),
    pytest.param(b'caf\xe9\nline\n', b'caf\xff\nline\nmore\n',
                 False, id='latin1-and-ff'),
    pytest.param(b'a\nb\nc\n', b'a\nb\nc', True, id='new-no-newline'),
    pytest.param(b'a\nb\nc', b'a\nb\nc\nd\n', True, id='old-no-newline'),
    pytest.param(b'', b'x\xff\ny\n', False, id='empty-to-content'),
]


def _stored(tmp_path, old, new):
    oldF, oldC = _config(tmp_path, 'old', old)
    newF, newC = _config(tmp_path, 'new', new)
    contType, cont = changeset.fileContentsDiff(oldF, oldC, newF, newC)
    return contType, cont.get().readlines()


@pytest.mark.parametrize('old,new,magic', PAIRS)
def test_diff_roundtrip_through_patch(tmp_path, old, new, magic):
    contType, diff = _stored(tmp_path, old, new)
    assert contType == changeset.ChangedFileTypes.diff
    assert all(type(x) is bytes for x in diff)
    assert (NO_NL in diff) is magic

    newLines, failed = patch.patch(old.splitlines(True), diff)
    assert not failed
    assert type(b''.join(newLines)) is bytes
    assert b''.join(newLines) == new

    if magic:
        # patch.reverse has never carried the "No newline" marker across
        # (pre-existing, same as Python 2); only the forward leg is exact.
        return
    back, failed = patch.patch(new.splitlines(True),
                               list(patch.reverse(diff)))
    assert not failed
    assert b''.join(back) == old


def test_identical_empty_is_plain_file(tmp_path):
    contType, diff = _stored(tmp_path, b'', b'')
    assert contType == changeset.ChangedFileTypes.file
    assert diff == []


def test_str_api_unchanged():
    d = list(patch.unifiedDiff(['a\n', 'b\n'], ['a\n', 'c'], 'o', 'n'))
    assert all(type(x) is str for x in d)
    assert '\\ No newline at end of file\n' in d
    new, failed = patch.patch(['a\n', 'b\n'], d[2:])
    assert not failed and ''.join(new) == 'a\nc'


def test_restore_keepTempfile_builds_str_paths(tmp_path):
    assert util.sha1Uncompress is not None, 'C accelerator missing'
    payload = b'payload \xff bytes\n'
    gz = tmp_path / 'payload.gz'
    gz.write_bytes(gzip.compress(payload))
    f = files.FileFromFilesystem(str(gz), PATHID, assumeRoot=True)
    with open(str(gz), 'rb') as fh:
        nested = util.SeekableNestedFile(fh, gz.stat().st_size, 0)
        cont = filecontents.FromFile(nested, compressed=True)
        assert hasattr(cont.get(), '_fdInfo')
        target = str(tmp_path / 'out' / 'target')
        ptr = f.restore(cont, str(tmp_path), target, keepTempfile=True,
                        nameLookup=False)
    assert type(ptr) is str
    assert ptr.endswith('.ptr')
    assert os.stat(ptr).st_ino == os.stat(target).st_ino
    with open(target, 'rb') as fh:
        assert fh.read() == payload
    with open(ptr, 'rb') as fh:
        assert fh.read() == payload


def test_restore_without_keepTempfile(tmp_path):
    payload = b'plain\n'
    gz = tmp_path / 'p.gz'
    gz.write_bytes(gzip.compress(payload))
    f = files.FileFromFilesystem(str(gz), PATHID, assumeRoot=True)
    with open(str(gz), 'rb') as fh:
        nested = util.SeekableNestedFile(fh, gz.stat().st_size, 0)
        cont = filecontents.FromFile(nested, compressed=True)
        target = str(tmp_path / 't2')
        assert f.restore(cont, str(tmp_path), target,
                         nameLookup=False) == target
    assert open(target, 'rb').read() == payload
