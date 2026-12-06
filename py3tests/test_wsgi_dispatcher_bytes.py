"""wsgi_dispatcher.application: PEP 3333 bodies are iterables of bytes.

Calls the real application() with a fake environ and a recording
start_response for every early-return path; the status and every header name
and value must be str, every body item bytes.  Under real gunicorn a str body
is an AssertionError in its write path and the client sees a dropped
connection, so a status-code check alone would not catch it.
"""
import io
import logging
import tempfile

import pytest

from conary.server import wsgi_dispatcher
from testutils import sqlharness


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    # application() installs root logging bound to wsgi.errors when root has
    # no handlers; keep that from outliving the test.
    handlers = list(logging.root.handlers)
    level = logging.root.level
    # handleError drops repos-error-*.txt files in the temp dir
    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))
    yield
    logging.root.handlers[:] = handlers
    logging.root.setLevel(level)


def call(environ):
    seen = {}

    def start_response(status, headers, exc_info=None):
        seen['status'] = status
        seen['headers'] = headers

    env = {'wsgi.errors': io.StringIO(), 'SCRIPT_NAME': '',
           'PATH_INFO': '/conary/', 'REQUEST_METHOD': 'GET',
           'wsgi.url_scheme': 'http', 'SERVER_NAME': 'x', 'SERVER_PORT': '80'}
    env.update(environ)
    body = wsgi_dispatcher.application(env, start_response)
    items = list(body)
    return seen['status'], seen['headers'], items


def check_pep3333(status, headers, items):
    assert isinstance(status, str)
    for name, value in headers:
        assert isinstance(name, str)
        assert isinstance(value, str)
    assert items
    for item in items:
        assert isinstance(item, bytes), item


@pytest.fixture
def vhostDir(tmp_path, monkeypatch):
    d = tmp_path / 'vhosts'
    d.mkdir()
    monkeypatch.setenv('CONARY_VHOST_DIR', str(d))
    return d


def test_unset_vhost_dir_is_500_bytes(monkeypatch):
    monkeypatch.delenv('CONARY_VHOST_DIR', raising=False)
    got = call({})
    check_pep3333(*got)
    assert got[0].startswith('500 ')
    assert got[2][0].startswith(b'ERROR: The server is not configured')


def test_missing_vhost_dir_is_500_bytes(monkeypatch, tmp_path):
    monkeypatch.setenv('CONARY_VHOST_DIR', str(tmp_path / 'nonexistent'))
    got = call({})
    check_pep3333(*got)
    assert got[0].startswith('500 ')


def test_no_host_is_400_bytes(vhostDir):
    got = call({})
    check_pep3333(*got)
    assert got[0].startswith('400 ')
    assert got[2] == [b'ERROR: No server name was supplied\r\n']


@pytest.mark.parametrize('header', ['..', 'a/b', '../x', 'a..b'])
def test_illegal_vhost_header_is_400_bytes(vhostDir, header):
    got = call({'HTTP_X_CONARY_VHOST': header})
    check_pep3333(*got)
    assert got[0].startswith('400 ')
    assert got[2] == [b'ERROR: Illegal header value\r\n']


def test_unknown_host_is_404_bytes(vhostDir):
    got = call({'HTTP_HOST': 'nosuch.example.com:80'})
    check_pep3333(*got)
    assert got[0].startswith('404 ')
    assert got[2] == [
        b'ERROR: No server named nosuch.example.com exists here\r\n']


def test_unknown_host_404_non_ascii_name(vhostDir):
    got = call({'HTTP_X_CONARY_VHOST': 'héllo'})
    check_pep3333(*got)
    assert got[0].startswith('404 ')
    assert 'héllo'.encode() in got[2][0]


@pytest.mark.parametrize('contents', [
    'serverName localhost\n',                       # no repositoryDB
    'repositoryDB sqlite /nonexistent/x.db\n',      # no serverName/contentsDir
])
def test_broken_vhost_config_is_500_bytes(vhostDir, contents, tmp_path):
    (vhostDir / 'broken.example.com').write_text(contents)
    got = call({'HTTP_HOST': 'broken.example.com'})
    check_pep3333(*got)
    assert got[0].startswith('500 ')
    assert b'500 Internal Server Error' in got[2][0]


def test_hooks_make_error_is_bytes(vhostDir, tmp_path):
    tmpDir = tmp_path / 'tmp'
    tmpDir.mkdir()
    db = sqlharness.RepositoryDatabase(str(tmp_path / 'db'))
    db.reset()
    (vhostDir / 'ok.example.com').write_text(
        'serverName localhost\nrepositoryDB %s\n'
        'contentsDir %s/contents\ntmpDir %s\n'
        % (db.getDriver(), tmp_path, tmpDir.resolve()))
    got = call({'HTTP_HOST': 'ok.example.com', 'REQUEST_METHOD': 'DELETE',
                 'REMOTE_ADDR': '127.0.0.1'})
    check_pep3333(*got)
    assert got[0].startswith('501 ')
    assert got[2][0].startswith(b'ERROR: Unsupported method DELETE')
