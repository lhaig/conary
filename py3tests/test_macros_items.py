"""Macros.items() lists the macro names with their expanded values.

Python 2 code called iteritems(), which Macros overrides to walk the shadowed
parents and skip the internal _Macros* keys.  2to3 turned those calls into
items(), which on a dict subclass reads the raw dict: no parents, and the
internals.  update() copies through items(), so updating from a shadow copy
lost the parent's macros.
"""
from conary.build import macros


def _shadowed():
    m1 = macros.Macros()
    m1.a = 'a'
    m1.b = 'b'
    m2 = m1.copy()
    m2.c = 'c'
    return m1, m2


def test_items_walks_shadowed_parents_and_skips_internals():
    _m1, m2 = _shadowed()
    assert sorted(m2.items()) == [('a', 'a'), ('b', 'b'), ('c', 'c')]


def test_items_expands_references():
    m = macros.Macros()
    m.march = 'i386'
    m.target = '%(march)s-unknown-linux'
    assert sorted(m.items()) == [('march', 'i386'),
                                 ('target', 'i386-unknown-linux')]


def test_items_matches_iteritems_and_keys():
    _m1, m2 = _shadowed()
    assert sorted(m2.items()) == sorted(m2.iteritems())
    assert sorted(k for k, _v in m2.items()) == sorted(m2.keys())


def test_update_from_a_shadow_copy_takes_the_parent_macros():
    m1, m2 = _shadowed()
    m3 = macros.Macros()
    m3.d = 'd'
    m4 = m3.copy()
    m4.f = 'f'
    m2.update(m4)
    assert sorted(m2.keys()) == ['a', 'b', 'c', 'd', 'f']
    other = macros.Macros()
    other.update(m2)
    assert sorted(other.items()) == [('a', 'a'), ('b', 'b'), ('c', 'c'),
                                     ('d', 'd'), ('f', 'f')]
