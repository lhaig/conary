"""Scripts that emit binary data must write through sys.stdout.buffer.

dumpcontainer is run for real.  createAppOnlyArchive and
createBootstrapArchive are shell scripts that need a live repository, so the
embedded ``python -c`` tar writer (the code that does the binary write) is
extracted from the script text and run on its own.

Known, not fixed here: that embedded snippet still calls the Py2 builtin
``file()`` and the shell calls bare ``python``.  Tests that need member
contents define ``builtins.file`` in the test-side prelude only.
"""
import gzip
import io
import os
import re
import subprocess
import sys
import tarfile

import pytest

from conary.lib import sha1helper
from conary.repository import filecontainer, filecontents

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')
PAYLOAD = b'\x00\xff\x80binary \xc3\x28 payload\r\n' * 40
NAME = bytes(range(0x10, 0x20))

# stands in for the Py2 file() builtin used by the archive scripts; test only
FILE_SHIM = "import builtins; builtins.file = lambda p: open(p, 'rb')\n"


def _env():
    return dict(os.environ, PYTHONPATH=ROOT)


def _run(args, **kw):
    return subprocess.run(
        [sys.executable, '-bb'] + args, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, env=_env(), timeout=120, **kw)


@pytest.fixture
def container(tmp_path):
    p = tmp_path / 'c.ccs'
    with open(p, 'w+b') as f:
        fc = filecontainer.FileContainer(f)
        fc.addFile(NAME, filecontents.FromString(PAYLOAD), b'tag')
    from conary.lib import util
    fc = filecontainer.FileContainer(
        util.ExtendedFile(str(p), 'rb', buffering=False))
    name, tag, sub = fc.getNextFile()
    assert name == NAME
    stored = sub.read()
    assert stored[:2] == b'\x1f\x8b'
    return str(p), stored


class TestDumpcontainer:
    script = os.path.join(SCRIPTS, 'dumpcontainer')

    def test_extract_writes_stored_bytes(self, container):
        path, stored = container
        proc = _run([self.script, path, sha1helper.md5ToString(NAME)],
                    stdin=subprocess.DEVNULL)
        assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')
        assert proc.stdout == stored
        assert gzip.decompress(proc.stdout) == PAYLOAD

    def test_str_stdout_mutation_fails(self, container, tmp_path):
        # mutation control: a copy of the script writing via sys.stdout
        path, stored = container
        with open(self.script) as f:
            text = f.read()
        old = 'sys.stdout.buffer.write(f.read())'
        assert text.count(old) > 0
        mutated = tmp_path / 'dumpcontainer_mut'
        mutated.write_text(text.replace(old, 'sys.stdout.write(f.read())'))
        proc = _run([str(mutated), path, sha1helper.md5ToString(NAME)],
                    stdin=subprocess.DEVNULL)
        assert proc.returncode != 0
        assert b'TypeError' in proc.stderr
        assert proc.stdout != stored


def _snippet(script):
    with open(os.path.join(SCRIPTS, script)) as f:
        text = f.read()
    found = re.findall(r"python -c '(.*?)'\)", text, re.S)
    assert len(found) == 1
    return found[0]


ARCHIVE_SCRIPTS = ['createAppOnlyArchive', 'createBootstrapArchive']


@pytest.mark.parametrize('script', ARCHIVE_SCRIPTS)
class TestArchiveTarWriter:
    def test_empty_list_gives_valid_empty_gzip_tar(self, script, tmp_path):
        proc = _run(['-c', _snippet(script)], cwd=tmp_path, input=b'')
        assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')
        assert proc.stdout[:2] == b'\x1f\x8b'
        with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode='r:gz') as t:
            assert t.getnames() == []

    def test_member_contents_and_ownership(self, script, tmp_path):
        (tmp_path / 'sub').mkdir()
        (tmp_path / 'sub' / 'blob').write_bytes(PAYLOAD)
        (tmp_path / 'top').write_bytes(b'\xff\xfe')
        proc = _run(['-c', FILE_SHIM + _snippet(script)], cwd=tmp_path,
                    input=b'./sub/blob\n./top\n')
        assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')
        with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode='r:gz') as t:
            assert t.getnames() == ['./sub/blob', './top']
            for m in t.getmembers():
                assert (m.uid, m.gid, m.uname, m.gname) == (
                    0, 0, 'root', 'root')
            assert t.extractfile('./sub/blob').read() == PAYLOAD
            assert t.extractfile('./top').read() == b'\xff\xfe'

    def test_str_stdout_mutation_fails(self, script, tmp_path):
        snippet = _snippet(script)
        assert 'sys.stdout.buffer' in snippet
        mutated = snippet.replace('sys.stdout.buffer', 'sys.stdout')
        proc = _run(['-c', mutated], cwd=tmp_path, input=b'')
        assert proc.returncode != 0
        assert b'TypeError' in proc.stderr
