"""Recipe source embedded in conary_test strings parses on Python 3.

Conary compiles recipe text at cook time, so a Python 2 construct in an
embedded recipe (an old octal literal, a print statement, ``except X, e``)
only shows up when that test reaches the cook.  This scan finds every string
constant that looks like recipe source and compiles it with ast.parse, so the
debt is visible without a repository.

Strings that are %-templates are formatted later, so they are retried with
the placeholders replaced by an identifier.  Pieces joined with ``+`` or
``"\\n".join([...])`` are rebuilt first, with a placeholder identifier in
place of every non-constant piece.  SyntaxWarning (invalid escapes) counts
as a failure: the warning reaches stderr when the recipe is cooked.
"""
import ast
import os
import re
import textwrap
import warnings

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONARY_TEST = os.path.join(ROOT, 'conary_test')

_RECIPE_CLASS = re.compile(r'^[ \t]*class \w+\s*\(.*Recipe.*\)\s*:', re.M)
_PLACEHOLDER = '_PH_'
_PCT = re.compile(r'%%|%\([^)]*\)[-#0 +]*\d*(?:\.\d+)?[a-zA-Z]|%[sdr]')

# (relative path, marker substring) -> reason.  Strings that are
# intentionally not valid Python 3 recipes.  Keyed by a stable marker, never
# a line number; test_allowlist_entries_still_match keeps the list honest.
ALLOWLIST = {
    ('conary_test/cvctest/buildtest/loadrecipetest.py',
     "NameError: name 'b' is not defined"):
        'expected traceback text of a failing recipe load, not recipe source',
}


def looks_like_recipe(text):
    if _RECIPE_CLASS.search(text):
        return True
    return 'class ' in text and 'def setup' in text


# A bare setup() statement, such as the "r.Create('/a', mode=0755)" a test
# hands to a helper that wraps it in a recipe.  looks_like_recipe misses it
# because it holds no class or def.
_FRAGMENT = re.compile(r'^\s*r\.[A-Z]\w*\(')


def looks_like_fragment(text):
    """A complete one-statement fragment.

    Pieces that are continued elsewhere (an open paren, a here-document)
    are not parseable alone and are left to the recipes that embed them.
    """
    return (bool(_FRAGMENT.match(text)) and text.count('(') == text.count(')')
            and "'''" not in text and '\n' not in text.strip())


def _substitute(text):
    return _PCT.sub(
        lambda m: '%' if m.group(0) == '%%' else _PLACEHOLDER, text)


def _parse(text):
    """Return None when text parses, else an error string.

    A SyntaxWarning is reported like an error.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError) as err:
            return err
        err = _bare_tuple_except(tree, text)
        if err is not None:
            return err
    for w in caught:
        if issubclass(w.category, SyntaxWarning):
            return w
    return None


def _bare_tuple_except(tree, text):
    """A SyntaxError for an unparenthesised ``except X, y:`` handler.

    On Python 3.14+ (PEP 758) the Py2 spelling ``except TypeError, err:``
    parses, as a handler for the tuple (TypeError, err), so ast.parse no
    longer rejects it.  The recipe then dies with a NameError for ``err``
    when it runs.  A parenthesised tuple is the only spelling that is
    right on every version.
    """
    for node in ast.walk(tree):
        if (isinstance(node, ast.ExceptHandler)
                and isinstance(node.type, ast.Tuple)):
            segment = ast.get_source_segment(text, node.type) or ''
            if not segment.startswith('('):
                return SyntaxError(
                    "multiple exception types must be parenthesized "
                    "(Py2 'except X, y')",
                    ('<recipe>', node.lineno, node.col_offset, None))
    return None


def _describe(text, err):
    if isinstance(err, SyntaxError):
        lineno = err.lineno or 1
        msg = err.msg
    elif isinstance(err, ValueError):
        return 0, str(err)
    else:
        lineno = err.lineno or 1
        msg = str(err.message)
    lines = text.splitlines()
    src = lines[lineno - 1].strip() if 0 < lineno <= len(lines) else ''
    return lineno, '%s: %s' % (msg, src)


def check_recipe_text(text):
    """Return None if recipe text is valid Python 3, else (lineno, message).

    lineno is relative to the (dedented) text.  The text is parsed as it is;
    only when that fails are %-placeholders substituted and the parse
    repeated, and the error from that second parse is the one reported.
    """
    text = textwrap.dedent(text)
    err = _parse(text)
    if err is None:
        return None
    substituted = _substitute(text)
    if substituted == text:
        return _describe(text, err)
    err = _parse(substituted)
    if err is None:
        return None
    return _describe(substituted, err)


def _flatten_add(node):
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _flatten_add(node.left) + _flatten_add(node.right)
    return [node]


def _str_value(node, env=None):
    """The text a node contributes to a rebuilt string, else None.

    env maps module-level names bound to strings, so that
    a recipe built as preface + tail is rebuilt with the preface text.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and env and node.id in env:
        return env[node.id]
    # 'text %s' % x  contributes its text (a template)
    if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod)
            and _str_value(node.left, env) is not None):
        return _str_value(node.left, env)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        parts = [_str_value(p, env) for p in _flatten_add(node)]
        if all(p is not None for p in parts):
            return ''.join(parts)
    return None


