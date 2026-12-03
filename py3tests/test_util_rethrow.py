"""util.rethrow must raise the exception it was given, not wrap it again."""
import errno
import traceback

import pytest

from conary.lib import util
from conary.lib.http import opener as opener_mod


def _rethrow(*args, **kw):
    try:
        raise KeyError('orig')
    except KeyError:
        util.rethrow(*args, **kw)


def test_instance_branch_raises_same_object():
    err = ConnectionResetError(errno.ECONNRESET, 'reset')
    with pytest.raises(ConnectionResetError) as info:
        _rethrow(err, False)
    assert info.value is err
    assert err.args == (errno.ECONNRESET, 'reset')
    assert '_rethrow' in [f.name for f in
                          _frames(err.__traceback__)]


def _frames(tb):
    return traceback.extract_tb(tb)


@pytest.mark.parametrize('prepend,expected', [
    (True, 'KeyError: \'orig\''),
    (False, "'orig'"),
])
def test_class_branch_args_are_str(prepend, expected):
    class NewError(Exception):
        pass
    with pytest.raises(NewError) as info:
        _rethrow(NewError, prepend)
    assert info.value.args == (expected,)
    assert str(info.value) == expected


def test_class_branch_keeps_traceback():
    with pytest.raises(ValueError) as info:
        _rethrow(ValueError, False)
    assert '_rethrow' in [f.name for f in _frames(info.value.__traceback__)]


def test_opener_fatal_error_keeps_errno(monkeypatch):
    class Conn:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            raise ConnectionResetError(errno.ECONNRESET, 'reset by peer')

    op = opener_mod.URLOpener()
    op.connectionFactory = Conn
    with pytest.raises(ConnectionResetError) as info:
        op.open('http://nowhere./')
    assert info.value.args[0] == errno.ECONNRESET
    assert info.value.errno == errno.ECONNRESET
