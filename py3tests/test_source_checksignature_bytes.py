"""_Source.checkSignature hands the signed document to the PGP code as bytes.

The document is an archive (not UTF-8); opening it in text mode died with
UnicodeDecodeError in openpgpfile._updateHash.
"""
import pytest

from conary.build import source
from conary.lib import openpgpfile

DOC = b'BZh91AY&SY\x81\xad\xbc\x10\xff\xfe'


class FakeKey:
    def getKeyId(self):
        return b'KEYID'

    def getCryptoKey(self):
        return None


class FakeSig:
    def __init__(self, fail=False):
        self.fail = fail
        self.seen = None
        self.stream = None

    def getSignerKeyId(self):
        return b'KEYID'

    def verifyDocument(self, cryptoKey, stream):
        self.seen = stream.read()
        self.stream = stream
        if self.fail:
            raise openpgpfile.SignatureError('bad')


def _src(tmp_path, monkeypatch, sig):
    src = source.addArchive.__new__(source.addArchive)
    src.keyid = None
    gpg = tmp_path / 'doc.sig'
    gpg.write_bytes(b'sig')
    src.localgpgfile = str(gpg)
    monkeypatch.setattr(src, '_getPublicKey', lambda: FakeKey())
    monkeypatch.setattr(openpgpfile, 'readSignature', lambda f: sig)
    doc = tmp_path / 'doc.tar.bz2'
    doc.write_bytes(DOC)
    return src, str(doc)


def test_document_read_as_bytes_and_closed(tmp_path, monkeypatch):
    sig = FakeSig()
    src, doc = _src(tmp_path, monkeypatch, sig)
    src.checkSignature(doc)
    assert sig.seen == DOC
    assert sig.stream.closed


def test_bad_signature_is_a_source_error_and_document_closed(
        tmp_path, monkeypatch):
    sig = FakeSig(fail=True)
    src, doc = _src(tmp_path, monkeypatch, sig)
    with pytest.raises(source.SourceError):
        src.checkSignature(doc)
    assert sig.stream.closed
