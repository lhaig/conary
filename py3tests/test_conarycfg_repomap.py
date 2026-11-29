import pytest

from conary import conarycfg

U1 = 'http://one.example.com/conary/'
U2 = 'http://two.example.com/conary/'
PAIRS = [('a.example.com', U1), ('*.b.example.com', U2)]


def test_dict_equals_pair_list():
    assert list(conarycfg.RepoMap(dict(PAIRS))) == list(
        conarycfg.RepoMap(PAIRS))


@pytest.mark.parametrize('ctor', [dict, list, conarycfg.RepoMap])
def test_find_exact_glob_case_insensitive(ctor):
    r = conarycfg.RepoMap(ctor(PAIRS) if ctor is not conarycfg.RepoMap
                          else conarycfg.RepoMap(PAIRS))
    assert r.find('A.Example.COM') == U1
    assert r['A.Example.COM'] == U1
    assert r.find('x.b.example.com') == U2
    assert r['x.b.example.com'] == U2
    assert r.find('nope.example.org') is None
    assert r.get('nope.example.org', 'dflt') == 'dflt'


def test_mirrortest_round_trip():
    r = conarycfg.RepoMap(PAIRS)
    assert list(conarycfg.RepoMap(dict(r))) == list(r)
    assert list(conarycfg.RepoMap(r)) == list(r)
    d = dict(r)
    assert d == dict(PAIRS)
    assert set(d) == {'a.example.com', '*.b.example.com'}


def test_empty_and_default():
    assert list(conarycfg.RepoMap()) == []
    assert list(conarycfg.RepoMap({})) == []
