"""base85 (git binary patch encoding): bytes in, str lines out."""
import base64
import io
import random
import zlib

import pytest

from conary.lib import base85

_rnd = random.Random(1234)
ALL_BYTES = bytes(range(256))
LENGTHS = [0, 1, 2, 3, 4, 5, 26, 27, 51, 52, 53, 104, 1000, 65536 + 17]
DATA = [(n, bytes(_rnd.randrange(256) for _ in range(n))) for n in LENGTHS]
DATA.append(('all-bytes', ALL_BYTES))
DATA.append(('large', bytes(range(256)) * 600))
IDS = [str(d[0]) for d in DATA]


@pytest.mark.parametrize('name,data', DATA, ids=IDS)
def test_encodestring_roundtrip(name, data):
    for i in range(0, len(data), 52):
        chunk = data[i:i + 52]
        enc = base85.encodestring(chunk)
        assert type(enc) is str
        assert base85.decodestring(enc) == chunk
        assert base85.decodestring(enc + '\n') == chunk
        assert base85.decodestring(enc.encode()) == chunk


@pytest.mark.parametrize('compress', [False, True])
@pytest.mark.parametrize('name,data', DATA, ids=IDS)
def test_encode_decode_roundtrip(name, data, compress):
    out = io.StringIO()
    base85.encode(io.BytesIO(data), out, compress=compress)
    text = out.getvalue()
    res = io.BytesIO()
    base85.decode(io.StringIO(text), res, uncompress=compress)
    assert res.getvalue() == data


@pytest.mark.parametrize('compress', [False, True])
def test_iterencode_yields_str_lines(compress):
    data = ALL_BYTES * 5
    lines = list(base85.iterencode(io.BytesIO(data), compress=compress))
    assert lines
    assert all(type(x) is str and x.endswith('\n') for x in lines)
    # every full line carries 52 bytes: length char + 65 payload chars
    assert all(len(x) == 1 + 65 + 1 for x in lines[:-1])
    if compress:
        raw = b''.join(base85.decodestring(x) for x in lines)
        assert zlib.decompress(raw) == data


@pytest.mark.parametrize('name,data', DATA, ids=IDS)
def test_matches_python_b85(name, data):
    """The alphabet and packing is git's, which base64.b85 shares.

    git emits all five characters for a trailing partial group, where
    base64.b85encode truncates them, so compare the common prefix.
    """
    for i in range(0, len(data), 52):
        chunk = data[i:i + 52]
        got = base85.encodestring(chunk)[1:]
        want = base64.b85encode(chunk).decode()
        assert len(got) == -(-len(chunk) // 4) * 5
        assert got[:len(want)] == want


def test_known_vector():
    # length char 'E' == 5 bytes; second group is b'o' zero padded
    assert base85.encodestring(b'hello') == 'EXk~0{ZvX%Q'
    assert base85.decodestring('EXk~0{ZvX%Q') == b'hello'
