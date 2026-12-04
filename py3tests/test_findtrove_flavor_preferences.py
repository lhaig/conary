"""Flavor preference filtering does not depend on the input dict order.

_filterByFlavorQuery drops the worse-preference matches it collected when a
later version matches an earlier entry of the flavor preference list, so the
order it walks the versions in decides the result.  Py2 took that order from
its dict hashing (testFindTrovesWithFlavorPreferences2 only passed for the
hash order of its three versions); the function now chooses it.  Each case is
the repository content at one step of that test, handed over in every dict
order.
"""
import itertools

import pytest

from conary import versions
from conary.deps import deps
from conary.repository import trovesource

Flavor = deps.parseFlavor

QUERY = Flavor('is:x86(~cmov) x86_64(~cmov)')
PREFS = [Flavor('is: x86_64'), Flavor('is:x86')]

# versions available at each step: version number -> flavors
STEP2 = {1: ['is:x86', ''], 2: ['']}
STEP3 = {1: ['is:x86', ''], 2: ['', 'is:x86_64']}
STEP4 = {1: ['is:x86', ''], 2: ['', 'is:x86_64', 'is:x86 x86_64']}
STEP5 = {**STEP4, 3: ['is:x86']}
STEP6 = {**STEP4, 3: ['is:x86', '']}

ALL = trovesource._GET_TROVE_ALL_VERSIONS
LATEST = trovesource._GET_TROVE_VERY_LATEST


def _version(n):
    return versions.VersionFromString('/localhost@rpl:linux/%d-1-1' % n,
                                      timeStamps=[1000000000.0 + n])


def _filter(troves, order, latestFilter):
    source = trovesource.SimpleTroveSource()
    source.setFlavorPreferenceList(PREFS)
    options = trovesource.FilterOptions(
        latestFilter, trovesource._GET_TROVE_BEST_FLAVOR,
        trovesource._CHECK_TROVE_REG_FLAVOR,
        trovesource.TROVE_QUERY_PRESENT, splitByBranch=False)
    vfDict = {}
    for n in order:
        vfDict[_version(n)] = [Flavor(f) for f in troves[n]]
    results, _ = source._filterByFlavorQuery(vfDict, QUERY, options, {})
    return sorted((v.trailingRevision().getVersion(), str(f))
                  for v, fl in results.items() for f in fl)


@pytest.mark.parametrize('troves, latestFilter, expected', [
    (STEP2, ALL, [('1', 'is: x86'), ('2', '')]),
    (STEP2, LATEST, [('2', '')]),
    # "a little odd": 1[] comes back with the better x86_64 match at 2
    (STEP3, ALL, [('1', ''), ('2', 'is: x86_64')]),
    (STEP3, LATEST, [('2', 'is: x86_64')]),
    (STEP4, ALL, [('1', ''), ('2', 'is: x86 x86_64')]),
    (STEP4, LATEST, [('2', 'is: x86 x86_64')]),
    # the newer x86-only version 3 loses to the x86 x86_64 match at 2
    (STEP5, ALL, [('1', ''), ('2', 'is: x86 x86_64')]),
    (STEP5, LATEST, [('2', 'is: x86 x86_64')]),
    (STEP6, ALL, [('1', ''), ('2', 'is: x86 x86_64'), ('3', '')]),
    (STEP6, LATEST, [('3', '')]),
])
def test_best_flavor_independent_of_input_order(troves, latestFilter,
                                                expected):
    for order in itertools.permutations(sorted(troves)):
        assert _filter(troves, order, latestFilter) == expected, order
