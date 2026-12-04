"""zstd RPM payloads: UncompressedRpmPayload streams them like the others."""
import io
import os
import shutil
import subprocess
import sys

import pytest

from conary import rpmhelper

pytestmark = pytest.mark.skipif(
    not (shutil.which('rpmbuild') and shutil.which('rpm2cpio')),
    reason='rpmbuild/rpm2cpio not available')

SPEC = """\
Name: zstdtest
Version: 1
Release: 1
Summary: zstd payload fixture
License: MIT
BuildArch: noarch

%description
fixture

%install
mkdir -p %{buildroot}/usr/share/zstdtest/sub
head -c 200000 /dev/urandom > %{buildroot}/usr/share/zstdtest/random.bin
seq 1 5000 > %{buildroot}/usr/share/zstdtest/text.txt
ln %{buildroot}/usr/share/zstdtest/text.txt %{buildroot}/usr/share/zstdtest/sub/hard.txt

%files
/usr/share/zstdtest
"""


def _build(tmp_path, payload):
    top = tmp_path / ('top-' + payload)
    for d in ('BUILD', 'RPMS', 'SPECS', 'SOURCES', 'SRPMS', 'BUILDROOT'):
        (top / d).mkdir(parents=True)
    spec = top / 'SPECS' / 'z.spec'
    spec.write_text(SPEC)
    subprocess.run(
        ['rpmbuild', '-bb', '--define', '_topdir %s' % top,
         '--define', '_binary_payload %s' % payload, str(spec)],
        check=True, stdin=subprocess.DEVNULL, capture_output=True,
        env=dict(os.environ, HOME=str(tmp_path)))
    return next((top / 'RPMS').rglob('*.rpm'))


@pytest.fixture(scope='module')
def zstdRpm(tmp_path_factory):
    return _build(tmp_path_factory.mktemp('zstd'), 'w19.zstdio')


@pytest.fixture(scope='module')
def gzipRpm(tmp_path_factory):
    return _build(tmp_path_factory.mktemp('gz'), 'w9.gzdio')


def _expected(rpm):
    return subprocess.run(['rpm2cpio', str(rpm)], check=True,
                          stdin=subprocess.DEVNULL,
                          capture_output=True).stdout


def _sameAsRpm2cpio(data, expected):
    # rpm2cpio zero-pads the archive to a block boundary; the raw payload
    # ends at the TRAILER entry. Everything else must be identical.
    assert expected[:len(data)] == data
    pad = expected[len(data):]
    assert not pad.strip(b'\0')
    assert data.rstrip(b'\0').endswith(b'TRAILER!!!')


def _readAll(stream):
    chunks = []
    while True:
        b = stream.read(4096)
        if not b:
            break
        chunks.append(b)
    return b''.join(chunks)


@pytest.mark.parametrize('fixture,tag', [('gzipRpm', 'gzip'),
                                         ('zstdRpm', 'zstd')])
def test_payload_matches_rpm2cpio(request, fixture, tag):
    rpm = request.getfixturevalue(fixture)
    with open(rpm, 'rb') as f:
        assert rpmhelper.readHeader(f)[rpmhelper.PAYLOADCOMPRESSOR] == tag
        f.seek(0)
        data = _readAll(rpmhelper.UncompressedRpmPayload(f))
    expected = _expected(rpm)
    assert len(expected) > 200000
    _sameAsRpm2cpio(data, expected)

    with open(rpm, 'rb') as f:
        sio = io.BytesIO()
        rpmhelper.extractRpmPayload(f, sio)
    _sameAsRpm2cpio(sio.getvalue(), expected)


def test_zstd_unavailable(zstdRpm, monkeypatch):
    monkeypatch.setitem(sys.modules, 'compression.zstd', None)
    with open(zstdRpm, 'rb') as f:
        with pytest.raises(rpmhelper.UnknownCompressionType) as ei:
            rpmhelper.UncompressedRpmPayload(f)
    msg = str(ei.value.args[0])
    assert 'zstd' in msg
    assert '3.14' in msg


def test_unknown_compressor_unchanged(monkeypatch):
    monkeypatch.setattr(rpmhelper, 'readHeader',
                        lambda f: {rpmhelper.PAYLOADCOMPRESSOR: 'lame'})
    with pytest.raises(rpmhelper.UnknownCompressionType) as ei:
        rpmhelper.UncompressedRpmPayload(io.BytesIO(b''))
    assert ei.value.args[0] == 'lame'
