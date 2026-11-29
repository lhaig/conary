"""rpmlib features come from "rpm --showrc"; rpm 6.1's rpm.ds.Rpmlib()
segfaults."""
import rpm

from conary import rpmhelper

SHOWRC = """ARCHITECTURE AND OS:
build arch            : aarch64

Features supported by rpmlib:
    rpmlib(BuiltinLuaScripts) = 4.2.2-1
    rpmlib(CompressedFileNames) = 3.0.4-1
    rpmlib(PayloadIsZstd) = 5.4.18-1

Macro path: /usr/lib/rpm/macros
"""


def test_parse_reads_only_the_features_block():
    assert rpmhelper._parseRpmlibFeatures(SHOWRC) == [
        'BuiltinLuaScripts', 'CompressedFileNames', 'PayloadIsZstd']


def test_parse_without_block_is_empty():
    assert rpmhelper._parseRpmlibFeatures('Macro path: /x\n') == []


def test_real_rpm_provides_set():
    dsStr = str(rpmhelper.getRpmLibProvidesSet(rpm)) + '\n'
    for flag in ('CompressedFileNames', 'ExplicitPackageProvide',
                 'PartialHardlinkSets', 'VersionedDependencies'):
        assert 'rpmlib: %s\n' % flag in dsStr
