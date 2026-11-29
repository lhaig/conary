"""splitSocketError indexed the exception (Python 2 only); use .args."""
import socket

import pytest

from conary.lib.http import http_error


@pytest.mark.parametrize('exc,expected', [
    (socket.gaierror(-2, 'Name or service not known'),
     ((-2,), 'Name or service not known')),
    (ConnectionRefusedError(111, 'Connection refused'),
     ((111,), 'Connection refused')),
    (socket.timeout('timed out'), ((), 'timed out')),
])
def test_split_socket_error(exc, expected):
    assert http_error.splitSocketError(exc) == expected