def _join_parts(node):
    """The element nodes of  "sep".join([a, b, ...]), else None."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == 'join' and len(node.args) == 1
            and isinstance(node.func.value, ast.Constant)
            and isinstance(node.func.value.value, str)
            and isinstance(node.args[0], (ast.List, ast.Tuple))):
        return node.func.value.value, node.args[0].elts
    return None


def _rebuild(parts, sep, env=None):
    pieces = []
    for p in parts:
        v = _str_value(p, env)
        pieces.append(_PLACEHOLDER if v is None else v)
    return sep.join(pieces)


def candidate_strings(tree):
    """Yield (lineno, text) for each recipe-like string in an ast tree.

    Fragments joined with + or "sep".join([...]) are rebuilt and yielded once,
    at the line of the outermost node.
    """
    consumed = set()
    env = {}
    for stmt in tree.body:
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)):
            value = _str_value(stmt.value, env)
            if value is not None:
                env[stmt.targets[0].id] = value

    def visit(node):
        text = None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            parts = _flatten_add(node)
            if any(_str_value(p, env) is not None for p in parts):
                text = _rebuild(parts, '', env)
                for p in parts:
                    if _str_value(p, env) is not None:
                        consumed.add(id(p))
                        if isinstance(p, ast.BinOp):
                            consumed.add(id(p.left))
        else:
            joined = _join_parts(node)
            if joined is not None:
                sep, elts = joined
                text = _rebuild(elts, sep, env)
                for p in elts:
                    consumed.add(id(p))
                    if isinstance(p, ast.BinOp):
                        consumed.add(id(p.left))
        if text is not None and looks_like_recipe(text):
            yield node.lineno, text
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and id(node) not in consumed
                and looks_like_recipe(node.value)):
            yield node.lineno, node.value
        for child in ast.iter_child_nodes(node):
            yield from visit(child)

    yield from visit(tree)


REMOVED_BUILTINS = frozenset([
    'file', 'unicode', 'basestring', 'long', 'xrange', 'raw_input', 'execfile',
    'reduce', 'cmp', 'apply', 'intern', 'buffer', 'unichr'])


def _parsed(text):
    """The ast of embedded text, with %-placeholders filled, else None."""
    text = _substitute(textwrap.dedent(text))
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        try:
            return ast.parse(text)
        except (SyntaxError, ValueError):
            return None


def removed_builtins(text, recipe):
    """Names of removed builtins that embedded Python source uses.

    A recipe text is cooked as Python, so any load of a removed name counts.
    Other text (the contents of a generated setup.py, for one) is checked
    only when it parses, and then only for calls, so that a bare word like
    'file' in a message is not a hit.  Names the text binds itself are fine.
    """
    tree = _parsed(text)
    if tree is None:
        return []
    bound = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            bound.update((a.asname or a.name).split('.')[0]
                         for a in node.names)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    hits = ['%s (line %d)' % (n.id, n.lineno) for n in ast.walk(tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
            and n.id in REMOVED_BUILTINS and n.id not in bound
            and (recipe or id(n) in called)]
    if recipe:
        # a recipe that writes a setup.py (r.Create(contents=...)) carries
        # Python source in its own strings
        for _lineno, inner, _r in python_candidates(tree, nested=True):
            for h in removed_builtins(inner, False):
                tagged = '%s [embedded in recipe]' % h.split()[0]
                if tagged not in hits:
                    hits.append(tagged)
    return hits


def python_candidates(tree, nested=False):
    """Yield (lineno, text, is_recipe) for every string that may be Python.

    Constants, "sep".join([...]) rebuilds and a + b rebuilds are all
    returned; removed_builtins decides whether the text parses and matters.
    """
    seen = set()
    if not nested:
        for lineno, text in candidate_strings(tree):
            seen.add(text)
            yield lineno, text, True
    for node in ast.walk(tree):
        text = None
        joined = _join_parts(node)
        if joined is not None:
            sep, elts = joined
            text = _rebuild(elts, sep)
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and len(node.value) > 3):
            text = node.value
        if text and text not in seen:
            yield node.lineno, text, False


def scan_removed_builtins(root=None):
    hits = []
    for path, source in _sources(root):
        rel = os.path.relpath(path, ROOT)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            try:
                tree = ast.parse(source, path)
            except SyntaxError:
                continue    # reported by scan()
        found = set()
        for lineno, text, recipe in python_candidates(tree):
            for h in removed_builtins(text, recipe):
                found.add('%s:%d %s' % (rel, lineno, h))
        hits.extend(sorted(found))
    return hits


def _sources(root=None):
    for dirpath, dirnames, filenames in os.walk(root or CONARY_TEST):
        dirnames.sort()
        for fn in sorted(filenames):
            if fn.endswith('.py'):
                path = os.path.join(dirpath, fn)
                with open(path, encoding='utf-8') as f:
                    yield path, f.read()


def _allowed(rel, text):
    for (arel, marker), _reason in ALLOWLIST.items():
        if arel == rel and marker in text:
            return (arel, marker)
    return None


def scan(root=None):
    """Return (failures, allowlist keys that matched, candidate count)."""
    failures = []
    used = set()
    count = 0
    for path, source in _sources(root):
        rel = os.path.relpath(path, ROOT)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                tree = ast.parse(source, path)
        except SyntaxError as e:
            # a module that does not parse hides all of its recipe strings
            failures.append('%s:%s module does not parse: %s'
                            % (rel, e.lineno, e.msg))
            continue
        for lineno, text in candidate_strings(tree):
            count += 1
            key = _allowed(rel, text)
            if key:
                used.add(key)
                continue
            res = check_recipe_text(text)
            if res is not None:
                failures.append('%s:%d (recipe line %d) %s'
                                % (rel, lineno, res[0], res[1]))
    return failures, used, count


def scan_fragments(root=None):
    """Return (failures, count) for bare ``r.Action(...)`` string constants."""
    failures = []
    count = 0
    for path, source in _sources(root):
        rel = os.path.relpath(path, ROOT)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            try:
                tree = ast.parse(source, path)
            except SyntaxError:
                continue    # reported by scan()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and looks_like_fragment(node.value)):
                count += 1
                res = check_recipe_text(node.value)
                if res is not None:
                    failures.append('%s:%d %s' % (rel, node.lineno, res[1]))
    return failures, count


def test_embedded_recipe_fragments_parse_on_python3():
    failures, count = scan_fragments()
    assert count > 20, 'scan found only %d fragments' % count
    assert failures == [], '\n' + '\n'.join(failures)


def test_fragment_scan_finds_a_planted_octal(tmp_path):
    (tmp_path / 'planted.py').write_text(
        "x = build('foo', \"r.Create('/bin/new', mode = 07555)\")\n"
        "y = build('foo', \"r.Create('/bin/new', mode = 0o755)\")\n"
        "z = build('foo', 'not r.Create(1)')\n")
    failures, count = scan_fragments(str(tmp_path))
    assert count == 2
    assert len(failures) == 1 and failures[0].startswith(
        os.path.relpath(str(tmp_path / 'planted.py'), ROOT))


def test_embedded_recipes_parse_on_python3():
    failures, _used, count = scan()
    assert count > 900, 'scan found only %d candidate strings' % count
    assert failures == [], '\n' + '\n'.join(failures)


def test_allowlist_entries_still_match():
    _failures, used, _count = scan()
    assert used == set(ALLOWLIST), set(ALLOWLIST) - used


# -- helper unit tests -------------------------------------------------------

RECIPE = '''
class Foo(PackageRecipe):
    name = 'foo'
    version = '1'
    def setup(r):
%s
'''


@pytest.mark.parametrize('body,ok', [
    ("        r.Create('/a', mode=0755)", False),
    ("        r.Create('/a', mode=0o755)", True),
    ("        print 'x'", False),
    ("        x = `1`", False),
    ("        r.Create('/a', mode=0)", True),
    ("        r.Create('/foo/%d' % 1)", True),
])
def test_check_recipe_text(body, ok):
    res = check_recipe_text(RECIPE % body)
    assert (res is None) == ok, res


@pytest.mark.parametrize('handler, ok', [
    ('except TypeError, err:', False),
    ('except (TypeError, ValueError):', True),
    ('except (TypeError, ValueError) as err:', True),
    ('except TypeError as err:', True),
    ('except TypeError:', True),
    ('except TypeError, ValueError:', False),
])
def test_py2_except_comma_is_rejected(handler, ok):
    body = ("        try:\n            r.Create('/a')\n"
            "        %s\n            pass" % handler)
    res = check_recipe_text(RECIPE % body)
    assert (res is None) == ok, res


def test_octal_failure_is_located():
    lineno, msg = check_recipe_text(RECIPE % "        x = 0755")
    # leading newline of RECIPE is line 1; the class is line 2
    assert lineno == 6
    assert '0755' in msg


def test_template_placeholders_pass():
    for body in ("        requireLatest = %(LATEST)s",
                 "        r.addRedirect(%(redirect)s)",
                 "        x = '100%%'; y = %s"):
        assert check_recipe_text(RECIPE % body) is None, body
    assert check_recipe_text(
        'class %(classname)sRecipe(PackageRecipe):\n'
        '    def setup(r):\n        pass\n') is None


def test_template_substitution_still_checks_the_rest():
    res = check_recipe_text(RECIPE % "        x = %(v)s\n        y = 0755")
    assert res is not None and '0755' in res[1]


def test_real_percent_code_is_not_mangled():
    # raw parse succeeds, so the template fallback is never used
    assert check_recipe_text(
        RECIPE % "        for i in range(3):\n"
                 "            r.Create('/foo/%d' % i)") is None


def test_fragments_are_rebuilt():
    src = ("x = ('class Foo(PackageRecipe):\\n'\n"
           "     '    def setup(r):\\n        x = ' + body)\n"
           "y = '\\n'.join(['class Bar(PackageRecipe):',\n"
           "               '    def setup(r):', '        x = 0755'])\n")
    found = list(candidate_strings(ast.parse(src)))
    assert [ln for ln, _t in found] == [1, 3]
    assert found[0][1] == ('class Foo(PackageRecipe):\n'
                           '    def setup(r):\n        x = ' + _PLACEHOLDER)
    assert check_recipe_text(found[0][1]) is None
    assert check_recipe_text(found[1][1]) is not None


def test_syntax_warning_is_a_failure():
    res = check_recipe_text(RECIPE % "        r.Run('\\d+')")
    assert res is not None and 'escape' in res[1]
    assert check_recipe_text(RECIPE % "        r.Run(r'\\d+')") is None


def test_non_recipe_strings_are_not_candidates():
    tree = ast.parse("a = 'class Foo: pass'\nb = 'def setup(): 0755'\n")
    assert list(candidate_strings(tree)) == []


def test_unparseable_module_is_a_failure(tmp_path):
    (tmp_path / 'broken.py').write_text('def f(:\n')
    failures, _used, count = scan(str(tmp_path))
    assert count == 0
    assert len(failures) == 1 and 'module does not parse' in failures[0]


def test_embedded_python_uses_no_removed_builtins():
    hits = scan_removed_builtins()
    assert hits == [], '\n' + '\n'.join(hits)


@pytest.mark.parametrize('text, recipe, expected', [
    ('class Foo(PackageRecipe):\n    def setup(r):\n'
     '        py = file("/usr/bin/python", "rb")\n', True, ['file']),
    ('class Foo(PackageRecipe):\n    def setup(r):\n'
     '        py = open("/usr/bin/python", "rb")\n', True, []),
    ('class Foo(PackageRecipe):\n    def setup(r):\n'
     '        r.x = reduce\n', True, ['reduce']),
    ('class Foo(PackageRecipe):\n    def setup(r):\n'
     '        def file(x): pass\n        file(1)\n', True, []),
    ('class Foo(PackageRecipe):\n    def setup(r):\n'
     '        r.Create("setup.py", contents="\\n".join((\n'
     '            "file(\'%(destdir)s/x\', \'w\').close()", "")))\n',
     True, ['file']),
    ('file("%(destdir)s/setuptools", "w").close()', False, ['file']),
    ('open("%(destdir)s/setuptools", "w").close()', False, []),
    ('file', False, []),
    ('file(s) annotated', False, []),
    ('x = unicode(y)\nprint(xrange(3))', False, ['unicode', 'xrange']),
])
def test_removed_builtin_scanner_bites(text, recipe, expected):
    got = [h.split()[0] for h in removed_builtins(text, recipe)]
    assert got == expected


def test_scan_finds_a_planted_file_call_in_a_join(tmp_path):
    (tmp_path / 'planted.py').write_text(
        "contents = '\\n'.join(('import os',\n"
        "    'file(\"%(destdir)s/x\", \"w\").close()'))\n")
    hits = scan_removed_builtins(str(tmp_path))
    assert hits and all('file' in h for h in hits)


# -- tab-indented pieces ------------------------------------------------------
#
# Python 2 read a tab as indentation up to column 8, so a piece such as
# '\n\tif x: pass' appended to a space-indented recipe loaded.  Python 3 raises
# TabError.  The scan above cannot see those pieces (the base is not
# constant), so look for them directly.

# A piece whose first code line is tab-indented and is a statement of the
# recipe language.  Tabs inside continuation lines or in text that is
# compared against output are not recipe indentation.
_TAB_CODE = re.compile(
    r'^\n*\t+(?:if|for|while|def|class|else|elif|try|except|with|import|'
    r'from|return|pass|raise|r\.|self\.)\b')


def tab_indented_code(text):
    return bool(_TAB_CODE.search(text))


def scan_tab_indented(root=None):
    hits = []
    for path, source in _sources(root):
        rel = os.path.relpath(path, ROOT)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                tree = ast.parse(source, path)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and tab_indented_code(node.value)):
                hits.append('%s:%d %r' % (rel, node.lineno,
                                          node.value[:50]))
    return hits


def test_no_tab_indented_recipe_pieces():
    hits = scan_tab_indented()
    assert hits == [], '\n' + '\n'.join(hits)


@pytest.mark.parametrize('text, expected', [
    ('\n\tif Use.builddocs: pass', True),
    ('\tr.addSource("foo")\n', True),
    ('\n\n\tself.x = 1\n', True),
    ('\t# a comment\n', False),
    ('\n        if Use.builddocs: pass', False),
    ('col1\tcol2\n', False),
    ('\tprotocol\t= tcp', False),
    ('        self.replace("a",\n\t\t   allow=1)', False),
    ('r.5:\n\t   erased: x\n', False),
])
def test_tab_scanner(text, expected):
    assert tab_indented_code(text) == expected


def test_tab_scan_finds_a_planted_tab(tmp_path):
    (tmp_path / 'planted.py').write_text(
        "x = base + '\\n\\tif Use.builddocs: pass'\n")
    assert len(scan_tab_indented(str(tmp_path))) == 1
