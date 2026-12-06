"""wsgi_hooks builds the URLs it returns from the forwarded request headers.

Drives ConaryHandler._loadCfg with a real webob request and reads the base
URL the repository server was constructed with, which is what prepareChangeSet
and getChangeSet put in the URLs they return.
"""
import os

import pytest
import webob

from conary.repository.netrepos import netserver
from conary.server import wsgi_hooks
from testutils import sqlharness


@pytest.fixture
def cfg(tmp_path):
    h = sqlharness.SqliteHarness()
    db = h.getDB('fwd')
    db.reset()
    c = netserver.ServerConfig()
    base = os.path.realpath(str(tmp_path))
    os.makedirs(os.path.join(base, 'tmp'))
    c.configLine('serverName localhost')
    c.configLine('repositoryDB %s' % db.getDriver())
    c.configLine('contentsDir %s/contents' % base)
    c.configLine('tmpDir %s/tmp' % base)
    try:
        yield c
    finally:
        h.cleanup()


def urlBase(cfg, headers, environ=None):
    env = {'wsgi.url_scheme': 'http', 'HTTP_HOST': '127.0.0.1:7720',
           'SCRIPT_NAME': '', 'PATH_INFO': '/conary/'}
    env.update(environ or {})
    request = webob.Request.blank('/conary/', environ=env, headers=headers)
    handler = wsgi_hooks.ConaryHandler(cfg)
    handler.request = request
    try:
        handler._loadCfg()
        # basicUrl is what urlBase() hands out for the upload/download URLs
        return handler.repositoryServer.basicUrl, handler.isSecure
    finally:
        handler.close()


@pytest.mark.parametrize('headers,expected', [
    ({}, ('http://127.0.0.1:7720/conary', False)),
    ({'X-Forwarded-Proto': 'https', 'X-Forwarded-Host': 'repo.test:8443'},
     ('https://repo.test:8443/conary', True)),
    # -Scheme wins over -Proto, -Host over -Server
    ({'X-Forwarded-Scheme': 'http', 'X-Forwarded-Proto': 'https',
      'X-Forwarded-Host': 'a.test', 'X-Forwarded-Server': 'b.test'},
     ('http://a.test/conary', False)),
    ({'X-Forwarded-Proto': 'https', 'X-Forwarded-Server': 'b.test'},
     ('https://b.test/conary', True)),
])
def test_forwarded_headers_set_the_url_base(cfg, headers, expected):
    assert urlBase(cfg, headers) == expected


def test_forwarded_headers_can_be_switched_off(cfg):
    got = urlBase(cfg, {'X-Forwarded-Proto': 'https',
                        'X-Forwarded-Host': 'repo.test:8443'},
                  environ={'use_forwarded_headers': 'false'})
    assert got == ('http://127.0.0.1:7720/conary', False)
