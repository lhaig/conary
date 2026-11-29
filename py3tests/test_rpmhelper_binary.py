"""RPM headers need binary file objects; capsule type and NEVRA are text."""
import io
import os

import pytest

from conary import rpmhelper, trove, versions
from conary.deps import deps
from conary.local import capsules

ARCHIVE = os.path.join(os.path.dirname(__file__), '..', 'conary_test',
                       'archive')
BIN = 'aaa_first-1.0-1.noarch.rpm'
SRC = 'basesystem-8.0-2.src.rpm'


def _path(name):
    return os.path.join(ARCHIVE, name)


@pytest.mark.parametrize('name,isSource', [(BIN, False), (SRC, True)])
def test_readHeader_binary_types(name, isSource):
    with open(_path(name), 'rb') as f:
        h = rpmhelper.readHeader(f)
    assert h.isSource is isSource
    for tag in (rpmhelper.NAME, rpmhelper.VERSION, rpmhelper.RELEASE,
                rpmhelper.ARCH):
        assert type(h[tag]) is str
    if not isSource:
        names = h[rpmhelper.OLDFILENAMES]
        assert names and all(type(x) is str for x in names)
        digests = h[rpmhelper.FILEDIGESTS]
        assert all(type(x) is str for x in digests)
    assert type(h[rpmhelper.SIG_SHA1]) is str
    assert type(h[rpmhelper.SIG_MD5]) is bytes


@pytest.mark.parametrize('name', [BIN, SRC])
def test_readSignatureHeader_binary(name):
    with open(_path(name), 'rb') as f:
        sigs = rpmhelper.readSignatureHeader(f)
    assert sigs.isSource is name.endswith('.src.rpm')


def test_text_file_rejected_by_readSignatureHeader():
    with open(_path(BIN)) as f:
        with pytest.raises(TypeError, match='binary file object'):
            rpmhelper.readSignatureHeader(f)


def test_text_file_rejected_by_readHeader():
    with open(_path(BIN)) as f:
        with pytest.raises(TypeError, match='binary file object'):
            rpmhelper.readHeader(f)


def test_stringio_rejected():
    with pytest.raises(TypeError, match='binary file object'):
        rpmhelper.readHeader(io.StringIO('x' * 200))


def test_nonbinary_read_result_rejected():
    class Weird:
        def read(self, n):
            return 'x' * n
    with pytest.raises(TypeError, match='binary file object'):
        rpmhelper.readSignatureHeader(Weird())


def _capsuleTrove():
    with open(_path(BIN), 'rb') as f:
        hdr = rpmhelper.readHeader(f)
    t = trove.Trove('aaa_first:rpm', versions.ThawVersion(
        '/localhost@rpl:linux/1:1.0-1-1'), deps.Flavor())
    t.addRpmCapsule('aaa_first-1.0-1.noarch.rpm',
                    versions.ThawVersion('/localhost@rpl:linux/1:1.0-1-1'),
                    b'\x01' * 20, hdr)
    return t, hdr


def test_capsule_fields_are_text_with_same_wire_bytes():
    t, hdr = _capsuleTrove()
    cap = t.troveInfo.capsule
    assert cap.type() == 'rpm' and type(cap.type()) is str
    for field, tag in (('name', rpmhelper.NAME),
                       ('version', rpmhelper.VERSION),
                       ('release', rpmhelper.RELEASE),
                       ('arch', rpmhelper.ARCH)):
        val = getattr(cap.rpm, field)()
        assert type(val) is str and val == hdr[tag]
    frozen = cap.freeze()
    assert b'rpm' in frozen and hdr[rpmhelper.NAME].encode() in frozen
    thawed = trove.TroveCapsule(frozen)
    assert thawed.freeze() == frozen
    assert thawed.type() == 'rpm'
    assert thawed.rpm.name() == hdr[rpmhelper.NAME]
    # wire bytes identical to a bytes-holding StringStream
    from conary import streams
    s = streams.StringStream()
    s.set(b'rpm')
    assert cap.type.freeze() == s.freeze()


def test_preload_accepts_thawed_capsule_type():
    t, _ = _capsuleTrove()
    thawed = trove.TroveCapsule(t.troveInfo.capsule.freeze())
    capsules.MetaCapsuleOperations.preload([thawed.type()])


def test_rpm_obsoletes_are_text_with_same_wire_bytes():
    from conary import streams
    h = {rpmhelper.OBSOLETENAME: ['bar', 'foo'],
         rpmhelper.OBSOLETEFLAGS: [2, 0],
         rpmhelper.OBSOLETEVERSION: ['1.0', '']}
    obs = trove.RpmObsoletes()
    obs.addFromHeader(h)
    got = sorted((x[1].name(), x[1].flags(), x[1].version())
                 for x in obs.iterAll())
    assert got == [('bar', 2, '1.0'), ('foo', 0, '')]
    assert all(type(n) is str and type(v) is str for n, _, v in got)
    old = trove.SingleRpmObsolete()
    old.name.set('bar')
    assert old.freeze() == trove.SingleRpmObsolete(old.freeze()).freeze()
    s = streams.StringStream()
    s.set(b'bar')
    assert old.name.freeze() == s.freeze()
