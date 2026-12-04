"""Tag handler output: the default callback and the forked handler child."""
import io
import sys

import pytest

from conary import callbacks
from conary.local import update


def test_default_callback_writes_one_line_per_message(monkeypatch):
    out = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', out)
    cb = callbacks.UpdateCallback()
    cb.tagHandlerOutput('testtag', 'first\n')
    cb.tagHandlerOutput('testtag', 'second\n', stderr=True)
    # msg already carries its newline; no separator may follow it
    assert out.getvalue() == '[testtag] first\n[testtag] second\n'


class _TagInfo:
    def __init__(self, file, tag):
        self.file = file
        self.tag = tag
        self.datasource = 'args'


class _Recorder(callbacks.UpdateCallback):
    def __init__(self):
        callbacks.UpdateCallback.__init__(self)
        self.msgs = []
        self.errors = []

    def tagHandlerOutput(self, tag, msg, stderr=False):
        self.msgs.append((tag, msg, stderr))

    def error(self, msg, *args):
        self.errors.append(msg % args if args else msg)


@pytest.fixture
def realStreams(monkeypatch):
    """Make sys.stderr something other than fd 2, as pytest capture does."""
    monkeypatch.setattr(sys, 'stderr', io.StringIO())


def test_child_exec_failure_reaches_parent_on_fd2(realStreams):
    missing = '/nonexistent-conary-tag-handler'
    tagInfo = _TagInfo(missing, 'foo')
    cb = _Recorder()
    cmd = update.TagCommand(cb)
    cmd.addCommand(tagInfo, 'files', 'update', ['/bam'])
    cmd.run(None, '/')
    stderrMsgs = [m for m in cb.msgs if m[2]]
    assert len(stderrMsgs) == 1
    assert stderrMsgs[0][0] == 'foo'
    # Python 3 puts the filename into the execve error text
    assert stderrMsgs[0][1] == (
        "[Errno 2] No such file or directory: '%s'\n" % missing)
    assert cb.errors == ['%s failed' % missing]


class _MultiTagInfo(_TagInfo):
    def __init__(self, file, tag):
        _TagInfo.__init__(self, file, tag)
        self.datasource = 'multitag'


def test_multitag_handler_receives_stdin_protocol(tmp_path):
    handler = tmp_path / 'handler.sh'
    out = tmp_path / 'got'
    handler.write_text('#!/bin/sh\ncat > %s\necho done\n' % out)
    handler.chmod(0o755)
    cb = _Recorder()
    cmd = update.TagCommand(cb)
    cmd.addCommand(_MultiTagInfo(str(handler), 'tag1'), 'files', 'update',
                   ['/etc/multi'])
    cmd.addCommand(_MultiTagInfo(str(handler), 'tag2'), 'files', 'update',
                   ['/etc/multi'])
    cmd.run(None, '/')
    assert cb.errors == []
    assert out.read_text() == 'tag1 tag2\n/etc/multi\n'
    assert [m[1] for m in cb.msgs] == ['done\n']


def test_stdin_feeder_failure_reaches_fd2(tmp_path, monkeypatch, capfd):
    # the stdin feeder is a forked child too; its error must go to fd 2,
    # not to sys.stderr (which is not fd 2 under capture)
    handler = tmp_path / 'handler.sh'
    handler.write_text('#!/bin/sh\ncat > /dev/null\n')
    handler.chmod(0o755)

    def boom(self, fd, datasource, hi, tagInfo):
        raise RuntimeError('feeder broke')

    monkeypatch.setattr(update.TagCommand, '_writeHandlerInput', boom)
    monkeypatch.setattr(sys, 'stderr', io.StringIO())
    cb = _Recorder()
    cmd = update.TagCommand(cb)
    cmd.addCommand(_MultiTagInfo(str(handler), 'tag1'), 'files', 'update',
                   ['/etc/multi'])
    cmd.run(None, '/')
    assert 'feeder broke\n' in capfd.readouterr().err
