"""FlatDataStore.hashToPath returns a str path built from a bytes digest."""
import base64
import hashlib
import os

import pytest

from conary.repository.datastore import FlatDataStore

DIGESTS = [
    b'\x00' * 20,
    bytes(range(20)),
    b'\xff' * 20,
    bytes.fromhex('5e2bd4918bd3bf0a32be16ea85c74d52bfa27cc3'),
]


@pytest.mark.parametrize('digest', DIGESTS)
def test_flat_hash_to_path_is_str(tmp_path, digest):
    store = FlatDataStore(str(tmp_path))
    path = store.hashToPath(digest)
    assert isinstance(path, str)
    expected = base64.urlsafe_b64encode(digest)[:27].decode('ascii')
    assert path == os.sep.join((str(tmp_path), expected))


def test_flat_store_roundtrip(tmp_path):
    (tmp_path / 'ds').mkdir()
    store = FlatDataStore(str(tmp_path / 'ds'))
    digest = hashlib.sha1(b'payload\n').digest()
    src = tmp_path / 'src'
    src.write_bytes(b'payload\n')
    with open(src, 'rb') as f:
        store.addFile(f, digest)
    assert store.hasFile(digest)
    assert store.openFile(digest).read() == b'payload\n'
