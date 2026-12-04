"""Trove metadata list fields (licenses, crypto, categories, ...) read back
as str through the metadata dict, while the frozen form stays bytes."""
import pytest

from conary import trove, versions
from conary.deps import deps

LIST_KEYS = ('licenses', 'crypto', 'categories', 'bibliography', 'notes')


def _trove(**fields):
    item = trove.MetadataItem()
    for key, values in fields.items():
        stream = getattr(item, key)
        for value in values:
            stream.set(value)
    ver = versions.VersionFromString('/localhost@rpl:linux/1.0-1')
    ver.resetTimeStamps(1000000000.0)
    trv = trove.Trove('foo:source', ver, deps.Flavor())
    trv.troveInfo.metadata.addItem(item)
    return trv, item


@pytest.mark.parametrize('key', LIST_KEYS)
@pytest.mark.parametrize('given', ['GPL', b'GPL'])
def test_metadata_dict_lists_are_str(key, given):
    trv, item = _trove(**{key: [given]})
    value = trv.getMetadata()[key]
    assert value == ['GPL']
    assert all(type(x) is str for x in value)


def test_metadata_item_getitem_is_str():
    trv, item = _trove(licenses=['GPL', 'MIT'])
    assert item['licenses'] == ['GPL', 'MIT']


def test_metadata_frozen_form_stays_bytes():
    trv, item = _trove(licenses=['GPL'])
    item['licenses']
    trv.getMetadata()
    assert item.licenses == [b'GPL']
    assert type(item.licenses.freeze()) is bytes
    thawed = trove.MetadataItem(item.freeze())
    assert thawed.licenses == [b'GPL']
    assert thawed['licenses'] == ['GPL']


def test_metadata_non_utf8_roundtrips():
    trv, item = _trove(licenses=[b'caf\xe9'])
    text = item['licenses'][0]
    assert type(text) is str
    again = trove.MetadataItem()
    again.licenses.set(text)
    assert again.licenses == [b'caf\xe9']


def test_display_formats_license_without_bytes_repr():
    from conary import display
    trv, item = _trove(licenses=['GPLv3'], categories=['net'])
    fmt = display.TroveFormatter.__new__(display.TroveFormatter)
    lines = list(display.TroveFormatter.formatMetadata(fmt, trv))
    assert 'License   : GPLv3' in lines
    assert 'Category  : net' in lines
    assert not any("b'" in x for x in lines)
