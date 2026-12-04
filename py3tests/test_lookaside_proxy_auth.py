"""lookaside._fetchUrl proxy credentials and connection-reset handling.

cfg.proxy maps a scheme to a proxy URL string.  Only the proxy URL's own
user and password may be registered for proxy authentication; the origin
server's credentials must never be offered to the proxy.
"""
import errno
import socket
import urllib.error
import urllib.request

from conary.build import lookaside


class _Cfg(object):
    def __init__(self, proxy):
        self.proxy = proxy


class _NoBypass(object):
    def bypassProxy(self, host):
        return False


class _Opener(object):
    def __init__(self, exc, log):
        self.handlers = []
        self.exc = exc
        self.log = log

    def add_handler(self, h):
        self.handlers.append(h)

    def open(self, req):
        self.log.append(req.full_url)
        raise self.exc


def _fetch(monkeypatch, proxy, url, exc):
    openers = []
    calls = []

    def build_opener(*handlers):
        o = _Opener(exc, calls)
        openers.append(o)
        return o

    monkeypatch.setattr(urllib.request, 'build_opener', build_opener)
    monkeypatch.setattr(lookaside.time, 'sleep', lambda s: None)
    finder = lookaside.FileFinder.__new__(lookaside.FileFinder)
    finder.cfg = _Cfg(proxy)
    finder.noproxyFilter = _NoBypass()
    result = finder._fetchUrl(url, {})
    return result, openers, calls


def _proxyMgr(opener):
    hs = [h for h in opener.handlers
          if isinstance(h, urllib.request.ProxyBasicAuthHandler)]
    assert len(hs) == 1
    return hs[0].passwd


def test_proxy_credentials_come_from_the_proxy_url(monkeypatch):
    proxy = {'http': 'http://puser:ppass@proxy.example:3128/',
             'https': 'http://puser:ppass@proxy.example:3128/'}
    result, openers, _ = _fetch(
        monkeypatch, proxy, 'http://ouser:opass@origin.example/f.tar',
        urllib.error.URLError('down'))
    assert result is None
    mgr = _proxyMgr(openers[0])
    user, passwd = mgr.find_user_password(None,
                                          'http://proxy.example:3128/')
    assert (user, str(passwd)) == ('puser', 'ppass')
    stored = [(u, str(p)) for d in mgr.passwd.values()
              for (u, p) in d.values()]
    assert ('ouser', 'opass') not in stored


def test_proxy_without_credentials_registers_nothing(monkeypatch):
    proxy = {'http': 'http://proxy.example:3128/'}
    _, openers, _ = _fetch(
        monkeypatch, proxy, 'http://ouser:opass@origin.example/f.tar',
        urllib.error.URLError('down'))
    assert _proxyMgr(openers[0]).passwd == {}


def test_connection_reset_is_retried(monkeypatch):
    # OSError is not unpackable on Python 3; the reset branch must read
    # errno and retry rather than raise TypeError
    exc = ConnectionResetError(errno.ECONNRESET, 'reset')
    result, _, calls = _fetch(monkeypatch, {}, 'http://origin.example/f.tar',
                              exc)
    assert result is None
    assert len(calls) > 1


def test_other_socket_error_gives_up(monkeypatch):
    exc = socket.error(errno.EHOSTUNREACH, 'unreachable')
    result, _, calls = _fetch(monkeypatch, {}, 'http://origin.example/f.tar',
                              exc)
    assert result is None
    assert len(calls) == 1
