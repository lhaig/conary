"""StreamCollection equality when a member changed after it was added.

The members are dict keys hashed by their frozen form. Python 3's dict
comparison reuses the stored (stale) hash of its own keys, so a signature
block whose digest was recomputed no longer matched its thawed copy although
the frozen forms were identical.

StreamCollection.rehash() fixes the dicts for the library's own mutation
points; __eq__ still compares freshly built sets because callers can change a
member directly through getSignatures() or iteration (as here)."""
from conary import trove, versions
from conary.deps import deps


def _sigset(digest, final):
    s = trove.VersionedSignaturesSet()
    s.addDigest(digest, version=1)
    for block in s:
        block.digest.set(final)
    return s


def test_mutated_member_equals_thawed_copy():
    s = _sigset(b'a' * 32, b'b' * 32)
    thawed = trove.VersionedSignaturesSet(s.freeze())
    assert s.freeze() == thawed.freeze()
    assert s == thawed
    assert thawed == s
    assert not s != thawed


def test_different_members_still_differ():
    s = _sigset(b'a' * 32, b'b' * 32)
    other = _sigset(b'a' * 32, b'c' * 32)
    assert s != other
    assert not s == other
    assert s != trove.VersionedSignaturesSet()


def test_trove_equal_after_digest_recomputed_with_changed_info():
    ver = versions.ThawVersion('/conary.rpath.com@test:trunk/10:1.2-3')
    g = trove.Trove('foo', ver, deps.parseFlavor('is:x86'))
    g.troveInfo.scripts.postRollback.script.set('foo')
    g.computeDigests()
    g.troveInfo.compatibilityClass.set(1)
    g.computeDigests()
    copy = trove.Trove(g.diff(None, absolute=True)[0])
    assert g.troveInfo.freeze() == copy.troveInfo.freeze()
    assert g == copy
