"""StreamCollection members that change after insertion.

Members are dict keys hashed by their frozen form, so a member changed after
addStream keeps a stale stored hash: lookup, delStream and the dedupe of an
equal member missed.  StreamCollection.rehash() rebuilds the dicts in place;
the signature paths that change a block call it."""
import pytest

from conary import streams, trove
from conary.lib.ext import pack

FP = 'ABCDEF0123456789ABCDEF0123456789ABCDEF01'
SIG = (FP, 1234567, (0x1234567890ABCDEF, 0xFEDCBA))


def _mutated_b():
    s = trove.VersionedSignaturesSet()
    s.addDigest(b'a' * 32, version=1)
    s.addPrecomputedSignature(SIG, version=1)
    return s


def _mutated_c():
    t = trove.TroveSignatures()
    t.computeDigest(1, b'msg1')
    t.computeDigest(1, b'msg2')
    return t.vSigs


class _FakeKey:
    def signString(self, digest):
        return SIG


class _FakeCache:
    def getPrivateKey(self, keyId):
        return _FakeKey()


def _mutated_a(monkeypatch):
    monkeypatch.setattr(trove.openpgpkey, 'getKeyCache',
                        lambda *a, **k: _FakeCache())
    s = trove.VersionedSignaturesSet()
    s.addDigest(b'a' * 32, version=1)
    s.sign('KEY', version=1)
    return s


BUILDERS = ['a', 'b', 'c']


def _build(kind, monkeypatch):
    if kind == 'a':
        return _mutated_a(monkeypatch)
    return {'b': _mutated_b, 'c': _mutated_c}[kind]()


@pytest.mark.parametrize('kind', BUILDERS)
def test_membership(kind, monkeypatch):
    s = _build(kind, monkeypatch)
    vds = s.getSignatures(1)
    assert vds in s.getStreams(1)


@pytest.mark.parametrize('kind', BUILDERS)
def test_delstream(kind, monkeypatch):
    s = _build(kind, monkeypatch)
    s.delStream(1, s.getSignatures(1))
    assert len(s.getStreams(1)) == 0


@pytest.mark.parametrize('kind', BUILDERS)
def test_equal_member_does_not_duplicate(kind, monkeypatch):
    s = _build(kind, monkeypatch)
    vds = s.getSignatures(1)
    s.addStream(1, trove.VersionedDigitalSignatures(vds.freeze()))
    assert len(s.getStreams(1)) == 1


@pytest.mark.parametrize('kind', BUILDERS)
def test_freeze_bytes(kind, monkeypatch):
    s = _build(kind, monkeypatch)
    expected = b''.join(pack.pack('!BSH', 1, m.freeze())
                        for m in sorted(s.getStreams(1)))
    before = s.freeze()
    assert before == expected
    s.rehash()
    assert s.freeze() == before
    assert trove.VersionedSignaturesSet(before).freeze() == before


def test_freeze_pinned_bytes_and_order():
    s = trove.VersionedSignaturesSet()
    s.addDigest(b'b' * 32, version=2)
    s.addDigest(b'a' * 32, version=1)
    s.addPrecomputedSignature(SIG, version=1)
    s.rehash()
    v1 = trove.VersionedDigitalSignatures()
    v1.version.set(1)
    v1.digest.set(b'a' * 32)
    v1.signatures.add(SIG)
    v2 = trove.VersionedDigitalSignatures()
    v2.version.set(2)
    v2.digest.set(b'b' * 32)
    expected = (pack.pack('!BSH', 1, v1.freeze()) +
                pack.pack('!BSH', 1, v2.freeze()))
    assert s.freeze() == expected
    assert s.freeze().startswith(b'\x01')
    assert trove.VersionedSignaturesSet(expected).freeze() == expected


def test_members_that_become_equal_collapse():
    s = trove.VersionedSignaturesSet()
    s.addDigest(b'a' * 32, version=1)
    s.addDigest(b'b' * 32, version=1)
    blocks = list(s.getStreams(1))
    assert len(blocks) == 2
    for b in blocks:
        b.digest.set(b'c' * 32)
    s.rehash()
    assert len(s.getStreams(1)) == 1


def test_rehash_keeps_dict_identity():
    s = _mutated_b()
    d = s.getStreams(1)
    s.rehash()
    assert s.getStreams(1) is d
    assert len(d) == 1


def test_rehash_plain_collection():
    class Col(streams.StreamCollection):
        streamDict = {1: trove.VersionedDigitalSignatures}

    c = Col()
    m = trove.VersionedDigitalSignatures()
    m.version.set(1)
    c.addStream(1, m)
    m.digest.set(b'x' * 32)
    c.rehash()
    # Without the rehash the stored hash is stale, so an equal member never
    # reaches the equality check and is added twice, whatever the hash seed.
    # (A stale 'in' miss is not asserted: a one-entry dict can still find
    # the key by slot collision on some seeds.)
    c.addStream(1, trove.VersionedDigitalSignatures(m.freeze()))
    assert len(c.getStreams(1)) == 1
    assert m in c.getStreams(1)
    c.delStream(1, m)
    assert len(c.getStreams(1)) == 0


def test_rehash_unthawed_leaves_data():
    s = _mutated_b()
    raw = s.freeze()
    t = trove.VersionedSignaturesSet(raw)
    t.rehash()
    assert t._data == raw


def test_rehash_ordered_collection_noop():
    class Ord(streams.OrderedStreamCollection):
        streamDict = {1: trove.VersionedDigitalSignatures}

    o = Ord()
    m = trove.VersionedDigitalSignatures()
    o.addStream(1, m)
    o.rehash()
    assert o.getStreams(1) == [m]
