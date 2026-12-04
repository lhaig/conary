"""TroveInfoTable.getInfo gathers unknown trove info (bytes) from the
database and thaws it."""
from conary import streams, trove
from conary.local import sqldb


class _ExtraTroveInfo(trove.TroveInfo):
    streamDict = dict(trove.TroveInfo.streamDict)
    streamDict[254] = (streams.DYNAMIC, streams.IntStream, 'unknown')


class _MockTrove(object):
    def __init__(self, troveInfo):
        self.troveInfo = troveInfo

    def getName(self):
        return 'sometrove'


def test_get_info_keeps_unknown_trove_info():
    full = _ExtraTroveInfo()
    full.sourceName.set('foo')
    full.unknown.set(10)

    db = sqldb.Database(':memory:')
    cu = db.db.cursor()
    table = db.troveInfoTable
    table.addInfo(cu, _MockTrove(trove.TroveInfo(full.freeze())), 1)

    returned = trove.TroveInfo()
    table.getInfo(cu, _MockTrove(returned), 1)
    assert returned.freeze() == full.freeze()
    assert returned.sourceName() == 'foo'
