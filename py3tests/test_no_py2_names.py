"""conary/ no longer uses the Python 2 only names or positional comparators."""
import ast
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONARY = os.path.join(ROOT, 'conary')
TREES = [os.path.join(ROOT, d) for d in ('conary', 'conary_test', 'testharness')]

# Every builtin or module Python 3 removed.  pyflakes reports a use of one of
# these as an undefined name (unless the module defines it, as compat does).
PY2_BUILTINS = ('file|cmp|unicode|long|basestring|xrange|raw_input|execfile|'
                'reduce|apply|intern|buffer|unichr|xmlrpclib|reload|'
                'StandardError|cPickle|StringIO|cStringIO')
# (owner, attribute) pairs Python 3 removed (string.split and friends are
# left out: a local variable named string is common); pyflakes cannot see these.
PY2_ATTRS = frozenset(
    [('itertools', n) for n in ('izip', 'imap', 'ifilter', 'ifilterfalse',
                                'izip_longest')]
    + [('sys', 'maxint'), ('os', 'getcwdu')]
    + [('string', n) for n in ('letters', 'uppercase', 'lowercase',
                               'maketrans', 'join', 'atoi', 'atof', 'zfill')])
# Removed on any receiver: Thread.isAlive (use is_alive).
PY2_ANY_ATTRS = frozenset(['isAlive'])


def _sources():
    for dirpath, dirnames, filenames in os.walk(CONARY):
        for fn in filenames:
            if fn.endswith('.py'):
                path = os.path.join(dirpath, fn)
                with open(path, encoding='utf-8') as f:
                    yield path, f.read()


def _all_sources():
    for tree in TREES:
        for dirpath, dirnames, filenames in os.walk(tree):
            for fn in sorted(filenames):
                if fn.endswith('.py'):
                    path = os.path.join(dirpath, fn)
                    with open(path, encoding='utf-8') as f:
                        yield path, f.read()


def test_pyflakes_reports_no_undefined_py2_names():
    pytest.importorskip('pyflakes')
    proc = subprocess.run([sys.executable, '-m', 'pyflakes'] + TREES,
                          capture_output=True, text=True, cwd=ROOT)
    # pyflakes exits 1 when it has warnings; anything else is a crash
    assert proc.returncode in (0, 1), proc.stderr
    bad = [l for l in proc.stdout.splitlines()
           if re.search(r"undefined name '(%s)'" % PY2_BUILTINS, l)]
    assert bad == []


def _removed_attrs(src, path):
    hits = []
    for node in ast.walk(ast.parse(src, path)):
        if not isinstance(node, ast.Attribute):
            continue
        if node.attr in PY2_ANY_ATTRS:
            hits.append('%s:%d .%s' % (path, node.lineno, node.attr))
        elif (isinstance(node.value, ast.Name)
                and (node.value.id, node.attr) in PY2_ATTRS):
            hits.append('%s:%d %s.%s' % (path, node.lineno, node.value.id,
                                         node.attr))
    return hits


def _indexed_exceptions(src, path):
    hits = []
    for node in ast.walk(ast.parse(src, path)):
        if isinstance(node, ast.ExceptHandler) and node.name:
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Subscript)
                        and isinstance(sub.value, ast.Name)
                        and sub.value.id == node.name):
                    hits.append('%s:%d %s[...]' % (path, sub.lineno,
                                                    node.name))
                if (isinstance(sub, ast.Attribute) and sub.attr == 'message'
                        and isinstance(sub.value, ast.Name)
                        and sub.value.id == node.name):
                    hits.append('%s:%d %s.message' % (path, sub.lineno,
                                                       node.name))
    return hits


def _py2_in_strings(src, path):
    # shell commands and generated python carry removed builtins in strings
    hits = []
    for node in ast.walk(ast.parse(src, path)):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and re.search(r'\b(execfile|raw_input|unicode|xrange)\(',
                              node.value)):
            hits.append('%s:%d' % (path, node.lineno))
    return hits


def test_no_removed_builtins_in_conary_strings():
    hits = []
    for path, src in _sources():
        hits.extend(_py2_in_strings(src, path))
    assert hits == []


