"""LinkGroupStream carries bytes; the "link group cleared" diff marker is
b"\\0" and twm must recognise it, otherwise a file that stops being a hard
link keeps a one byte link group and its fileId no longer matches."""
import pytest

from conary import files

ONE = b'\1' * 16
ZERO = b'\0' * 16


def _file(linkGroup, data=b'a', sha1=b'\x01' * 20):
    f = files.RegularFile(b'1' * 16)
    f.inode.perms.set(0o644)
    f.inode.mtime.set(1)
    f.inode.owner.set('root')
    f.inode.group.set('root')
    f.contents = files.RegularFileStream()
    f.contents.size.set(len(data))
    f.contents.sha1.set(sha1)
    f.flags.set(0)
    if linkGroup is not None:
        f.linkGroup.set(linkGroup)
    return f


@pytest.mark.parametrize('oldGroup,newGroup', [
    (ZERO, None),      # no longer a hard link
    (None, ONE),       # becomes a hard link
    (ZERO, ONE),       # moves to another link group
    (None, None),
    (ONE, ONE),
])
def test_twm_reproduces_new_file_and_fileid(oldGroup, newGroup):
    old = _file(oldGroup)
    new = _file(newGroup, b'bb', b'\x02' * 20)
    diff = new.diff(old)
    merged = old.copy()
    merged.twm(diff, merged)
    assert merged.linkGroup() == newGroup
    assert merged.fileId() == new.fileId()


def test_clear_marker_is_bytes():
    cleared = files.LinkGroupStream()
    group = files.LinkGroupStream()
    group.set(ZERO)
    assert group.diff(cleared) == ZERO
    assert cleared.diff(group) == b'\0'
    assert cleared.freeze() == b''
