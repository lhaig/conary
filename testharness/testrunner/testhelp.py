"""TestCase base class and helpers used by conary_test.

Helper semantics were inferred from the call sites in conary_test and from
conary_test/testhelptest.py.  assertContent is deliberately absent: it comes
from webunit's WebTestCase (webtest.py), and webtest skips without webunit.
"""
import inspect
import io
import os
import socket
import sys
import tempfile
import unittest

from testrunner.testcase import (  # noqa: F401  (re-exports)
    LogFilter, SkipTestException, TestCaseWithWorkDir, safe_repr)
from testutils import mock as testutils_mock


def context(*names):
    """Tag a test function with contexts (func._contexts, read by
    conary_test/__init__.py).  Mutates and returns the same function."""
    def deco(func):
        if not hasattr(func, '_contexts'):
            func._contexts = []
        func._contexts.extend(names)
        return func
    return deco


def getTempDir(prefix):
    """Fresh temporary directory (rephelp.py:196)."""
    return tempfile.mkdtemp(prefix=prefix)


def findPorts(num=1):
    """Return a list of `num` distinct free TCP ports on 127.0.0.1.  All
    sockets are held until the last one is bound so ports differ."""
    socks = []
    try:
        for _ in range(num):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            socks.append(s)
            s.bind(('127.0.0.1', 0))
        return [s.getsockname()[1] for s in socks]
    finally:
        for s in socks:
            s.close()


def _collapseCarriageReturns(text):
    """Apply progress-line overwrite semantics to captured output.

    cvc prints 'Running policy: X\\r' as a progress indicator, each one
    overwriting the last on a terminal. Captured raw they glue onto the next
    real line. Within each '\\n'-terminated line only the text after the last
    bare '\\r' is kept; a '\\r' that is part of '\\r\\n' stays. A segment at
    the end of the text that is only a '\\r'-terminated overwrite is dropped.

    This is not literal terminal behaviour (a terminal leaves the tail of a
    longer earlier line showing); it is what a progress line means.
    """
    out = []
    lines = text.split('\n')
    for i, line in enumerate(lines):
        # only a '\r' before a '\n' is a line ending; at EOF it overwrites
        crlf = line.endswith('\r') and i < len(lines) - 1
        body = line[:-1] if crlf else line
        body = body.rsplit('\r', 1)[-1]
        out.append(body + '\r' if crlf else body)
    return '\n'.join(out)


