"""ShellCommand actions build .args with ' '.join, BuildCommand keeps the
Python 2 (old-style class) addArgs lookup, and the other removed
string-module calls in conary/ are gone."""
import importlib
import io
import sys

import pytest

from conary.build import action, build
from conary.lib import stackutil, util


class _Macros(dict):
    __getattr__ = dict.__getitem__


class _Cfg:
    debugRecipeExceptions = True


class _Recipe:
    """Smallest object the real RecipeAction/BuildAction chain touches."""
    def __init__(self):
        self.macros = _Macros()
        self.cfg = _Cfg()
        self.buildinfo = None

    def isatty(self):
        return False


def _make(cls, *args, **kw):
    # _getLineNum walks frames up to the first non-Action caller
    return cls(_Recipe(), *args, **kw)


@pytest.mark.parametrize('cls', [build.Run, build.Make])
@pytest.mark.parametrize('args', [('a',), ('a', 'b', 'c'), ('x y', '--z')])
def test_command_args_joined_with_space(cls, args):
    obj = _make(cls, *args)
    assert obj.arglist == args
    assert obj.args == ' '.join(args)
    assert obj.args in obj.command


def test_run_command_expanded():
    obj = _make(build.Run, 'echo', 'hi')
    assert obj.command == '%(envcmd)s%(cdcmd)secho hi'


def test_make_command_expanded():
    obj = _make(build.Make, 'install')
    assert obj.command.startswith("cd '%(actionDir)s'; CFLAGS=")
    assert obj.command.endswith(
        ' make %(overrides)s %(mflags)s %(parallelmflags)s install')


@pytest.mark.parametrize('cls', [build.Run, build.Make])
def test_unexpected_keyword_raises_typeerror(cls):
    with pytest.raises(TypeError, match='unexpected keyword'):
        _make(cls, 'a', bogus=1)


def test_non_str_arg_raises_typeerror():
    with pytest.raises(TypeError):
        _make(build.Run, 'a', 3)


def test_buildcommand_addargs_is_action_addargs():
    assert build.BuildCommand.addArgs is action.Action.addArgs
    assert build.Run.addArgs is action.Action.addArgs


def test_shellcommand_addargs_appends_without_separator():
    obj = _make(build.Run, 'a', 'b')
    action.ShellCommand.addArgs(obj, 'c', 'd')
    assert obj.args == 'a bc d'


@pytest.mark.parametrize('s, subs, start, want', [
    ('hello world', ['o', 'w'], 0, (4, 'o')),
    ('hello world', ['o', 'w'], 5, (6, 'w')),
    ('hello', ['z'], 0, (-1, None)),
])
def test_util_find(s, subs, start, want):
    assert util.find(s, subs, start) == want


def test_stackutil_print_traceback():
    try:
        raise ValueError('boom')
    except ValueError:
        et, ev, tb = sys.exc_info()
    out = io.StringIO()
    stackutil.printTraceBack(tb, out, et, ev)
    assert 'ValueError: boom' in out.getvalue()
    assert 'Traceback' in out.getvalue()


def test_epdb_stackutil_print_traceback():
    epdb_stackutil = importlib.import_module(
        "conary.lib.epdb_embedded.epdb_stackutil")
    try:
        raise ValueError('boom')
    except ValueError:
        et, ev, tb = sys.exc_info()
    out = io.StringIO()
    epdb_stackutil.printTraceBack(tb, out, et, ev)
    assert 'ValueError: boom' in out.getvalue()


def test_excepthook_debug_prints_traceback(capsys, monkeypatch):
    obj = _make(build.Run, 'a')
    hook = action.genExcepthook(obj)
    monkeypatch.setattr(sys, 'excepthook', sys.__excepthook__)
    try:
        raise ValueError('kaboom')
    except ValueError:
        et, ev, tb = sys.exc_info()
    with pytest.raises(SystemExit):
        hook(et, ev, tb)
    assert 'Traceback' in capsys.readouterr().out
