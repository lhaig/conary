"""The dbstore 'postgresql' driver (psycopg2) on Python 3.

Cluster tests need initdb/pg_ctl; the driver unit tests and the pgpool test
do not.
"""
import shutil

import pytest

from conary import dbstore
from conary.dbstore import base_drv, postgresql_drv, psycopg2_drv, sqlerrors
from testutils import sqlharness

needsPg = pytest.mark.skipif(
    shutil.which('initdb') is None or shutil.which('pg_ctl') is None,
    reason='PostgreSQL server binaries not installed')


@pytest.fixture
def freshHarness():
    old = sqlharness._harness
    sqlharness._harness = None
    yield
    if sqlharness._harness is not None:
        sqlharness._harness.cleanup()
    sqlharness._harness = old


@pytest.fixture
def pg(monkeypatch, freshHarness):
    monkeypatch.setenv('CONARY_TEST_DB', 'postgresql')
    return sqlharness.start()


@pytest.fixture
def db(pg):
    rdb = pg.getDB('drv')
    conn = dbstore.connect(rdb.path, driver='postgresql')
    yield conn
    conn.close()


# ---- no cluster -----------------------------------------------------------

@pytest.mark.parametrize('value, expected', [
    (None, None),
    (b'', b''),
    (b'\x00\xff', b'\x00\xff'),
    (memoryview(b'\x00\xff'), b'\x00\xff'),
    (bytearray(b'ab'), b'ab'),
])
def test_baseFrombinary(value, expected):
    cu = base_drv.BaseCursor.__new__(base_drv.BaseCursor)
    got = cu.frombinary(value)
    assert got == expected
    assert got is None or type(got) is bytes


def test_psycopg2EncodePassesStrThrough():
    cu = psycopg2_drv.Cursor.__new__(psycopg2_drv.Cursor)
    cu.encoding = 'utf-8'
    assert cu.encode('Zo\xeb') == 'Zo\xeb'
    assert cu.decode(b'Zo\xc3\xab') == 'Zo\xeb'
    assert cu.decode('Zo\xeb') == 'Zo\xeb'


def test_psycopg2BinaryRejectsStr():
    cu = psycopg2_drv.Cursor.__new__(psycopg2_drv.Cursor)
    assert cu.binary(None) is None
    assert cu.binary(memoryview(b'x')) == b'x'
    with pytest.raises(TypeError):
        cu.binary('text')


def test_driverNames():
    assert postgresql_drv.Database.driver == 'postgresql'
    assert postgresql_drv.Cursor.driver == 'postgresql'
    assert postgresql_drv.Database.cursorClass is postgresql_drv.Cursor
    assert postgresql_drv.Database.kind == 'postgresql'
    assert psycopg2_drv.Database.driver == 'psycopg2'


def test_pgpoolUnsupported(monkeypatch):
    monkeypatch.setenv('POSTGRESQL_POOL', '1')
    with pytest.raises(sqlerrors.InvalidBackend, match='POSTGRESQL_POOL'):
        dbstore.connect('conary@127.0.0.1:1/x', driver='postgresql')


# ---- cluster --------------------------------------------------------------

@needsPg
def test_connectLoadSchemaEmpty(db):
    assert db.driver == 'postgresql'
    assert db.kind == 'postgresql'
    db.loadSchema()
    assert not db.tables


ROUNDTRIP = [b'', b'\x00', b'\x00\xff', b"'\\", bytes(range(256)),
             b'\xe2\x82\xac', b'\\x00']


@needsPg
@pytest.mark.parametrize('value', ROUNDTRIP + [None])
def test_byteaRoundTrip(db, value):
    cu = db.cursor()
    cu.execute('create temp table b (id integer, v bytea)')
    cu.execute('insert into b values (1, ?)', cu.binary(value))
    cu.execute('select v from b')
    row = cu.fetchone()
    raw = row[0]
    # the connection typecaster hands back bytes, not memoryview
    assert raw is None or type(raw) is bytes
    got = cu.frombinary(raw)
    if value is None:
        assert got is None
    else:
        assert type(got) is bytes
        assert got == value


@needsPg
@pytest.mark.parametrize('value', ['Zo\xeb', '\U0001F600', 'a\\b\tc\nd', ''])
def test_textRoundTrip(db, value):
    cu = db.cursor()
    cu.execute('create temp table t (id integer, v text)')
    cu.execute('insert into t values (1, ?)', value)
    cu.execute('select v from t')
    got = cu.fetchone()[0]
    assert type(got) is str
    assert got == value


