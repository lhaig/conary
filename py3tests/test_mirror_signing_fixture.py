"""Signing key used by conary_test/scripttest/mirrortest.py.

The 7CCD34B5 fixture key (sigtest.unexpiredKey) expired on 2025-12-02, and
the repository correctly rejects signatures made with an expired key.  The
mirror tests sign with F7440D78 instead; this pins that it never expires, and
that the key export the tests use hands back a binary stream the keyring
reader accepts.
"""
import os

import pytest

from conary.lib import openpgpfile, openpgpkey

ARCHIVE = os.path.join(os.path.dirname(__file__), os.pardir,
                       'conary_test', 'archive')
PUBRING = os.path.join(ARCHIVE, 'pubring.gpg')
SIGN_FPRINT = 'F7440D78FE813C882212C2BF8AC2828190B1E477'
OLD_FPRINT = '7CCD34B5C5D9CD1F637F6743D4F8F127C267B79D'


@pytest.fixture
def keyCache():
    cache = openpgpkey.getKeyCache()
    cache.setPublicPath(PUBRING)
    return cache


@pytest.mark.parametrize('fprint, neverExpires', [
    (SIGN_FPRINT, True),
    (OLD_FPRINT, False),
])
def test_key_expiry_matches_fixture_assumption(keyCache, fprint,
                                               neverExpires):
    key = keyCache.getPublicKey(fprint)
    assert (not key.getTimestamp()) is neverExpires


def test_export_key_takes_binary_keyring():
    with open(PUBRING, 'rb') as keyRing:
        stream = openpgpfile.exportKey(SIGN_FPRINT, keyRing)
    stream.seek(0)
    data = stream.read()
    assert isinstance(data, bytes) and data

