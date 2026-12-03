"""Shared pieces of the harness: SkipTestException, LogFilter,
TestCaseWithWorkDir and safe_repr."""
import difflib
import re
import shutil
import tempfile
import unittest

from testutils import mock as testutils_mock


class SkipTestException(unittest.SkipTest):
    """Raise in setUp or a test body to skip; pytest and unittest both
    report it as a skip.  testhelp and runner re-export this one class."""


def safe_repr(obj, short=False, maxlen=80):
    """repr() that never raises and truncates long results."""
    try:
        result = repr(obj)
    except Exception:
        result = object.__repr__(obj)
    if short and len(result) > maxlen:
        return result[:maxlen] + ' [truncated]...'
    if len(result) > 500:
        return result[:500] + ' [truncated]...'
    return result


class LogFilter:
    """Capture conary log messages instead of printing them.

    Contract, inferred from the call sites in conary_test (grep counts:
    add 222, remove 131, compare 116, records 96, ignore 21, clear 20,
    regexpCompare 6, compareWithOrder 0) and from git history:

    * records holds record.getMessage() as conary.lib.log writes it
      ('warning: msg', 'error: msg', '+ msg'); debug and info records are
      captured, not stripped.
    * add() only installs the filter.  It does NOT reset records, so they
      accumulate over add/remove cycles until compare() or clear().  The
      original ConfigTest3 (packagepolicytest.py, before e42b841f0) read
      records[0] after one build and compared both builds' messages
      together after a second add().  (LocalLogFilter in packagepolicytest.py
      clears in add() on purpose; it is a variant, not the contract.)
    * compare() and regexpCompare() reset records when they succeed
      (cooktest.py MultipleMainPackageTest.testPrep: one add(), then
      compare, cook, compare).  A failed compare leaves records intact.
    * Matching is unordered: each expected entry consumes one matching
      record (multiset), and the counts must be equal unless allowMissing,
      in which case extra records are allowed
      (destdirpolicytest.py:390, shadowtest.py:596).  Nothing in conary_test
      relies on order (compareWithOrder has no call sites).
    * A str is ONE record, newlines included (callbackstest.py:93,
      deptest.py:772).  regexpCompare entries must match the whole record,
      with re.S so '.' also matches the newlines of a multi-line record;
      it takes the same allowMissing flag as compare().  Expected entries
      are matched first-fit in the order given, so with overlapping
      regexps list the more specific pattern first.
    * ignore() patterns (re.match) are applied when a message is logged, so
      ignored messages never reach records.  They survive add() (callers
      ignore() before add(): destdirpolicytest.py:214, packagepolicytest.py
      :380) and are dropped by clear(), which also empties records and
      removes the filter.
    * Implemented as a logging Filter on the 'conary' logger that returns
      False, so nothing reaches the console handler while active.
    """

    def __init__(self):
        self.records = []
        self.ignored = []
        self._active = False

    def _logger(self):
        from conary.lib import log
        return log.logger

    def filter(self, record):
        msg = record.getMessage()
        if not any(i.match(msg) for i in self.ignored):
            self.records.append(msg)
        return False

    def add(self):
        if not self._active:
            self._logger().addFilter(self)
            self._active = True

    def remove(self):
        if self._active:
            self._logger().removeFilter(self)
            self._active = False

    def clear(self):
        self.records = []
        self.ignored = []
        self.remove()

    def ignore(self, regexp):
        self.ignored.append(re.compile(regexp))

    @staticmethod
    def _lines(expected):
        if isinstance(expected, str):
            return [expected] if expected else []
        return list(expected)

    def _compare(self, expected, matches, allowMissing, what):
        want = self._lines(expected)
        got = list(self.records)
        left = list(got)
        missing = []
        for w in want:
            for i, g in enumerate(left):
                if matches(w, g):
                    del left[i]
                    break
            else:
                missing.append(w)
        if missing or (left and not allowMissing):
            diff = '\n'.join(difflib.unified_diff(
                want, got, 'expected', 'logged', lineterm=''))
            raise AssertionError('%s:\n%s' % (what, diff))
        self.records = []

    def compare(self, expected, allowMissing=False):
        """Unordered multiset match of records against expected; clears
        records on success."""
        self._compare(expected, lambda w, g: w == g, allowMissing,
                      'log records differ')

    def regexpCompare(self, expected, allowMissing=False):
        """Like compare() but each expected entry is a regex that must match
        the whole record."""
        self._compare(
            expected, lambda w, g: re.match('(?:%s)\\Z' % w, g, re.S),
            allowMissing, 'log records do not match')


class TestCaseWithWorkDir(unittest.TestCase):
    """setUp creates self.workDir under mkdtemp(prefix=self.testDirName);
    tearDown removes it (proxytest.py:78, cpiostreamtest.py:26)."""
    testDirName = 'testcase-'

    def setUp(self):
        self._undo = []
        self.workDir = tempfile.mkdtemp(prefix=self.testDirName)

    def tearDown(self):
        self.unmock()
        shutil.rmtree(self.workDir, ignore_errors=True)

    def mock(self, obj, name, value):
        """Replace obj.name with value until unmock()/tearDown (same
        semantics as testhelp.TestCase.mock)."""
        self.__dict__.setdefault('_undo', []).append(
            testutils_mock.patch(obj, name, value))

    def unmock(self):
        """Undo every mock() in reverse order."""
        undo = self.__dict__.setdefault('_undo', [])
        while undo:
            testutils_mock.restore(undo.pop())
