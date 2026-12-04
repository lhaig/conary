"""A failed repository request must not leave reference cycles.

A traceback holds the frames it passed through.  A frame that also holds
the exception (or a SavedException wrapping it) is only freed by the cyclic
collector, so objects such as an UpdateJob, whose __del__ closes the shared
local database, were finalised at an arbitrary later allocation, in the
middle of another operation (ProgrammingError: Cannot operate on a closed
database).  Each test runs with the collector disabled, so only reference
counting can free the object."""
import gc
import socket
import weakref

import pytest

from conary.lib import util
from conary.lib.http import http_error, opener
from conary.repository import errors, transport


@pytest.fixture
def nogc():
    gc.collect()
    gc.disable()
    try:
        yield
    finally:
        gc.enable()


@pytest.fixture
def deadUrl():
    # a port that nothing listens on
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    return 'http://127.0.0.1:%d/conary/' % port


class Refused(OSError):
    """A Python subclass, so the instance can be weakly referenced."""


def _raiseSaved():
    try:
        raise Refused(111, 'refused')
    except Refused:
        return util.SavedException()


def test_saved_exception_throw_leaves_no_cycle(nogc):
    saved = _raiseSaved()
    ref = weakref.ref(saved.value)
    with pytest.raises(Refused):
        saved.throw()
    # the saved object itself is a documented loop, cleared by its owner;
    # throw() must not add one of its own
    saved.clear()
    del saved
    assert ref() is None


def test_opener_connection_failure_leaves_no_cycle(nogc, deadUrl):
    op = opener.URLOpener(connectAttempts=1)
    ref = weakref.ref(op)
    with pytest.raises((http_error.TransportError, OSError)):
        op.open(deadUrl)
    del op
    assert ref() is None


def test_transport_request_failure_leaves_no_cycle(nogc, deadUrl):
    tr = transport.Transport(connectAttempts=1)
    ref = weakref.ref(tr)
    with pytest.raises(errors.OpenError) as info:
        tr.request(deadUrl, b'<x/>')
    assert 'Error occurred opening repository' in str(info.value)
    del tr, info
    assert ref() is None


def test_opener_retry_success_leaves_no_cycle(nogc):
    """The first connection is dropped (retriable), the second is served."""
    import threading
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(2)
    port = srv.getsockname()[1]

    def serve():
        first, _ = srv.accept()
        # read the request before closing, or the close can become a reset,
        # which the opener treats as fatal instead of retriable
        first.recv(65536)
        first.close()
        conn, _ = srv.accept()
        conn.recv(65536)
        conn.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n'
                     b'Connection: close\r\n\r\nok')
        conn.close()

    thread = threading.Thread(target=serve)
    thread.start()
    try:
        op = opener.URLOpener(connectAttempts=2)
        ref = weakref.ref(op)
        resp = op.open('http://127.0.0.1:%d/' % port)
        assert resp.read() == b'ok'
        resp.close()
        del op, resp
        assert ref() is None
    finally:
        thread.join(10)
        srv.close()
