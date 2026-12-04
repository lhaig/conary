"""trove.VersionedDigitalSignatures orders two entries that share version
and digest by their signatures' frozen bytes.  DigitalSignatures had no
ordering (Py2 fell back to object addresses, an arbitrary tie order), so
on Py3 sorting such entries -- VersionedSignaturesSet.freeze() sorts its
items -- raised TypeError and signing a trove failed (sigtest
testSignTrove, depending on hash order)."""
import pytest

from conary import trove


def _vds(fingerprint, signature):
    vds = trove.VersionedDigitalSignatures()
    vds.version.set(0)
    vds.digest.set(b'\x01' * 20)
    sig = trove.DigitalSignature()
    sig.fingerprint.set(fingerprint)
    sig.signature.set(signature)
    sig.timestamp.set(1000)
    vds.signatures.addStream(trove._DIGSIGS_DIGSIGNATURE, sig)
    return vds


@pytest.mark.parametrize('first, second', [
    (('AAAA', b'sig-a'), ('BBBB', b'sig-b')),
    (('BBBB', b'sig-b'), ('AAAA', b'sig-a')),
])
def test_tied_version_and_digest_sort_by_frozen_signatures(first, second):
    a, b = _vds(*first), _vds(*second)
    ordered = sorted([a, b])
    frozen = [x.signatures.freeze() for x in ordered]
    assert frozen == sorted(frozen)


def test_equal_entries_compare_equal():
    a, b = _vds('AAAA', b'sig-a'), _vds('AAAA', b'sig-a')
    assert not a < b and not b < a


def test_signatures_set_freeze_with_tied_entries():
    sigs = trove.VersionedSignaturesSet()
    sigs.addStream(1, _vds('BBBB', b'sig-b'))
    sigs.addStream(1, _vds('AAAA', b'sig-a'))
    frozen = sigs.freeze()
    # deterministic: the same set built in the other order freezes the same
    other = trove.VersionedSignaturesSet()
    other.addStream(1, _vds('AAAA', b'sig-a'))
    other.addStream(1, _vds('BBBB', b'sig-b'))
    assert other.freeze() == frozen