def _catalog(db):
    cu = db.cursor()
    snap = {}
    for key, sql in [
            ('tables', 'select schemaname, tablename from pg_tables '
                       "where schemaname = 'public'"),
            ('indexes', 'select indexname, indexdef from pg_indexes '
                        "where schemaname = 'public'"),
            ('views', 'select viewname, definition from pg_views '
                      "where schemaname = 'public'"),
            ('sequences', 'select c.relname from pg_class c '
                          'join pg_namespace n on n.oid = c.relnamespace '
                          "where c.relkind = 'S' and n.nspname = 'public'"),
            ('triggers', 'select t.tgname, c.relname from pg_trigger t '
                         'join pg_class c on c.oid = t.tgrelid '
                         'where not t.tgisinternal'),
            ('version', 'select * from DatabaseVersion')]:
        cu.execute(sql)
        snap[key] = sorted(tuple(r) for r in cu.fetchall())
    db.rollback()
    return snap


@needsPg
def test_schemaCreateAndIdempotent(pg, monkeypatch):
    from conary.server import schema
    from conary.server import migrate
    rdb = pg.getDB('schema', keepExisting=True)   # missing: created
    conn = dbstore.connect(rdb.path, driver='postgresql')
    try:
        before = _catalog(conn)
        assert len(before['tables']) > 20
        assert before['version']
        want = migrate.majorMinor(schema.VERSION)
        # a plain load of a current schema must not run createSchema
        real = schema.createSchema

        def noCreate(db):
            raise AssertionError('current schema must not be recreated')
        monkeypatch.setattr(schema, 'createSchema', noCreate)
        assert schema.loadSchema(conn) == want
        assert _catalog(conn) == before
        monkeypatch.setattr(schema, 'createSchema', real)
        # a migrating load re-runs createSchema over the existing objects
        schema.loadSchema(conn, doMigrate=True)
        assert schema.checkVersion(conn) == want
        conn.rollback()
        assert _catalog(conn) == before
    finally:
        conn.close()
    # nothing left holding locks: the harness can drop the database
    pg.getDB('schema')


@needsPg
def test_addTestUser(pg):
    from conary.repository.netrepos import netauth
    from conary.server import schema
    rdb = pg.getDB('users', keepExisting=True)
    conn = dbstore.connect(rdb.path, driver='postgresql')
    try:
        schema.setupTempTables(conn)
        auth = netauth.NetworkAuthorization(conn, [])
        users = set(auth.userAuth.getUserList())
        assert {'test', 'anonymous'} <= users
        assert auth.roleIsAdmin('test')
        assert not auth.roleIsAdmin('anonymous')
    finally:
        conn.close()


@pytest.mark.parametrize('setup, stmt, errType, code', [
    ('create table t (k integer primary key)',
     'insert into t values (1); insert into t values (1)',
     sqlerrors.ColumnNotUnique, '23505'),
    (None, 'select * from no_such_table', sqlerrors.InvalidTable, '42P01'),
])
def test_errorTranslationKeepsCode(db, setup, stmt, errType, code):
    cu = db.cursor()
    if setup:
        cu.execute(setup)
    with pytest.raises(errType) as info:
        for part in stmt.split('; '):
            cu.execute(part)
    assert info.value.err_code == code
    assert info.value.__cause__ is not None
    db.rollback()


@needsPg
def test_bulkloadMixedCaseTable(db):
    # psycopg2 2.9 copy_from() quotes identifiers; repository temp tables
    # are created unquoted (folded to lower case) with mixed-case names in
    # the code, so bulkload must not make them case-sensitive.
    cu = db.cursor()
    cu.execute('create temp table tmpNewPaths (path bytea, Label text)')
    db.bulkload('tmpNewPaths', [(b'\x00\xff/usr', 'Zo\xeb'), (b'', None)],
                ['path', 'Label'])
    cu.execute('select path, label from tmpNewPaths order by path desc')
    rows = [(cu.frombinary(r[0]), r[1]) for r in cu]
    assert rows == [(b'\x00\xff/usr', 'Zo\xeb'), (b'', None)]


@pytest.mark.parametrize('table, cols', [
    ('t; drop table x', ['a']),
    ('t', ['a) from stdin; --']),
    ('"t"', ['a']),
    ('t', ['']),
])
def test_bulkloadRejectsNonIdentifiers(db, table, cols):
    with pytest.raises(ValueError, match='invalid identifier'):
        db.bulkload(table, [(1,)], cols)


class _FakePgError(Exception):
    def __init__(self, pgcode):
        Exception.__init__(self, 'pg error %s' % pgcode)
        self.pgcode = pgcode


@pytest.mark.parametrize('pgcode, errType', [
    ('40P01', sqlerrors.DatabaseLocked),    # deadlock_detected
    ('40001', sqlerrors.DatabaseLocked),    # serialization_failure
    ('23505', sqlerrors.ColumnNotUnique),
    ('23503', sqlerrors.ConstraintViolation),
    ('42P01', sqlerrors.InvalidTable),
    ('42601', sqlerrors.CursorError),
    (None, sqlerrors.CursorError),
])
def test_convertErrorCodes(pgcode, errType):
    got = psycopg2_drv.Cursor._convertError(_FakePgError(pgcode))
    assert type(got) is errType
    assert got.err_code == pgcode
