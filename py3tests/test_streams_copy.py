"""list.copy() must not shadow InfoStream.copy() on StringsStream & co.

On Python 3 list grew copy(); with list ahead of InfoStream in the MRO,
StringsStream.copy() returned a plain list, and _mergeFileChanges put that
list in File.tags, so File.freeze() died with "'list' object has no
attribute 'freeze'".
"""
import pytest

from conary import files, streams, versions
from conary.deps import deps
from conary.local import update

PATHID = b'\x01' * 16


def _regular(path):
    return files.FileFromFilesystem(str(path), PATHID)


def test_merge_file_changes_keeps_tags_a_stream(tmp_path):
    p = tmp_path / 'f'
    p.write_bytes(b'hello\n')
    f = _regular(p)
    srcFile = _regular(p)
    srcFile.tags.set('foo')

    update._mergeFileChanges(f, srcFile)

    assert type(f.tags) is streams.StringsStream
    assert f.tags == ['foo']
    assert f.tags is not srcFile.tags
    f.tags.set('bar')
    assert srcFile.tags == ['foo']

    fid = f.fileId()
    assert isinstance(fid, bytes) and len(fid) == 20
    g = files.ThawFile(f.freeze(), PATHID)
    assert g == f
    assert g.tags == ['foo', 'bar'] or g.tags == ['bar', 'foo']
    assert g.fileId() == fid


def _strings(cls, vals):
    s = cls()
    for v in vals:
        s.set(v)
    return s


def _troves(vals):
    s = streams.ReferencedTroveList()
    s.extend(vals)
    return s


_VER = '/localhost@rpl:linux/1234567890.000:1.0-1-1'


def _tl():
    v = versions.ThawVersion(_VER)
    return _troves([
        ('foo', v, deps.parseFlavor('is: x86')),
        ('bar', v, None)])


COPY_CASES = [
    pytest.param(lambda: _strings(streams.StringsStream, ['b', 'a']),
                 id='strings'),
    pytest.param(lambda: _strings(streams.OrderedStringsStream, ['b', 'a']),
                 id='ordered'),
    pytest.param(lambda: _strings(streams.OrderedBinaryStringsStream,
                                  [b'b', b'a']), id='orderedbinary'),
    pytest.param(_tl, id='referencedtrovelist'),
]


@pytest.mark.parametrize('make', COPY_CASES)
def test_copy_returns_same_stream_type(make):
    x = make()
    y = x.copy()
    assert type(y) is type(x)
    assert y is not x
    # frozen form is the content check: a None flavor thaws as Flavor('')
    assert len(y) == len(x)
    assert y.freeze() == x.freeze()
    y.append(y[0])
    assert len(y) == len(x) + 1
