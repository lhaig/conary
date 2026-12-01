"""StreamSet subclasses that define __eq__ must keep the Py2 value hash.

Py2 inherited cstreams.StreamSet's tp_hash (streams_set.c StreamSet_Hash:
hash of the C-level freeze); Py3 sets __hash__ to None on any class that
defines __eq__ without __hash__.
"""
import pytest

from conary import files, trove, versions
from conary.deps import deps
from conary.lib import graph


def _trove(name='foo:runtime', rev='1.0-1-1'):
    v = versions.ThawVersion('/localhost@rpl:linux/1:%s' % rev)
    return trove.Trove(name, v, deps.parseFlavor(''), None)


def _regfile():
    f = files.RegularFile(None)
    f.inode.perms.set(0o644)
    f.inode.owner.set('root')
    f.inode.group.set('root')
    f.inode.mtime.set(1)
    f.contents.size.set(3)
    f.contents.sha1.set(b'\x01' * 20)
    return f


def _inode():
    i = files.InodeStream(0o644, 1, 'root', 'root')
    return i


def _troveinfo():
    ti = trove.TroveInfo()
    ti.size.set(10)
    return ti


BUILDERS = [_trove, _regfile, _inode, _troveinfo]


@pytest.mark.parametrize('build', BUILDERS)
def test_hash_is_streamset_value_hash(build):
    obj = build()
    # another test may reload the C extension, so resolve the base from the
    # object's own MRO rather than the module attribute
    base = [c for c in type(obj).__mro__ if c.__name__ == 'StreamSet'][0]
    assert hash(obj) == base.__hash__(obj)
    assert hash(obj) == hash(base.freeze(obj))


@pytest.mark.parametrize('build', BUILDERS)
def test_usable_as_dict_and_set_key(build):
    a, b = build(), build()
    assert hash(a) == hash(b)
    assert {a: 1}[b] == 1
    assert b in {a}


def test_trove_mutation_changes_hash():
    a = _trove()
    h = hash(a)
    a.troveInfo.size.set(5)
    assert hash(a) != h


def test_trove_is_graph_node():
    g = graph.DirectedGraph()
    a, b = _trove('a:runtime'), _trove('b:runtime')
    g.addNode(a)
    g.addNode(b)
    g.addEdge(a, b)
    assert g.getIndex(a) != g.getIndex(b)
    assert g.getTotalOrdering() is not None
