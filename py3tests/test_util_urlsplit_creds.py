import pytest

from conary.lib import util

# url, user, password
CASES = [
    ('http://user:secret@host/x', 'user', 'secret'),
    ('http://u%40x:pw%40y@host/x', 'u@x', 'pw@y'),
    ('http://u%3Ax:pw%3Ay@host/x', 'u:x', 'pw:y'),
    ('http://u%25x:pw%25y@host/x', 'u%x', 'pw%y'),
    ('http://u%C3%A9:pw%C3%A9@host/x', 'u\u00e9', 'pw\u00e9'),
    ('http://u%2Fx:pw%2Fy@host/x', 'u/x', 'pw/y'),
]


@pytest.mark.parametrize('url,user,passwd', CASES)
def test_split_unquotes_credentials(url, user, passwd):
    parts = util.urlSplit(url)
    assert parts[1] == user
    assert parts[2] == passwd
    assert parts[3] == 'host'
    assert parts[5] == '/x'


@pytest.mark.parametrize('url,user,passwd', CASES)
def test_round_trip(url, user, passwd):
    out = util.urlUnsplit(util.urlSplit(url))
    assert str(out) == url
    assert util.urlSplit(str(out))[1:3] == (user, passwd)


def test_user_only():
    parts = util.urlSplit('http://u%40x@host/x')
    assert parts[1] == 'u@x'
    assert parts[2] is None
    assert util.urlUnsplit(parts) == 'http://u%40x@host/x'


@pytest.mark.parametrize('url,user,passwd', CASES)
def test_password_hidden(url, user, passwd):
    # str() of a ProtectedString is the value itself (it is a str
    # subclass); repr() and __safe_str__ are what logs and tracebacks use.
    parts = util.urlSplit(url)
    assert isinstance(parts[2], util.ProtectedString)
    assert repr(parts[2]) == '<Protected Value>'
    assert parts[2].__safe_str__() == '<Protected Value>'
    assert passwd not in repr(parts)
    out = util.urlUnsplit(parts)
    assert passwd not in repr(out)
    assert passwd not in out.__safe_str__()
    assert '<PASSWD>' in repr(out)


@pytest.mark.parametrize('url, plain', [
    ('http://u%40x:p%3Ay@h/', 'u@x:p:y'),
    ('http://us%25er:p%2Fw@h:8080/conary/', 'us%er:p/w'),
    ('http://plain:secret@h/', 'plain:secret'),
])
def test_basic_auth_header_uses_decoded_credentials(url, plain):
    # request.URL.parse goes through util.urlSplit; the Basic header must
    # carry the decoded user and password, not the %-encoded form
    import base64
    from conary.lib.http import request
    header = request.basicAuth(request.URL.parse(url).userpass)
    assert header == 'Basic ' + base64.b64encode(
        plain.encode('utf-8')).decode('ascii')