def _acceptsLogLevel(fn):
    """True if calling fn(logLevel=...) is accepted."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return 'logLevel' in params or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


class TestCase(unittest.TestCase):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.logFilter = LogFilter()
        self._undo = []     # LIFO stack of restore callables
        self._rootUndo = []
        self.chownLog = []
        self.chmodLog = []
        self.mknodLog = []

    @property
    def owner(self):
        """Name of the user running the tests (rPath testutils helper)."""
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name

    @property
    def group(self):
        """Name of the group running the tests (rPath testutils helper)."""
        import grp
        return grp.getgrgid(os.getgid()).gr_name

    def findUnknownIds(self, start=60000, limit=10000):
        """Return (uid, gid): the first ids at or above ``start`` that have
        no passwd/group entry.  Bounded so it cannot loop forever."""
        import grp
        import pwd

        def firstFree(lookup):
            for i in range(start, start + limit):
                try:
                    lookup(i)
                except KeyError:
                    return i
            raise RuntimeError('no unknown id in %d..%d'
                               % (start, start + limit - 1))

        return firstFree(pwd.getpwuid), firstFree(grp.getgrgid)

    def compareFileContents(self, path1, path2):
        """True if both files hold the same bytes; False otherwise
        (including when either is missing).  Must return a real bool:
        callers test the result with == False."""
        try:
            with open(path1, 'rb') as f1, open(path2, 'rb') as f2:
                return f1.read() == f2.read()
        except OSError:
            return False

    def compareFileModes(self, path1, path2):
        """True if both paths have the same lstat mode (type and
        permissions); False otherwise, including when either is missing."""
        try:
            return os.lstat(path1).st_mode == os.lstat(path2).st_mode
        except OSError:
            return False

    def _callTestMethod(self, method):
        """Run the test method; a process forked inside it never returns.

        cook.cookCommand forks and the child leaves the test method by
        sys.exit or an exception.  unittest would record that as a failure and
        run tearDown and every later test in the child, which then deletes
        the shared harness.  The child _exits with the status the parent's
        waitpid expects instead."""
        pid = os.getpid()
        code = 0
        try:
            super()._callTestMethod(method)
        except BaseException as e:
            if os.getpid() == pid:
                raise
            if isinstance(e, SystemExit):
                code = e.code if isinstance(e.code, int) else 1
            else:
                code = 1
        if os.getpid() != pid:
            for f in (sys.stdout, sys.stderr):
                try:
                    f.flush()
                except Exception:   # closed or redirected stream
                    pass
            os._exit(code)

    def assertRaises(self, excClass, *args, **kw):
        """unittest's assertRaises, except that the callable form returns
        the exception instance (callers inspect args and attributes).  The
        context-manager form, with its msg= option, is unchanged."""
        if not args:
            return super().assertRaises(excClass, **kw)
        func, args = args[0], args[1:]
        try:
            func(*args, **kw)
        except excClass as e:
            # The traceback would tie this frame and the raising frames
            # (and their open files) into a cycle only the cyclic GC frees.
            e.__traceback__ = None
            return e
        if isinstance(excClass, tuple):
            name = ', '.join(c.__name__ for c in excClass)
        else:
            name = excClass.__name__
        self.fail('%s not raised' % name)

    def tearDown(self):
        self.logFilter.remove()
        self.unmock()
        # Also undo testutils.mock.mock() patches: a separate stack, and some
        # tests never call unmockAll (updatecmdtest) or only on success
        # (rpmtest).
        testutils_mock.unmockAll()
        self.realRoot()

    # -- mocking --------------------------------------------------------

    def mock(self, obj, name, value):
        """Replace obj.name with value until unmock()/tearDown, restoring in
        LIFO order.  The raw __dict__ entry is saved, so an attribute that
        was only inherited (or missing) is deleted again rather than pinned
        on obj.  A staticmethod/classmethod stays one (testhelptest.py)."""
        self._undo.append(testutils_mock.patch(obj, name, value))

    def unmock(self):
        """Undo every mock() in reverse order."""
        while self._undo:
            testutils_mock.restore(self._undo.pop())

    # -- output capture -------------------------------------------------

    def captureOutput(self, fn, *args, **kw):
        """Call fn(*args, **kw); return (result, stdout text).  Captures fd 1 and 2
        (C code, subprocesses), sys.stderr, the conary log handler and sys.stdout (print under pytest, where
        sys.stdout is not fd 1).  Seen as `rc, s = self.captureOutput(...)`
        (rephelp.py:778).

        _returnException=True returns the exception fn raised as the result
        instead of raising it (openpgptest.py, buildtest/sourcetest.py);
        logLevel=N is handed to fn when fn takes a logLevel argument
        (buildRecipe, commit), else it sets the conary log verbosity for
        the call.
        _printOnError=True (rephelp.cookObject, derivedtest.py:115) writes
        the captured text to the real stdout when fn raises, before the
        exception propagates; with _returnException=True the error is a
        value, not a failure, so nothing is echoed.
        _removeBokenPipeErrors=True (tagtest.py:460, upstream's spelling)
        drops captured lines that report EPIPE ('Broken pipe' /
        '[Errno 32]'); every other line is kept unchanged.
        The other three are consumed here and not passed to fn."""
        from conary.lib import log
        returnException = kw.pop('_returnException', False)
        printOnError = kw.pop('_printOnError', False)
        removeBrokenPipe = kw.pop('_removeBokenPipeErrors', False)
        logLevel = kw.pop('logLevel', None)
        if logLevel is not None and _acceptsLogLevel(fn):
            # buildRecipe, commit and friends take logLevel themselves and
            # set the verbosity inside the call, overriding any level set
            # here, so the caller's logLevel must reach them
            kw['logLevel'] = logLevel
            logLevel = None
        pending = None
        oldLevel = log.getVerbosity()
        sys.stdout.flush()
        sys.stderr.flush()
        saved_stdout = sys.stdout
        saved_stderr = sys.stderr
        saved_stream = log.hdlr.stream
        saved_fd = os.dup(1)
        saved_fd2 = os.dup(2)
        with tempfile.TemporaryFile() as tmp:
            os.dup2(tmp.fileno(), 1)
            os.dup2(tmp.fileno(), 2)
            sys.stdout = io.TextIOWrapper(
                io.FileIO(os.dup(1), 'w'), encoding='utf-8',
                errors='replace', write_through=True)
            # stdout, stderr and the conary log handler share one stream so
            # their output interleaves in order.  The handler took
            # sys.stderr at import time, so it is pointed here explicitly.
            sys.stderr = sys.stdout
            log.hdlr.setStream(sys.stdout)
            try:
                try:
                    # set inside the try so the finally always restores it
                    if logLevel is not None:
                        log.setVerbosity(logLevel)
                    result = fn(*args, **kw)
                except Exception as err:
                    if not returnException:
                        pending = err
                    else:
                        result = err
            finally:
                log.setVerbosity(oldLevel)
                try:
                    sys.stdout.flush()
                    log.hdlr.setStream(saved_stream)
                    sys.stdout.close()
                finally:
                    log.hdlr.stream = saved_stream
                    sys.stdout = saved_stdout
                    sys.stderr = saved_stderr
                    os.dup2(saved_fd, 1)
                    os.close(saved_fd)
                    os.dup2(saved_fd2, 2)
                    os.close(saved_fd2)
            tmp.seek(0)
            text = tmp.read().decode('utf-8', 'replace')
        text = _collapseCarriageReturns(text)
        if removeBrokenPipe:
            text = ''.join(
                line for line in text.splitlines(True)
                if 'Broken pipe' not in line and '[Errno 32]' not in line)
        if pending is not None:
            if printOnError:
                saved_stdout.write(text)
                saved_stdout.flush()
            raise pending
        return result, text

    def discardOutput(self, fn, *args, **kw):
        """captureOutput, returning only fn's result."""
        return self.captureOutput(fn, *args, **kw)[0]

    # -- files ----------------------------------------------------------

    def writeFile(self, path, contents, mode=None):
        """Write str (text) or bytes to path, creating parent directories;
        optionally chmod (verifytest.py:37, updatetest.py:320)."""
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        if isinstance(contents, str):
            with open(path, 'w') as f:
                f.write(contents)
        else:
            with open(path, 'wb') as f:
                f.write(contents)
        if mode is not None:
            os.chmod(path, mode)

    # FOLLOW-UP: assertContent is not provided.  It comes from webunit's
    # WebTestCase (webtest.py:22), which webtest skips without; revisit when
    # webtest is enabled.

    # -- log checking ---------------------------------------------------

    def logCheck(self, fn, args, logList, kwargs=None, regExp=False):
        """Call fn(*args, **kwargs) with log capture and compare the log to
        logList (str or list; regexes if regExp).  Returns fn's result
        (updatetest.py:1735, sourcetest.py:405, lookasidetest.py:172)."""
        self.logFilter.add()
        try:
            result = fn(*args, **(kwargs or {}))
        finally:
            self.logFilter.remove()
        if regExp:
            self.logFilter.regexpCompare(logList)
        else:
            self.logFilter.compare(logList)
        return result

    def logCheck2(self, logList, fn, *args, **kw):
        """logCheck with the call spelled naturally; verbosity= (log level
        set for the call) and regExp= are consumed, the rest goes to fn
        (shadowtest.py:673, sourcetest.py:978, clonetest.py:670)."""
        from conary.lib import log
        verbosity = kw.pop('verbosity', None)
        regExp = kw.pop('regExp', False)
        old = log.getVerbosity()
        if verbosity is not None:
            log.setVerbosity(verbosity)
        try:
            return self.logCheck(fn, args, logList, kw, regExp=regExp)
        finally:
            log.setVerbosity(old)

    # -- fake root ------------------------------------------------------

    def mimicRoot(self):
        """Pretend to be root (filestest.py:270-315): getuid/geteuid return
        0; chown/lchown/mknod are logged to chownLog/mknodLog and not run;
        chmod is logged to chmodLog and still run; chmod and utime of a
        path that the fake mknod 'created' are tolerated."""
        if self._rootUndo:
            return
        self.chownLog = []
        self.chmodLog = []
        self.mknodLog = []
        real_chmod = os.chmod
        real_utime = os.utime

        def tolerant(real, path, *a, **kw):
            # mknod is faked, so a node created through it never exists;
            # tolerate only that case, every other missing path raises.
            try:
                return real(path, *a, **kw)
            except FileNotFoundError:
                if not any(path == m[0] for m in self.mknodLog):
                    raise

        def chmod(path, mode, *a, **kw):
            self.chmodLog.append((path, mode))
            return tolerant(real_chmod, path, mode, *a, **kw)

        def utime(path, *a, **kw):
            return tolerant(real_utime, path, *a, **kw)

        patches = {
            'getuid': lambda: 0,
            'geteuid': lambda: 0,
            'chown': lambda path, uid, gid, *a, **kw:
                self.chownLog.append((path, uid, gid)),
            'lchown': lambda path, uid, gid:
                self.chownLog.append((path, uid, gid)),
            'mknod': lambda path, mode=0o600, device=0, *a, **kw:
                self.mknodLog.append((path, mode, device)),
            'chmod': chmod,
            'utime': utime,
        }
        for name, value in patches.items():
            self._rootUndo.append((name, getattr(os, name)))
            setattr(os, name, value)

    def fakeChroot(self):
        """Fake chroot() and exec into the chroot (opt-in, call after
        mimicRoot()).  The Py2 rPath harness did this for the trove-script
        tests: their scripts use host-absolute paths and host tools, and
        the roots are empty, so a real chroot would leave no /bin/sh.
        os.chroot records the target ('.' and '/' reset it); os.execve and
        os.execl run the real call with the recorded root prefixed.
        Undone by realRoot()."""
        self._fakeChrootRoot = ''
        real_execve = os.execve

        def chroot(path):
            path = os.fsdecode(path)
            self._fakeChrootRoot = '' if path in ('.', '/') \
                else path.rstrip('/')

        def inRoot(path):
            return self._fakeChrootRoot + os.fsdecode(path)

        def execve(path, args, env):
            return real_execve(inRoot(path), args, env)

        def execl(path, *args):
            return real_execve(inRoot(path), list(args), os.environ)

        for name, value in (('chroot', chroot), ('execve', execve),
                            ('execl', execl)):
            self._rootUndo.append((name, getattr(os, name)))
            setattr(os, name, value)

    def realRoot(self):
        """Undo mimicRoot() and fakeChroot(); harmless if neither."""
        while self._rootUndo:
            name, original = self._rootUndo.pop()
            setattr(os, name, original)
__all__ = ["LogFilter", "SkipTestException", "TestCaseWithWorkDir", "safe_repr", "TestCase", "context", "findPorts", "getTempDir"]
