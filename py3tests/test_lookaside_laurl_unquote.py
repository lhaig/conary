"""laUrl splits the raw URL first and unquotes credentials exactly once.

Expected values in the pin tables were captured from the pre-change
implementation in the container; they are literals on purpose.
"""
import pytest

from conary.build.lookaside import laUrl
from conary.lib import util


@pytest.mark.parametrize('url, user, passwd, host, path', [
    ('http://u:p@h.example/f', 'u', 'p', 'h.example', '/f'),
    ('http://u:p%2541@h.example/f', 'u', 'p%41', 'h.example', '/f'),
    ('http://us%40er:p%40ss@h.example/f', 'us@er', 'p@ss', 'h.example', '/f'),
    ('http://u:p%3Ax@h.example/f', 'u', 'p:x', 'h.example', '/f'),
    ('http://u%3Ax:p@h.example/f', 'u:x', 'p', 'h.example', '/f'),
    ('http://u:p%2Fx@h.example/f', 'u', 'p/x', 'h.example', '/f'),
    ('http://u:p%25@h.example/f', 'u', 'p%', 'h.example', '/f'),
])
def testCredentialsUnquotedOnce(url, user, passwd, host, path):
    la = laUrl(url)
    assert la.user == user
    assert isinstance(la.passwd, util.ProtectedString)
    assert str(la.passwd) == passwd
    assert la.host == host
    assert la.port is None
    assert la.path == path


@pytest.mark.parametrize('url, user, passwd', [
    ('ftp://us%40er:p%40ss@h.example/f', 'us@er', 'p@ss'),
    ('ftp://u:p%2541@h.example/f', 'u', 'p%41'),
    ('ftp://u%3Ax:p%2Fy@h.example/f', 'u:x', 'p/y'),
])
def testCredentialsRoundTrip(url, user, passwd):
    la = laUrl(url)
    out = str(la.asStr(noAuth=False, quoted=True))
    parts = util.urlSplit(out)
    assert parts[1] == user
    assert str(parts[2]) == passwd
    assert parts[3] == 'h.example'
    # The URL fed back in keeps the credentials too.
    again = laUrl(out)
    assert again.user == user
    assert str(again.passwd) == passwd


@pytest.mark.parametrize(
    'url, path, params, fragment, host, port, filePath, basename, asStr, '
    'asStrQuoted, hostAndPath', [
    ('http://h.example/foo%20bar/baz', '/foo bar/baz', None, None,
     'h.example', None, '/h.example/foo bar/baz', 'baz',
     'http://h.example/foo bar/baz', 'http://h.example/foo%20bar/baz',
     ('h.example', '/foo bar/baz', None)),
    ('http://h.example/foo bar/boop', '/foo bar/boop', None, None,
     'h.example', None, '/h.example/foo bar/boop', 'boop',
     'http://h.example/foo bar/boop', 'http://h.example/foo%20bar/boop',
     ('h.example', '/foo bar/boop', None)),
    ('http://h.example/bar.tar?arg=a%20b#f', '/bar.tar', 'arg=a b', 'f',
     'h.example', None, '/h.example/bar.tar?arg=a b#f', 'bar.tar?arg=a b',
     'http://h.example/bar.tar?arg=a b#f',
     'http://h.example/bar.tar?arg=a b#f',
     ('h.example', '/bar.tar?arg=a b', 'f')),
    ('mirror://m.example/x%20y.tar', '/x y.tar', None, None,
     'm.example', None, '/m.example/x y.tar', 'x y.tar',
     'mirror://m.example/x y.tar', 'mirror://m.example/x%20y.tar',
     ('m.example', '/x y.tar', None)),
    ('lookaside://lp:lightdm/lp:lightdm--466.tar.bz2',
     '/lp:lightdm--466.tar.bz2', None, None, 'lp:lightdm', None,
     '/lp:lightdm/lp:lightdm--466.tar.bz2', 'lp:lightdm--466.tar.bz2',
     'lookaside://[lp:lightdm]/lp:lightdm--466.tar.bz2',
     'lookaside://[lp:lightdm]/lp%3Alightdm--466.tar.bz2',
     ('lp:lightdm', '/lp:lightdm--466.tar.bz2', None)),
    ('http://h.example:8080/a%20b', '/a b', None, None, 'h.example', 8080,
     '/h.example:8080/a b', 'a b', 'http://h.example:8080/a b',
     'http://h.example:8080/a%20b', ('h.example:8080', '/a b', None)),
])
def testNormalUrlsUnchanged(url, path, params, fragment, host, port,
                            filePath, basename, asStr, asStrQuoted,
                            hostAndPath):
    la = laUrl(url)
    assert la.path == path
    assert la.params == params
    assert la.fragment == fragment
    assert la.host == host
    assert la.port == port
    assert la.filePath() == filePath
    assert la.basename == basename
    assert la.asStr() == asStr
    assert la.asStr(noAuth=True, quoted=True) == asStrQuoted
    assert la.getHostAndPath() == hostAndPath


def testParentExtensionUnchanged():
    parent = laUrl('http://h.example/a%20b/c')
    child = laUrl('mirror://m.example/x%20y.tar', parent=parent,
                  extension='gz')
    assert child.path == '/x y.tar/a b/c'
    assert child.filePath() == '/h.example/a b/c.gz'
    assert child.asStr(quoted=True) == 'mirror://m.example/x%20y.tar/a%20b/c.gz'
    assert child.getHostAndPath() == ('h.example', '/a b/c', None)


def testEncodedQuestionMarkStaysInPath():
    # Behaviour change: %3F was decoded before the split and became a query.
    la = laUrl('http://h/a%3Fb')
    assert la.path == '/a?b'
    assert la.params is None
    assert la.asStr(quoted=True) == 'http://h/a%3Fb'


def testEncodedFragmentDecoded():
    # The fragment was decoded by the old whole-string unquote; keep that.
    la = laUrl('http://h.example/bar.tar#a%20b')
    assert la.fragment == 'a b'
    assert la.filePath() == '/h.example/bar.tar#a b'