def test_string_scanner_bites():
    assert _py2_in_strings('c = "python -c \'execfile(x)\'"\n', 's.py')
    assert not _py2_in_strings('c = "exec(open(x).read())"\n', 's.py')


def test_no_removed_attributes_in_any_tree():
    hits = []
    for path, src in _all_sources():
        hits.extend(_removed_attrs(src, path))
    assert hits == []


def test_no_indexed_or_message_exceptions_in_any_tree():
    hits = []
    for path, src in _all_sources():
        hits.extend(_indexed_exceptions(src, path))
    assert hits == []


@pytest.mark.parametrize('src, expected', [
    ('import itertools\nizip = itertools.izip\n', 1),
    ('itertools.imap(f, x)\n', 1),
    ('t.isAlive()\n', 1),
    ('t.is_alive()\n', 0),
    ('sys.maxint\n', 1),
    ('sys.maxsize\n', 0),
    ('os.getcwdu()\n', 1),
    ('string.letters\n', 1),
    ('string.ascii_letters\n', 0),
    ('x = "itertools.izip"\n', 0),
    ('mytools.izip\n', 0),
])
def test_removed_attribute_scanner_bites(src, expected):
    assert len(_removed_attrs(src, 'scratch.py')) == expected


@pytest.mark.parametrize('src, expected', [
    ('try:\n    f()\nexcept OSError as e:\n    x = e[0]\n', 1),
    ('try:\n    f()\nexcept OSError as e:\n    x = e.message\n', 1),
    ('try:\n    f()\nexcept OSError as e:\n    x = e.args[0]\n', 0),
    ('try:\n    f()\nexcept OSError as e:\n    x = e.errno\n', 0),
])
def test_indexed_exception_scanner_bites(src, expected):
    assert len(_indexed_exceptions(src, 'scratch.py')) == expected


def test_pyflakes_regex_covers_the_whole_name_list():
    for name in PY2_BUILTINS.split('|'):
        line = "x.py:1:1: undefined name '%s'" % name
        assert re.search(r"undefined name '(%s)'" % PY2_BUILTINS, line)


def test_no_tuple_parameter_placeholders():
    hits = [p for p, src in _sources() if 'xxx_todo_changeme' in src]
    assert hits == []


def test_no_positional_sort_comparators():
    hits = []
    for path, src in _sources():
        tree = ast.parse(src, path)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr == 'sort' and node.args:
                # NodeData.sort(sortAlg) and friends take a comparator and
                # wrap it themselves; list.sort takes keywords only.
                if not _is_nodedata_sort(f):
                    hits.append('%s:%d' % (path, node.lineno))
            if (isinstance(f, ast.Name) and f.id == 'sorted'
                    and len(node.args) > 1):
                hits.append('%s:%d' % (path, node.lineno))
    assert hits == []


def _is_nodedata_sort(attr):
    value = attr.value
    return isinstance(value, ast.Name) and value.id == 'nodeData'


def test_no_cmp_keyword_argument():
    for path, src in _sources():
        for node in ast.walk(ast.parse(src, path)):
            if isinstance(node, ast.Call):
                assert all(k.arg != 'cmp' for k in node.keywords), (
                    '%s:%d' % (path, node.lineno))


def test_every_dunder_cmp_class_gets_ordering():
    import importlib
    from conary.lib.compat import CmpMixin
    missing = []
    for path, src in _sources():
        if '__cmp__' not in src or path.endswith('compat.py'):
            continue
        tree = ast.parse(src, path)
        modname = os.path.relpath(path, ROOT)[:-3].replace(os.sep, '.')
        if modname.endswith('.streams') and 'ext' in modname:
            continue    # loaded by path in test_rich_compare
        mod = importlib.import_module(modname)
        for node in ast.walk(tree):
            if (isinstance(node, ast.ClassDef) and any(
                    isinstance(n, ast.FunctionDef) and n.name == '__cmp__'
                    for n in node.body)):
                cls = getattr(mod, node.name, None)
                if cls is not None and not issubclass(cls, CmpMixin):
                    missing.append('%s.%s' % (modname, node.name))
    assert missing == []
