"""source._extractFilesFromISO copies file payloads as bytes.

isoinfo is not installed in the devenv container, so a stand-in script on
PATH plays the part: it reports Joliet, lists one file and prints that
file's bytes (not valid UTF-8) for -x.
"""
import os
import stat

import pytest

from conary.build import source

PAYLOAD = b'\x00\x81\xfe binary \xff\n'

FAKE = """#!/bin/sh
case "$*" in
  *" -d "*|"-d "*) echo "Joliet with UCS level 3 found" ;;
  *" -f"*) echo "/dir/file.bin" ;;
  *" -x "*) printf '\\000\\201\\376 binary \\377\\n' ;;
esac
"""


@pytest.fixture
def fakeIsoinfo(tmp_path, monkeypatch):
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    script = bindir / 'isoinfo'
    script.write_text(FAKE)
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv('PATH', str(bindir) + os.pathsep + os.environ['PATH'])
    return tmp_path


def test_extract_writes_payload_bytes(fakeIsoinfo):
    dest = fakeIsoinfo / 'out'
    dest.mkdir()
    source._extractFilesFromISO('fake.iso', str(dest))
    assert (dest / 'dir' / 'file.bin').read_bytes() == PAYLOAD


# An ISO entry name and an ISO path that would run a command if they ever
# reached a shell (MARKER is substituted with a path inside tmp_path).
HOSTILE_FAKE = """#!/bin/sh
case "$*" in
  *" -d "*|"-d "*) echo "Joliet with UCS level 3 found" ;;
  *" -f"*) echo "/a'\\$(touch MARKER)'.bin" ;;
  *" -x "*) printf 'payload' ;;
esac
"""


@pytest.fixture
def hostileIsoinfo(tmp_path, monkeypatch):
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    marker = tmp_path / 'MARKER'
    script = bindir / 'isoinfo'
    script.write_text(HOSTILE_FAKE.replace('MARKER', str(marker)))
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv('PATH', str(bindir) + os.pathsep + os.environ['PATH'])
    return tmp_path, marker


def test_hostile_entry_name_is_not_shell_interpreted(hostileIsoinfo):
    tmp, marker = hostileIsoinfo
    dest = tmp / 'out'
    dest.mkdir()
    source._extractFilesFromISO('fake.iso', str(dest))
    assert not marker.exists()
    assert (dest / ("a'$(touch %s)'.bin" % marker)).read_bytes() == b'payload'


def test_hostile_iso_path_is_not_shell_interpreted(fakeIsoinfo):
    marker = fakeIsoinfo / 'ISOMARKER'
    dest = fakeIsoinfo / 'out'
    dest.mkdir()
    iso = "x'$(touch %s)'.iso" % marker
    source._extractFilesFromISO(iso, str(dest))
    assert not marker.exists()
    assert (dest / 'dir' / 'file.bin').read_bytes() == PAYLOAD
