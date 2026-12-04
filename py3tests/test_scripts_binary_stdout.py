"""Scripts that emit binary data must write through sys.stdout.buffer.

dumpcontainer and the two archive scripts are run for real.  The archive
scripts get stub ``conary`` and ``python`` commands first on PATH (the stub
``python`` fails, so a bare ``python`` in the script is caught even though the
dev container has one); ``python3`` is a symlink to the test interpreter.  The
embedded ``python3 -c`` tar writer is also run on its own for the empty list
and the stdout mutation control.

dumpcontainer multi-file mode prints "<name> not found" and carries on (exit
0) for a missing name, like single mode; that is a chosen behaviour.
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
    found = re.findall(r"python3 -c '(.*?)'\)", text, re.S)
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
        proc = _run(['-c', _snippet(script)], cwd=tmp_path,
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


PATHID = bytes(range(0x30, 0x40))
FILEID = bytes(range(0x50, 0x64))
PLAIN = b'CONARYCHANGESET'
PLAIN_DATA = b'plain \x00\xff data\n' * 10
KEY_DATA = b'keyed \xfe data\n' * 10
PATHID_DATA = b'pathid data\n' * 10


@pytest.fixture
def multi(tmp_path):
    from conary.lib import util
    p = tmp_path / 'm.ccs'
    with open(p, 'w+b') as f:
        fc = filecontainer.FileContainer(f)
        fc.addFile(PATHID, filecontents.FromString(PATHID_DATA), b'ptag')
        fc.addFile(PATHID + FILEID, filecontents.FromString(KEY_DATA),
                   b'ktag')
        fc.addFile(PLAIN, filecontents.FromString(PLAIN_DATA), b'tag')
    fc = filecontainer.FileContainer(
        util.ExtendedFile(str(p), 'rb', buffering=False))
    stored = {}
    while True:
        rc = fc.getNextFile()
        if not rc:
            break
        stored[rc[0]] = rc[2].read()
    return str(p), stored


class TestDumpcontainerNames:
    script = os.path.join(SCRIPTS, 'dumpcontainer')

    def _ok(self, args):
        proc = _run([self.script] + args, stdin=subprocess.DEVNULL)
        assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')
        return proc.stdout

    def test_list_mode(self, multi):
        path, stored = multi
        out = self._ok([path]).decode().splitlines()
        assert out == [
            '%s (ptag) %d' % (sha1helper.md5ToString(PATHID),
                              len(stored[PATHID])),
            '%s,%s (ktag) %d' % (sha1helper.md5ToString(PATHID),
                                 sha1helper.sha1ToString(FILEID),
                                 len(stored[PATHID + FILEID])),
            'CONARYCHANGESET (tag) %d' % len(stored[PLAIN]),
        ]

    def test_single_extract_plain_name(self, multi):
        path, stored = multi
        assert self._ok([path, 'CONARYCHANGESET']) == stored[PLAIN]

    def test_single_extract_by_key(self, multi):
        path, stored = multi
        arg = (sha1helper.md5ToString(PATHID) + ','
               + sha1helper.sha1ToString(FILEID))
        assert len(arg) == 73
        assert self._ok([path, arg]) == stored[PATHID + FILEID]

    def test_single_not_found(self, multi):
        path, _ = multi
        assert self._ok([path, 'NOSUCHNAME']) == b'NOSUCHNAME not found\n'

    def test_multi_extract_in_order_given(self, multi):
        path, stored = multi
        hexid = sha1helper.md5ToString(PATHID)
        out = self._ok([path, hexid, 'CONARYCHANGESET'])
        assert out == (
            ('-- %s\n' % hexid).encode() + stored[PATHID] + b'---\n'
            + b'-- CONARYCHANGESET\n' + stored[PLAIN] + b'---\n')

    def test_multi_extract_reverse_order(self, multi):
        # needs the container to rewind between lookups
        path, stored = multi
        out = self._ok([path, 'CONARYCHANGESET',
                        sha1helper.md5ToString(PATHID)])
        assert out.startswith(b'-- CONARYCHANGESET\n' + stored[PLAIN])
        assert stored[PATHID] in out

    def test_multi_not_found(self, multi):
        path, stored = multi
        out = self._ok([path, 'NOSUCH', 'CONARYCHANGESET'])
        assert out == (b'-- NOSUCH\nNOSUCH not found\n'
                       b'-- CONARYCHANGESET\n' + stored[PLAIN] + b'---\n')

    @pytest.mark.parametrize('old,new', [
        ('toStr(name)', 'name'),
        ('toStr(tag)', 'tag'),
        ('toBytes(arg)', 'arg'),
        ('    c.reset()\n', ''),
    ])
    def test_mutations_fail(self, multi, tmp_path, old, new):
        path, stored = multi
        with open(self.script) as f:
            text = f.read()
        assert old in text
        mutated = tmp_path / 'dumpcontainer_mut'
        mutated.write_text(text.replace(old, new))
        if old == '    c.reset()\n':
            args = [path, 'CONARYCHANGESET', sha1helper.md5ToString(PATHID)]
        elif old == 'toBytes(arg)':
            args = [path, 'CONARYCHANGESET']
        else:
            args = [path]
        proc = _run([str(mutated)] + args, stdin=subprocess.DEVNULL)
        good = _run([self.script] + args, stdin=subprocess.DEVNULL)
        assert good.returncode == 0
        assert proc.returncode != 0 or proc.stdout != good.stdout


STUB_CONARY = """#!/bin/sh
root=
cmd=$1
for a in "$@"; do
    case "$a" in --root=*) root=${a#--root=};; esac
done
if [ "$cmd" = update ]; then
    mkdir -p $root/var/lib/conarydb $root/var/log $root/usr/bin $root/opt
    echo manifest > $root/var/lib/conarydb/manifest
    echo conary > $root/usr/bin/conary
    printf '\\000\\377\\200binary\\r\\n' > $root/opt/blob.bin
fi
exit 0
"""
BLOB = b'\x00\xff\x80binary\r\n'

ARCHIVES = {
    'createAppOnlyArchive': ['centos6-x86_64-apponly.tar.gz'],
    'createBootstrapArchive': ['centos-6e-x86-conaryBootstrap.tar.gz',
                               'centos-6e-x86_64-conaryBootstrap.tar.gz'],
}


@pytest.mark.parametrize('script', ARCHIVE_SCRIPTS)
def test_archive_script_end_to_end(script, tmp_path):
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    (bindir / 'conary').write_text(STUB_CONARY)
    (bindir / 'conary').chmod(0o755)
    (bindir / 'python').write_text(
        '#!/bin/sh\necho "bare python called" >&2\nexit 1\n')
    (bindir / 'python').chmod(0o755)
    os.symlink(sys.executable, bindir / 'python3')
    work = tmp_path / 'work'
    work.mkdir()
    tmpdir = tmp_path / 'tmp'
    tmpdir.mkdir()
    env = dict(os.environ, PATH='%s:%s' % (bindir, os.environ['PATH']),
               TMPDIR=str(tmpdir))
    proc = subprocess.run(
        [os.path.join(SCRIPTS, script)], cwd=work, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=120)
    err = proc.stderr.decode('utf-8', 'replace')
    assert 'bare python called' not in err, err
    assert 'Traceback' not in err and 'NameError' not in err, err
    assert sorted(os.listdir(work)) == sorted(ARCHIVES[script])
    for name in ARCHIVES[script]:
        with tarfile.open(work / name, mode='r:gz') as t:
            names = t.getnames()
            assert './manifest' not in names
            assert not any(n.endswith('/manifest') for n in names)
            assert './opt/blob.bin' in names and './usr/bin/conary' in names
            for m in t.getmembers():
                assert (m.uid, m.gid, m.uname, m.gname) == (
                    0, 0, 'root', 'root')
            assert t.extractfile('./opt/blob.bin').read() == BLOB
            if script == 'createBootstrapArchive':
                assert './root/conaryBootstrap/adopt' in names
                assert './root/conaryBootstrap/installrpm' in names
    assert os.listdir(tmpdir) == []
