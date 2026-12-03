"""NetworkAuthorization.iterEntitlementKeys lists the stored keys as text.

Entitlement keys are stored as text (addEntitlementKey inserts the str and
the login lookup matches str), so sqlite hands back a str; converting it as
binary raised TypeError and the server answered 500 (entitlementtest
testEntitlements).  A key that does come back binary (an older database)
is decoded to the same text."""
import pytest

from conary.repository.netrepos import netauth


class _Cursor:
    """Just the frombinary of the sqlite driver."""
    def frombinary(self, s):
        if s is None:
            return None
        return bytes(s)


@pytest.mark.parametrize('stored, expected', [
    ('abc123', 'abc123'),                  # text column value
    (b'abc123', 'abc123'),                 # legacy binary value
    (memoryview(b'abc123'), 'abc123'),     # BLOB from some drivers
    ('kéy', 'kéy'),              # non-ASCII text stays as is
])
def test_entitlement_key_text(stored, expected):
    assert netauth._entitlementKeyText(_Cursor(), stored) == expected
