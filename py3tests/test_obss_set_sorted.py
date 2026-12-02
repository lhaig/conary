"""OrderedBinaryStringsStream.set() keeps the members sorted and unique, as it
did in Python 2 (it inherited StringsStream.set).  The frozen form of a
trove's metadata is part of its digest, so the order a recipe's
r.Licenses(...) is given in must not change the freeze.  thaw() keeps the
frozen order."""
import pytest

from conary import streams, trove


def _frozen(*vals):
    out = b''
    for v in vals:
        out += bytes([len(v)]) + v
    return out


@pytest.mark.parametrize('given', [
    ['GPLv3', 'Apache', 'test-license'],
    ['test-license', 'GPLv3', 'Apache', 'Apache'],
    [b'GPLv3', 'Apache', b'test-license'],
])
def test_set_sorts_and_dedups(given):
    s = streams.OrderedBinaryStringsStream()
    for v in given:
        s.set(v)
    assert list(s) == [b'Apache', b'GPLv3', b'test-license']
    assert s.freeze() == _frozen(b'Apache', b'GPLv3', b'test-license')


def test_thaw_keeps_frozen_order():
    s = streams.OrderedBinaryStringsStream()
    s.thaw(_frozen(b'zeta', b'alpha'))
    assert list(s) == [b'zeta', b'alpha']
    assert s.freeze() == _frozen(b'zeta', b'alpha')


def test_metadata_item_licenses_freeze_independent_of_given_order():
    a, b = trove.MetadataItem(), trove.MetadataItem()
    for v in ('MIT', 'GPL', 'BSD'):
        a.licenses.set(v)
    for v in ('BSD', 'GPL', 'MIT'):
        b.licenses.set(v)
    assert a.freeze() == b.freeze()
    assert list(a.licenses) == [b'BSD', b'GPL', b'MIT']
