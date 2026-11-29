#
# Copyright (c) SAS Institute Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#


import errno
import glob
import http.client
import os
import select
import socket
import ssl
import time
import warnings

from conary import constants
from conary.lib import util
from conary.lib.http import http_error
from conary.lib.http.request import basicAuth


class SSLVerificationError(Exception):
    """Server certificate or hostname verification failed.

    Deliberately not an OSError: transport turns socket errors into OpenError.
    """


class Connection(object):
    """Connection to a single endpoint, possibly encrypted and/or proxied
    and/or tunneled.

    May be kept alive betwen requests and reopened if a kept-alive connection
    fails on subsequent use. Will not attempt to retry on other network errors,
    nor will it interpret HTTP responses.
    """

    userAgent = "conary-http-client/%s" % constants.version
    connectTimeout = 30

    def __init__(self, endpoint, proxy=None, caCerts=None, commonName=None):
        """
        @param endpoint: Destination URL (host, port, optional SSL, optional
            authorization)
        @param proxy: Optional proxy URL (host, port, optional SSL, optional
            authorization)
        @param caCerts: Optional list of CA certificate paths to check servers
            against.
        @param commonName: Optional hostname to use for checking server
            certificates.
        """
        # endpoint and proxy must be URL objects, not names.
        self.endpoint = endpoint
        self.proxy = proxy
        self.caCerts = caCerts
        if proxy:
            self.local = proxy
        else:
            self.local = endpoint
        if commonName is None:
            commonName = str(self.endpoint.hostport.host)
        self.commonName = commonName
        self.doSSL = endpoint.scheme == 'https'
        self.doTunnel = bool(proxy) and self.doSSL
        # Cached HTTPConnection object
        self.cached = None

    def close(self):
        if self.cached:
            self.cached.close()
            self.cached = None

    def request(self, req):
        if self.cached:
            # Try once to use the cached connection; if it fails to send the
            # request then discard and try again.
            try:
                return self.requestOnce(self.cached, req)
            except http_error.RequestError as err:
                err.wrapped.clear()
                self.cached.close()
                self.cached = None
        # If a problem occurs before or during the sending of the request, then
        # throw a wrapper exception so that the caller knows it is safe to
        # retry. Once the request is sent retries must be done more carefully
        # as side effects may have occurred.
        try:
            conn = self.openConnection()
        except (KeyboardInterrupt, SystemExit):
            raise
        except:
            wrapped = util.SavedException()
            raise http_error.RequestError(wrapped)
        # Note that requestOnce may also throw RequestError, see above.
        ret = self.requestOnce(conn, req)
        if not ret.will_close:
            self.cached = conn
        return ret

    def openConnection(self):
        sock = self.connectSocket()
        sock = self.startTunnel(sock)
        wrapped = self.startSSL(sock)
        wrapped.settimeout(socket.getdefaulttimeout())

        host, port = self.endpoint.hostport
        conn = http.client.HTTPConnection(str(host), port)
        conn.sock = wrapped
        conn.auto_open = False
        return conn

    def connectSocket(self):
        """Open a connection to the proxy, or endpoint if no proxy."""
        host, port = self.local.hostport
        if hasattr(host, 'resolve'):
            host = host.resolve()[0]
        sock = socket.socket(host.family, socket.SOCK_STREAM)
        sock.settimeout(self.connectTimeout)
        sock.connect((str(host), port))
        return sock

    def startTunnel(self, sock):
        """If needed, start a HTTP CONNECT tunnel on the proxy connection."""
        if not self.doTunnel:
            return sock

        # Send request
        lines = [
                "CONNECT %s HTTP/1.0" % (self.endpoint.hostport,),
                "User-Agent: %s" % (self.userAgent,),
                ]
        if self.proxy.userpass[0]:
            lines.append("Proxy-Authorization: " +
                    basicAuth(self.proxy.userpass))
        lines.extend(['', ''])
        sock.sendall('\r\n'.join(lines).encode('latin-1'))

        # Parse response to make sure the tunnel was opened successfully.
        resp = http.client.HTTPResponse(sock)
        try:
            resp.begin()
        except http.client.BadStatusLine:
            raise socket.error(-42, "Bad Status Line from proxy %s" %
                    (self.proxy,))
        if resp.status != 200:
            raise socket.error(-71,
                    "HTTP response error from HTTP proxy %s: %s %s" %
                    (self.proxy, resp.status, resp.reason))

        # We can safely close the response, it duped the original socket
        resp.close()
        return sock

    def startSSL(self, sock):
        """If needed, start SSL on the proxy or endpoint connection."""
        if not self.doSSL:
            return sock
        return startSSLWithChecker(sock, self.caCerts, self.commonName)

    def requestOnce(self, conn, req):
        if self.proxy and self.proxy.userpass[0] and not self.doTunnel:
            req.headers['Proxy-Authorization'] = basicAuth(
                    self.proxy.userpass)
        try:
            req.sendRequest(conn, isProxied=(self.proxy is not None))
        except (KeyboardInterrupt, SystemExit):
            raise
        except:
            wrapped = util.SavedException()
            raise http_error.RequestError(wrapped)

        # Wait for a response.
        lastTimeout = time.time()
        while True:
            if req.abortCheck and req.abortCheck():
                raise http_error.AbortError()

            # Wait 5 seconds for a response.
            pending = getattr(conn.sock, 'pending', None)
            if pending and pending():
                break
            try:
                active = select.select([conn.sock], [], [], 5)[0]
            except select.error as err:
                if err.args[0] == errno.EINTR:
                    # Interrupted system call -- we caught a signal but it was
                    # handled safely.
                    continue
                raise
            if active:
                break

            # Still no response from the server. Send blank lines to keep the
            # connection alive, in case the server is behind a load balancer or
            # firewall with short connection timeouts.
            now = time.time()
            if now - lastTimeout >= 15:
                conn.send(b'\r\n')
                lastTimeout = now

        return conn.getresponse()


def makeClientContext(caCerts):
    """Build a client TLS context.

    With caCerts (files, directories or globs) the server certificate and
    hostname are verified. Without them the connection is encrypted but the
    peer is not verified, as in Python 2 Conary.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if not caCerts:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        warnings.warn("no trustedCerts are configured; server certificates "
                "will not be validated!")
        return ctx
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.check_hostname = True
    paths = []
    for path in caCerts:
        paths.extend(sorted(glob.glob(path)))
    for path in paths:
        if os.path.isdir(path):
            ctx.load_verify_locations(capath=path)
        elif os.path.exists(path):
            ctx.load_verify_locations(cafile=path)
    return ctx


def startSSLWithChecker(sock, caCerts, commonName):
    """Start TLS on the given socket, verifying the server if caCerts is set.

    Returns the wrapped socket.
    """
    ctx = makeClientContext(caCerts)
    try:
        return ctx.wrap_socket(sock, server_hostname=commonName)
    except ssl.SSLCertVerificationError as err:
        raise SSLVerificationError(str(err)) from err
