import fnmatch

import pytest

from conary import checkin
from conary.lib import util


def test_live_stdlib_output():
    assert util.fnmatchTranslate('foo.recipe') == r'foo\.recipe'
    assert util.fnmatchTranslate('foo*') == 'foo.*'
    assert util.fnmatchTranslate('foo?bar') == 'foo.bar'


@pytest.mark.parametrize('raw', [
    r'(?s:foo\.recipe)\Z',
    r'(?s:foo\.recipe)\z',
    r'foo\.recipe\Z(?ms)',
    r'foo\.recipe$',
])
def test_known_suffixes(monkeypatch, raw):
    monkeypatch.setattr(fnmatch, 'translate', lambda p: raw)
    assert util.fnmatchTranslate('x') == r'foo\.recipe'


def test_unknown_suffix_raises(monkeypatch):
    monkeypatch.setattr(fnmatch, 'translate', lambda p: r'foo\.recipe\Q')
    with pytest.raises(RuntimeError, match='Unrecognized end-of-string'):
        util.fnmatchTranslate('x')


def test_makefilter_end_to_end():
    f = checkin._makeFilter(['foo.recipe', 'a*b*c'])
    assert f('foo.recipe')
    assert f('aXbYc')
    assert not f('fooXrecipe')
    assert not f('foo.recipe.bak')
