"""mirror.buildJobList picks the closest trove already on the target.

The running best match starts as (None, None, None, None); Python 2 ordered
None below every number so the first candidate always won.  Python 3 raised
TypeError for the first candidate, so a mirror run only worked when no
candidate on the target could be used for a relative changeset.
"""
from conary import versions
from conary.conaryclient import mirror
from conary.deps import deps

FLAVOR = deps.Flavor()


def _ver(rev, branch='linux'):
    return versions.ThawVersion('/localhost@rpl:%s/%d.0:%s-1-1' %
                                (branch, 1000 + int(rev[0]), rev))


class _Source:
    def __init__(self, have):
        self.have = have

    def hasTroves(self, tups, hidden=False):
        return {x: x in self.have for x in tups}


class _Target:
    def __init__(self, leaves):
        self.leaves = leaves

    def getTroveLeavesByBranch(self, query):
        return {name: {v: list(fl) for v, fl in self.leaves[name].items()}
                for name in query if name in self.leaves}


def _jobs(existing, new, absolute=False):
    name = 'foo:run'
    have = {(name, v, FLAVOR) for v in existing}
    src = _Source(have)
    target = _Target({name: {v: [FLAVOR] for v in existing}})
    groupList = [[(1, (name, new, FLAVOR))]]
    return mirror.buildJobList(src, target, groupList, absolute=absolute)


def test_relative_to_only_candidate():
    old, new = _ver('1'), _ver('2')
    (jobs,) = _jobs([old], new)
    assert jobs == [(1, ('foo:run', (old, FLAVOR), (new, FLAVOR), False))]


def test_relative_to_closest_of_several():
    v1, v2, new = _ver('1'), _ver('2'), _ver('3')
    (jobs,) = _jobs([v1, v2], new)
    ((mark, job),) = jobs
    assert job[1][0] in (v1, v2)
    assert job[3] is False


def test_absolute_when_target_has_nothing():
    (jobs,) = _jobs([], _ver('1'))
    assert jobs[0][1][3] is True


def test_absolute_flag_skips_matching():
    old, new = _ver('1'), _ver('2')
    (jobs,) = _jobs([old], new, absolute=True)
    assert jobs[0][1][1] == (None, None)
    assert jobs[0][1][3] is True
