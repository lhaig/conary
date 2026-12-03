"""The lookaside basic-auth handler builds a str Authorization header.

base64.b64encode takes bytes on Python 3; the user and password are str
(or bytes) and the header value must be a str.  Literal expected values are
base64 of the UTF-8 'user:password' text.
"""
import urllib.request

import pytest

from conary.build import lookaside


@pytest.mark.parametrize('user, passwd, header', [
    ('foo', 'bar', 'Basic Zm9vOmJhcg=='),
    ('user', 'pass', 'Basic dXNlcjpwYXNz'),
    ('user', '', 'Basic dXNlcjo='),
    # non-ASCII credentials are UTF-8
    ('usér', 'päss', 'Basic dXPDqXI6cMOkc3M='),
    (b'user', b'pass', 'Basic dXNlcjpwYXNz'),
])
def test_authorization_header(user, passwd, header):
    req = urllib.request.Request('http://example.com/x')
    out = lookaside.HTTPBasicAuthHandler(user, passwd).http_request(req)
    assert out is req
    value = req.headers['Authorization']
    assert type(value) is str
    assert value == header


def test_existing_authorization_is_kept():
    req = urllib.request.Request('http://example.com/x',
                                 headers={'Authorization': 'Basic keep'})
    handler = lookaside.HTTPBasicAuthHandler('a', 'b')
    handler.http_request(req)
    handler.https_request(req)
    assert req.headers['Authorization'] == 'Basic keep'
