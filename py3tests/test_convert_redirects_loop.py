"""update._convertRedirects reports a redirect loop by its real members.

foo -> bar -> (bam, baz) and baz -> bar.  Both siblings of bar are looked up
in one round, and on the second visit of bar the plain trove bam looked like
a loop member if it happened to be examined before baz.  Py2 dict hash order
hid that; the message must name baz whatever order the lookup returns.
"""
import pytest

from conary.conaryclient import update

BAR = ('bar:run', '/l@rpl:linux/1-1-1', '')
BAM = ('bam:run', '/l@rpl:linux/1-1-1', '')
BAZ = ('baz:run', '/l@rpl:linux/4-1-1', '')
FOO = ('foo:run', '/l@rpl:linux/2-1-1', '')


class FakeTrove:
    def __init__(self, tup, redirects=()):
        self.tup = tup
        self.redirects = redirects

    def isRedirect(self):
        return bool(self.redirects)

    def getName(self):
        return self.tup[0]

    def getNameVersionFlavor(self):
        return self.tup

    def iterRedirects(self):
        for name in self.redirects:
            yield name, 'l@rpl:linux', ''


class FakeSource:
    def __init__(self, troves, order):
        self.troves = troves
        self.order = order      # lookup order of the returned specs

    def findTroves(self, toFind, useAffinity=False):
        specs = sorted(toFind, key=lambda s: self.order.index(s[0]))
        return {spec: [self.troves[spec[0]].tup] for spec in specs}

    def getTroves(self, tups):
        by = {t.tup: t for t in self.troves.values()}
        return [by[t] for t in tups]


def _source(order):
    troves = {
        'bar:run': FakeTrove(BAR, ('baz:run', 'bam:run')),
        'bam:run': FakeTrove(BAM),
        'baz:run': FakeTrove(BAZ, ('bar:run',)),
    }
    return FakeSource(troves, order)


@pytest.mark.parametrize('order', [
    ['bam:run', 'baz:run', 'bar:run'],
    ['baz:run', 'bam:run', 'bar:run'],
])
def test_loop_names_the_redirect_not_its_plain_sibling(order):
    foo = FakeTrove(FOO, ('bar:run',))
    with pytest.raises(update.UpdateError) as err:
        update._convertRedirects(_source(order), [foo])
    assert str(err.value) == (
        'Redirect Loop detected - includes bar:run=/l@rpl:linux/1-1-1[] '
        'and baz:run=/l@rpl:linux/4-1-1[]')


def test_diamond_is_not_a_loop():
    # bar redirects to bam and baz; baz is a plain trove here
    troves = {
        'bar:run': FakeTrove(BAR, ('baz:run', 'bam:run')),
        'bam:run': FakeTrove(BAM),
        'baz:run': FakeTrove(BAZ),
    }
    foo = FakeTrove(FOO, ('bar:run',))
    result, names = update._convertRedirects(
        FakeSource(troves, ['bam:run', 'baz:run', 'bar:run']), [foo])
    assert sorted(t.getName() for t in result) == ['bam:run', 'baz:run']
