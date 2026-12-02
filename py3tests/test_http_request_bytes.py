"""HTTP framing and XML-RPC request bodies reach the transport as bytes."""
import io
import xmlrpc.client

import pytest

from conary.lib import util
from conary.lib.http import request


class _Target:
    def __init__(self):
        self.sent = []

    def send(self, data):
        assert isinstance(data, bytes), repr(data)
        self.sent.append(data)


def testChunkedSenderFrames():
    target = _Target()
    sender = request.ChunkedSender(target)
    sender.send(b'hello')
    sender.close()
    assert target.sent == [b'5\r\nhello\r\n', b'0\r\n\r\n']


@pytest.mark.parametrize('trailer', [b'X: y\r\n', 'X: y\r\n'])
def testChunkedSenderTrailer(trailer):
    target = _Target()
    request.ChunkedSender(target).close(trailer)
    assert target.sent == [b'0\r\nX: y\r\n\r\n']


def testChunkedSenderHexLength():
    target = _Target()
    request.ChunkedSender(target).send(b'x' * 26)
    assert target.sent == [b'1a\r\n' + b'x' * 26 + b'\r\n']


def testSendDataChunkedFile():
    target = _Target()
    req = request.Request.__new__(request.Request)
    req.data = io.BytesIO(b'abc')
    req.chunked = True
    req.size = None
    req.callback = None
    req.rateLimit = None
    req.abortCheck = None
    req._sendData(target)
    assert b''.join(target.sent) == b'3\r\nabc\r\n0\r\n\r\n'


class _Transport:
    def __init__(self):
        self.body = None

    def request(self, url, body):
        self.body = body
        return ('ok',)


@pytest.mark.parametrize('encoding', [None, 'utf-8', 'iso-8859-1'])
def testServerProxyRequestIsBytes(encoding):
    transport = _Transport()
    proxy = util.ServerProxy('http://localhost/x', transport,
                             encoding=encoding)
    assert proxy.meth('caf\xe9') == ('ok',)
    assert isinstance(transport.body, bytes)
    params, name = xmlrpc.client.loads(transport.body)
    assert name == 'meth'
    assert params[0].data == 'caf\xe9'.encode('utf-8')
