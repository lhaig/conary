"""Payload bytes move through binary file objects: the temp recipe written
from a repository file, localrep.openFile, and the MSI copy."""
import io
import os
import zlib

import pytest

from conary import dbstore
from conary.build import build, loadrecipe
from conary import conarycfg
from conary.lib import sha1helper
from conary.local import localrep


class FakeVersion:
    def asString(self):
        return '/localhost@rpl:linux/1.0-1'

    def branch(self):
        return self


class FakeTrove:
    def __init__(self, files):
        self.files = files

    def getName(self):
        return 'foo:source'

    def getFactory(self):
        return None

    def getVersion(self):
        return FakeVersion()

    def iterFileList(self):
        for i, path in enumerate(self.files):
            yield (b'%016d' % i, path, b'f' * 20, FakeVersion())

    def copy(self):
        return self


RECIPE_UTF8 = (
    "# café ☃\n"
    "class Foo:\n"
    "    name = 'foo'\n"
    "    version = '1'\n"
    "    _trackedFlags = None\n"
    "    word = 'naïve'\n"
).encode('utf-8')

RECIPE_LATIN1 = (
    "# -*- coding: latin-1 -*-\n"
    "class Foo:\n"
    "    name = 'foo'\n"
    "    version = '1'\n"
    "    _trackedFlags = None\n"
    "    word = 'naïve'\n"
).encode('latin-1')


@pytest.fixture
def captured(monkeypatch):
    """Replace the heavy RecipeLoader parent with one that records the temp
    recipe bytes and then runs the real read-back/compile path."""
    seen = {}
    real = loadrecipe.RecipeLoader.__init__

    def spy(self, filename, *args, **kw):
        with open(filename, 'rb') as f:
            seen['bytes'] = f.read()
        seen['filename'] = filename
        real(self, filename, *args, **kw)

    monkeypatch.setattr(loadrecipe.RecipeLoader, '__init__', spy)
    # skip class discovery/validation, which needs a full cfg and repos
    monkeypatch.setattr(loadrecipe.RecipeLoaderFromString,
                        '_findRecipeClass', _find)
    return seen


def _find(self, name, filename, objDict, factory=False):
    return 'Foo', objDict['Foo']


@pytest.fixture
def execcfg(tmp_path, monkeypatch):
    c = conarycfg.ConaryConfiguration(False)
    c.autoLoadRecipes = []
    c.tmpDir = str(tmp_path)
    return c


@pytest.mark.parametrize('content', [RECIPE_UTF8, RECIPE_LATIN1],
                         ids=['utf8', 'latin1-cookie'])
def test_source_trove_writes_temp_recipe_in_binary(captured, execcfg, content):
    trv = FakeTrove(['foo.recipe'])
    getFile = lambda repos, fileId, ver, path: io.BytesIO(content)
    loader = loadrecipe.RecipeLoaderFromSourceTrove(
        trv, None, execcfg, getFileFunction=getFile)
    assert captured['bytes'] == content
    assert not os.path.exists(captured['filename'])
    assert loader.recipe.word == 'naïve'


def test_source_directory_reads_local_recipe_in_binary(
        captured, execcfg, tmp_path):
    d = tmp_path / 'checkout'
    d.mkdir()
    (d / 'foo.recipe').write_bytes(RECIPE_UTF8)
    trv = FakeTrove(['foo.recipe'])
    loader = loadrecipe.RecipeLoaderFromSourceDirectory(
        trv, cfg=execcfg, repos=None, parentDir=str(d))
    assert captured['bytes'] == RECIPE_UTF8
    assert loader.recipe.word == 'naïve'


def test_openfile_returns_stored_bytes(tmp_path):
    db = dbstore.connect(str(tmp_path / 'ds.sqlite'), driver='sqlite')
    try:
        db.loadSchema()
        store = localrep.SqlDataStore(db)
        payload = b'\x00\xff binary \x80 payload'
        h = sha1helper.sha1String(payload)
        hexh = sha1helper.sha1ToString(h)
        cu = db.cursor()
        cu.execute("INSERT INTO DataStore VALUES(?, 1, ?)", hexh,
                   zlib.compress(payload))
        f = store.openFile(h)
        assert isinstance(f, io.BytesIO)
        assert f.read() == payload
    finally:
        db.close()


def test_msi_copy_writes_bytes_and_closes(tmp_path):
    dest = tmp_path / 'x.msi'
    payload = b'\xd0\xcf\x11\xe0 msi \x00\xff'
    build.BuildMSI._copyMSI(io.BytesIO(payload), str(dest))
    # read without keeping any handle open: data must already be flushed
    assert dest.read_bytes() == payload


def test_derived_capsule_saved_in_binary(tmp_path):
    from conary.build import derivedcapsulerecipe
    dest = tmp_path / 'x.rpm'
    payload = b'\xed\xab\xee\xdb rpm \x00\xff'
    derivedcapsulerecipe.AbstractDerivedCapsuleRecipe._saveCapsule(
        io.BytesIO(payload), str(dest))
    assert dest.read_bytes() == payload


@pytest.mark.parametrize('chunked', [False, True])
def test_http_put_writes_body_bytes(tmp_path, chunked):
    from conary.server import server
    payload = b'\xed\xab\xee\xdb body \x00\xff' * 3
    (tmp_path / 'abc-in').write_bytes(b'')
    if chunked:
        body = b'%x\r\n' % len(payload) + payload + b'\r\n0\r\n'
        headers = {'Transfer-encoding': 'chunked'}
    else:
        body = payload
        headers = {'Content-Length': str(len(payload))}

    class Handler(server.HttpRequests):
        def __init__(self):
            self.rfile = io.BytesIO(body)
            self.headers = headers
            self.path = '/?abc'
            self.tmpDir = str(tmp_path)
            self.cfg = type('Cfg', (), {'proxyContentsDir': None})()
            self.codes = []

        def getAuth(self):
            return None

        def send_response(self, code, *a):
            self.codes.append(code)

        def send_error(self, code, *a):
            self.codes.append(code)

        def end_headers(self):
            pass

    h = Handler()
    h.do_PUT()
    assert h.codes == [200]
    assert (tmp_path / 'abc-in').read_bytes() == payload


@pytest.mark.parametrize('value,expected', [
    ('plain', 'plain'),
    ('café\ttab\\slash\nnl', 'café\\ttab\\\\slash\\nnl'),
    (b'\x00\xff', r'\\x00ff'),
    (None, r'\N'),
    (7, '7'),
])
def test_bulk_copy_row_is_text(value, expected):
    from conary.dbstore import psycopg2_drv
    line = psycopg2_drv._formatBulk((value,))
    assert isinstance(line, str)
    assert line == expected + '\n'
