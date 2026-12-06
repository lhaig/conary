"""Per-run test CA and certificate generation, shared by the TLS tests.

Everything is created with the openssl command into a caller-supplied
temporary directory; no key or certificate is ever stored in the repository.
"""
import subprocess


def openssl(*args, **kw):
    # a missing openssl is a failure, not a skip
    res = subprocess.run(('openssl',) + args, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=120, **kw)
    assert res.returncode == 0, res.stdout
    return res.stdout


def makeCA(d, name, cn):
    key, crt = str(d / (name + '.key')), str(d / (name + '.pem'))
    openssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-sha256',
            '-days', '30', '-keyout', key, '-out', crt,
            '-subj', '/O=%s' % cn,
            '-addext', 'basicConstraints=critical,CA:TRUE',
            '-addext', 'keyUsage=critical,keyCertSign,cRLSign',
            '-addext', 'subjectKeyIdentifier=hash',
            '-addext', 'authorityKeyIdentifier=keyid:always')
    return crt, key


def makeCert(d, name, host, caCrt, caKey, ips=()):
    key, csr, crt = [str(d / (name + x)) for x in ('.key', '.csr', '.crt')]
    ext = str(d / (name + '.ext'))
    openssl('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', key,
            '-out', csr, '-subj', '/O=Test/CN=%s' % host)
    with open(ext, 'w') as f:
        f.write('basicConstraints=CA:FALSE\nsubjectAltName=%s\n'
                'subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n'
                % ','.join(['DNS:' + host] + ['IP:' + i for i in ips]))
    openssl('x509', '-req', '-in', csr, '-CA', caCrt, '-CAkey', caKey,
            '-CAcreateserial', '-sha256', '-days', '30', '-extfile', ext,
            '-out', crt)
    return crt, key


class Certs:
    pass


def buildCerts(d):
    """Per-run CAs and certificates under `d` (a pathlib.Path).

    `good` is for localhost (DNS and 127.0.0.1); `wrongHost` carries
    neither.  Nothing here is ever written outside `d`.
    """
    c = Certs()
    c.dir = d
    c.ca, caKey = makeCA(d, 'ca1', 'Test CA One')
    c.otherCa, _ = makeCA(d, 'ca2', 'Test CA Two')
    c.good = makeCert(d, 'good', 'localhost', c.ca, caKey,
                      ips=('127.0.0.1',))
    c.wrongHost = makeCert(d, 'other', 'otherhost.invalid', c.ca, caKey)
    # hashed directory, as capath requires; and a glob-able pair of files
    c.hashed = d / 'hashed'
    c.hashed.mkdir()
    with open(c.ca, 'rb') as f:
        (c.hashed / 'ca1.pem').write_bytes(f.read())
    openssl('rehash', str(c.hashed))
    c.globDir = d / 'globs'
    c.globDir.mkdir()
    (c.globDir / 'ca-a.pem').write_bytes(open(c.otherCa, 'rb').read())
    (c.globDir / 'ca-b.pem').write_bytes(open(c.ca, 'rb').read())
    return c
