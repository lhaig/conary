"""cvc diff output is text built from bytes file contents.

checkin._iterChangeSet yields str lines: contents lines are decoded with
sha1helper.toStr (utf-8, surrogateescape) so a non-UTF-8 line survives, and
diff() writes them back as the original bytes.  '+%s' % bytes does not
raise on Python 3, it prints "+b'...'", so these tests assert exact lines.
"""
import io
import sys

from conary import checkin, files, trove, versions
from conary.deps import deps
from conary.lib import sha1helper
from conary.repository import changeset, filecontents

FLAVOR = deps.Flavor()
NEW_CONTENT = b'ok\n\xff\xfe bad\n'
OLD = b'same\n\xff old\n'
NEW = b'same\n\xfe new\n'
CONTENT_DIFF = b'@@ -1,2 +1,2 @@\n same\n-\xff old\n+\xfe new\n'


def _ver(rev):
    return versions.ThawVersion('/localhost@rpl:linux/%d.0:%s-1' %
                                (1000 + int(rev), rev))


def _cfg(tmp_path, name, data, pathId):
    p = tmp_path / name
    p.write_bytes(data)
    f = files.FileFromFilesystem(str(p), pathId)
    f.flags.isConfig(True)
    return f


def _build(tmp_path):
    newId, chgId = b'\x01' * 16, b'\x02' * 16
    oldTrv = trove.Trove('foo:source', _ver(1), FLAVOR)
    chgOld = _cfg(tmp_path, 'chg-old', OLD, chgId)
    oldTrv.addFile(chgId, '/chg.conf', _ver(1), chgOld.fileId())

    newTrv = trove.Trove('foo:source', _ver(2), FLAVOR)
    chgNew = _cfg(tmp_path, 'chg-new', NEW, chgId)
    newTrv.addFile(chgId, '/chg.conf', _ver(2), chgNew.fileId())
    added = _cfg(tmp_path, 'added', NEW_CONTENT, newId)
    newTrv.addFile(newId, '/new.conf', _ver(2), added.fileId())

    cs = changeset.ChangeSet()
    cs.newTrove(newTrv.diff(oldTrv)[0])
    cs.addFile(None, added.fileId(), added.freeze())
    cs.addFileContents(newId, added.fileId(), changeset.ChangedFileTypes.file,
                       filecontents.FromString(NEW_CONTENT), True)
    cs.addFile(chgOld.fileId(), chgNew.fileId(), chgNew.diff(chgOld))
    cs.addFileContents(chgId, chgNew.fileId(), changeset.ChangedFileTypes.diff,
                       filecontents.FromString(CONTENT_DIFF), True)
    return cs, oldTrv


def _lines(tmp_path):
    cs, oldTrv = _build(tmp_path)
    return list(checkin._iterChangeSet(None, cs, oldTrv, oldTrv))


def test_every_line_is_str(tmp_path):
    lines = _lines(tmp_path)
    assert [x for x in lines if not isinstance(x, str)] == []
    assert not [x for x in lines if "b'" in x]


def test_new_config_file_lines(tmp_path):
    lines = _lines(tmp_path)
    i = lines.index('/new.conf: new')
    assert lines[i + 1:i + 6] == [
        '--- /dev/null', '+++ /new.conf', '@@ -0,0 +2 @@',
        '+ok', '+' + sha1helper.toStr(b'\xff\xfe bad')]
    assert sha1helper.toBytes(lines[i + 5][1:]) == b'\xff\xfe bad'


def test_changed_config_file_diff_lines(tmp_path):
    lines = _lines(tmp_path)
    i = lines.index('/chg.conf: changed')
    j = [n for n, x in enumerate(lines) if x.startswith('--- /chg.conf')][0]
    assert j > i
    assert lines[j + 2:j + 6] == [
        '@@ -1,2 +1,2 @@', ' same', '-' + sha1helper.toStr(b'\xff old'),
        '+' + sha1helper.toStr(b'\xfe new')]
    assert sha1helper.toBytes(lines[j + 4][1:]) == b'\xff old'


class _Stdout(io.TextIOWrapper):
    """a strict UTF-8 stdout, like a terminal"""

    def __init__(self):
        self.raw = io.BytesIO()
        super().__init__(self.raw, encoding='utf-8', errors='strict')


def test_diff_writes_original_bytes(tmp_path, monkeypatch):
    cs, oldTrv = _build(tmp_path)
    monkeypatch.setattr(checkin, '_getIterDiff',
                        lambda *a, **kw: checkin._iterChangeSet(
                            None, cs, oldTrv, oldTrv))
    out = _Stdout()
    monkeypatch.setattr(sys, 'stdout', out)
    assert checkin.diff(None) == 1
    out.flush()
    data = out.raw.getvalue()
    assert b'+\xff\xfe bad\n' in data
    assert b'-\xff old\n+\xfe new\n' in data
    assert b"b'" not in data


def test_diff_prints_without_a_buffer(tmp_path, monkeypatch):
    cs, oldTrv = _build(tmp_path)
    monkeypatch.setattr(checkin, '_getIterDiff',
                        lambda *a, **kw: iter(['+plain', '-text']))
    out = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', out)
    assert checkin.diff(None) == 1
    assert out.getvalue() == '+plain\n-text\n'


def test_rdiff_writes_original_bytes(tmp_path, monkeypatch):
    cs, oldTrv = _build(tmp_path)
    monkeypatch.setattr(checkin, '_getIterRdiff',
                        lambda *a, **kw: checkin._iterChangeSet(
                            None, cs, oldTrv, oldTrv))
    out = _Stdout()
    monkeypatch.setattr(sys, 'stdout', out)
    checkin.rdiff(None, None, 'foo', None, None)
    out.flush()
    assert b'+\xff\xfe bad\n' in out.raw.getvalue()
