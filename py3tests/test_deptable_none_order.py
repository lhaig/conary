"""Jobs with None versions/flavors (installs and erases) sort None first in
DependencyChecker._stronglyConnect, as they did under Python 2."""
import functools

from conary import versions
from conary.deps import deps
from conary.lib import graph
from conary.local import deptable


def _checker():
    dc = object.__new__(deptable.DependencyChecker)
    dc.g = graph.DirectedGraph()
    dc.nodes = [None]
    dc.newInfoToNodeId = {}
    dc.oldInfoToNodeId = {}
    dc.done = lambda: None
    return dc


def _ver(rev):
    return versions.VersionFromString('/localhost@rpl:linux/%s-1-1' % rev)


def test_stronglyConnect_orders_none_first_for_same_name():
    flv = deps.parseFlavor('')
    v1, v2 = _ver('1.0'), _ver('2.0')
    install = ('foo', (None, None), (v2, flv), True)
    erase = ('foo', (v1, flv), (None, None), True)
    update = ('foo', (v1, flv), (v2, flv), False)
    dc = _checker()
    ids = [dc._addJob(job) for job in (update, erase, install)]
    for x, y in zip(ids, ids[1:] + ids[:1]):
        dc.g.addEdge(x, y)
    ordered, critical = dc._stronglyConnect()
    assert critical == []
    # one component; None sorts first on the old side (install), then on the
    # new side (erase before update)
    assert ordered == [[install, erase, update]]


def test_stronglyConnect_cycle_sorted_none_first():
    flv = deps.parseFlavor('')
    v1, v2 = _ver('1.0'), _ver('2.0')
    install = ('foo', (None, None), (v2, flv), True)
    erase = ('foo', (v1, flv), (None, None), True)
    dc = _checker()
    a = dc._addJob(erase)
    b = dc._addJob(install)
    dc.g.addEdge(a, b)
    dc.g.addEdge(b, a)
    ordered, _ = dc._stronglyConnect()
    assert len(ordered) == 1
    # old side (None, None) of the install sorts before the erase's old side
    assert ordered[0] == [install, erase]


def test_display_sortTroves_package_before_component():
    from conary import display
    flv = deps.parseFlavor('')
    v = _ver('1.2')
    pkg = ('testcase', v, flv)
    comp = ('testcase:runtime', v, flv)
    assert display._sortTroves(pkg, comp) == -1
    assert display._sortTroves(comp, pkg) == 1
    assert display._sortTroves(pkg, pkg) == 0
    assert sorted([comp, pkg],
                  key=functools.cmp_to_key(display._sortTroves)) == [pkg, comp]
