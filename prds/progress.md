# Progress

## 2026-11-22 - norman initialized

- Cloned lhaig/conary (branch garnet, upstream 2.5.9, untouched) into this directory; created branch `py3`.
- Planned phase 1 (7 tasks) in TASKS.md. Handoff notes saved to research/handoff-2026-11-22.md.
- Measured: `PyFile_FromFile` has one call site (conary/lib/ext/file_utils.pyx:101);
  `conary/pysqlite3` is imported only by conary/dbstore/sqlite_drv.py.
- Host is macOS (arm64) with Docker 29.9; Conary is Linux-only, so all build/test runs in a Fedora container.

PATTERN: environment - Host Python is 3.15 with no lib2to3; use python3.11 inside the container for the 2to3 step only.

## 2026-11-22 - task 1.1 DONE: Fedora dev container

- Added devenv/Dockerfile (fedora:45), devenv/run (image tagged by Dockerfile hash, TTY only on a terminal,
  --user on Linux hosts), devenv/check.sh (toolchain check), devenv/README.md.
- check.sh failed on the bare host (no python3.11) and passes in the container. Bind-mount writes show as
  the macOS user, not root.
- Advisor review: MINOR. Fixed in orchestrator: the Cython version check could pass with a broken CLI
  (it ran only inside an OK message); now gated, plus a pyflakes check. Mutation-tested the Cython gate.
  Untested: the Linux --user path in devenv/run.

PATTERN: environment - Fedora 45's python3 is 3.15.2, newer than the 3.12 minimum; 3.12/3.13-only regressions will not show up here.
PATTERN: build - Make.rules computes PYVER as sys.version[0:3], which gives "3.1" on 3.15, and hardcodes /usr/bin/cython (Fedora ships cython/cython3). Fix in task 1.3.
PATTERN: environment - No 2to3-3.11 binary on Fedora; use `python3.11 -W ignore -m lib2to3`.
PATTERN: environment - Test tools such as cpio, rpm-build, xz, bzip2 and perl are not in the image yet; add them as conary_test needs them.

## 2026-11-22 - task 1.2 DONE: mechanical 2to3

- Commit "refactor: convert Python sources to Python 3 with 2to3": 364 files. Default fixers, no -x.
  Covered the 43 extensionless scripts and conary/constants.py.in by passing explicit paths.
- devenv/compile_check.sh (host-side wrapper around devenv/run) compiles 473 sources in memory:
  210 failures before, 0 after. Orchestrator re-ran it and mutation-tested it with a Py2 print file.
- Advisor review: PASS. Left: testsuite.py (root) still Py2, recipes embedded as strings in conary_test
  are Py2, 8 `xxx_todo_changeme` tuple-param placeholders from fix_tuple_params.

PATTERN: tooling - Never run 2to3 twice over the tree: it double-wraps list(list(...)) and print((...)).
PATTERN: tooling - devenv/compile_check.sh is the compile gate; it covers extensionless scripts, which compileall skips.
PATTERN: environment - The scratchpad is not mounted in the container; only the repo is at /src.
PATTERN: bytes/str - fix_unicode/fix_basestring turned unicode/basestring into str (conary/versions.py, conary/deps/deps.py, conary/trovetup.py, conary/dbstore/base_drv.py, conary/lib/logger.py): callers passing bytes now fail isinstance(x, str). The Py2 originals are in the commit before the 2to3 commit.
PATTERN: bytes/str - StringIO/cStringIO became io.StringIO in 29 lines; wherever changesets or file contents pass through, it must be io.BytesIO.
PATTERN: bytes/str - fix_types turned types.StringType into bytes in isinstance checks (e.g. conary_test/cvctest/buildtest/cookrpmcapsuletest.py).
PATTERN: iterator - fix_next renamed `def next` to `__next__` and rewrote x.next() as next(x); check classes with a non-iterator next() and C extension objects.
PATTERN: runtime-only - string module functions (string.join, string.letters), buffer(), os.getcwdu are not fixed by default fixers and fail only at runtime.

## 2026-11-22 - task 1.3 DONE (includes 1.4): C extensions on Python 3

- Commit "feat(ext): build the C and Cython extensions against Python 3". Make.rules via sysconfig, PY_SSIZE_T_CLEAN,
  tp_richcompare for streams, fopenIfExists via open(), str paths via os.fsencode, Cython .c regenerated.
- py3tests/test_extensions.py: 24 failed before, 24 pass + 1 strict xfail after. Orchestrator re-ran a clean build
  (8 .so incl. helper), pytest and compile_check (474 files, 0 failures).
- Advisor review: MINOR (behaviour change on cross-type stream compare, pre-existing LongLongStream_Hash leak,
  OpenSSL SHA1 deprecations); logged under Later in TASKS.md.

PATTERN: build - Build extensions with `devenv/run make -C conary/lib/ext` (never the whole tree while pysqlite3 is in SUBDIRS). Regenerate Cython .c with `make -C conary/lib/ext ext`. constants.py: `make -C conary constants.py`.
PATTERN: c-api - Every hand-written .c needs PY_SSIZE_T_CLEAN before <Python.h> with Py_ssize_t lengths for s#/z#, or 3.10+ raises SystemError at runtime.
PATTERN: bytes/str - C extensions (pack, dep_freeze, streams) accept only bytes; 2to3'd callers and the .py fallbacks use str. `s#`/`z#` accept str silently and hide this.
PATTERN: imports - Plain .so names work: Python 3 lists .so in EXTENSION_SUFFIXES and FileFinder prefers extensions over the .py fallback in the same directory.
PATTERN: tooling - devenv/run passes -i; redirect stdin (</dev/null) when scripting it, or a stdin-reading command hangs.

## 2026-11-22 - task 1.5 DONE: stdlib sqlite3

- Commit "feat(dbstore): replace bundled pysqlite3 with stdlib sqlite3". py3tests/test_sqlite_drv.py: all 16 failed
  before (InvalidBackend), 16 pass after; orchestrator added a compile()/execstmt() test (17) and mutation-tested it.
  Full py3tests: 41 passed, 1 xfailed. compile_check 474 files, 0 failures.
- Import fixes outside dbstore (needed to import conary.dbstore): epdb _saferepr via reprlib; StreamCollection
  __slots__ '_items' clash; cfgtypes sre_constants -> re; cfg lazy-imports repository.transport (pycrypto missing).
- Advisor review: MINOR. Edits to scripts/, conary_test/ and testsuite.py are compile-checked only.

PATTERN: sqlite - isolation_level=None plus BEGIN IMMEDIATE emulation in Cursor keeps transactional DDL; use dbh.in_transaction, sqlite3.sqlite_version_info (attribute), and timeouts in seconds (dbstore API stays in ms).
PATTERN: bytes/str - sqlite binary() rejects str and frombinary() returns bytes; str binds as TEXT. Callers passing str to binary() fail loudly.
PATTERN: py3-port - 2to3 misses implicit relative imports via __import__ and removed modules (sre_constants); expect more in 1.6.
PATTERN: environment - No `Crypto` (pycrypto) in the container; conary.repository, changeset, rpmhelper and openpgpfile cannot import until openpgpfile is ported (Crypto.PublicKey.pubkey is gone in pycryptodome).
PATTERN: testing - `pytest -W error` fails at collection on existing invalid-escape SyntaxWarnings; use -W error::ResourceWarning for leak checks.

## 2026-11-23 - task 1.6 DONE: OpenPGP on pycryptodomex

- Decision (user, 2026-11-23): pycryptodomex, not cryptography. Task renumbering: crypto port is 1.6, imports 1.7, --version 1.8.
- Commit "feat(openpgp): port OpenPGP code from pycrypto to pycryptodomex". py3tests/test_openpgp.py: 65 tests
  (collection failed before: no module Crypto). Full py3tests 106 passed, 1 xfailed; compile_check 0 failures; check.sh passes.
- Advisor review: MINOR. Orchestrator narrowed a pytest.raises(Exception) negative test; it was hiding an AttributeError
  when an RSA signature was checked against a DSA key. Added a key-type guard in verifySignature, mutation-tested.

PATTERN: testing - Never use pytest.raises(Exception) for negative checks in the port; it hides TypeError/AttributeError from porting bugs (it hid one in 1.6).
PATTERN: generators - 2to3's next(x) inside a generator turns StopIteration into RuntimeError (PEP 479); use a None-returning helper.
PATTERN: crypto - pycryptodomex has no raw RSA/DSA; use pow() on ints and skip RSA/DSA.construct. Any len(hex(n)) arithmetic relied on Python 2's L suffix.
PATTERN: bytes/str - io.BytesIO.truncate(n) does not move the position (Py2 StringIO did); util.ExtendedStringIO restores the old behaviour.
PATTERN: testing - Legacy test constants in conary_test can be read with ast.literal_eval without importing testrunner; Py2 str literals -> .encode('latin-1').

## 2026-11-23 - task 1.7 DONE: every module imports

- Commit "feat: make every conary module import on Python 3". py3tests/test_imports.py (one subprocess per module):
  134 failed before, 0 after; 4 allow-listed modules assert the exact missing package (pgsql, kid).
- Decision: dependency names, flags, flavors and frozen deps are str in Python and in dep_freeze.c; bytes only on the wire.
- Advisor review: MINOR. Orchestrator fixed the hidden cgi dependency in repository/transport.py (cgi left the stdlib in
  3.13; webob installs a third-party cgi.py that masked it) with an email.message helper matching cgi.parse_header on
  five cases, plus a test that blocks cgi and imports transport (fails on the old code).
- Gates: 364 passed; compile_check 475 files, 0 failures; check.sh passes.

PATTERN: build - conary/lib/elf.so is built by `devenv/run make -C conary/lib elf.so`, separate from conary/lib/ext.
PATTERN: py3-port - Class-body comprehensions cannot see class variables in Python 3; use a plain loop.
PATTERN: py3-port - imp.load_module/load_source -> util.loadSourceModule(name, path).
PATTERN: testing - Import tests need one subprocess per module; in-process ordering hides failures.
PATTERN: container - Third-party packages can reinstate removed stdlib modules (webob brings cgi.py); test critical imports with the module blocked via sys.meta_path.
PATTERN: bytes/str - Dependency/flavor strings are text everywhere above the wire; dep_freeze.c rejects bytes.

## 2026-11-23 - task 1.8 DONE: conary --version with clean stderr; phase 1 complete

- Commit "fix: remove Python 3 SyntaxWarnings so the CLI runs with clean stderr": 92 warnings (81 escapes, 11 is-literal).
  py3tests/test_cli.py and test_syntax_warnings.py; full py3tests 369 passed; compile_check 0 failures.
- Orchestrator verified: conary/cvc --version rc 0 and 0 bytes stderr; a full AST comparison of the 38 changed files shows only
  the 9 is-literal files changed AST, so the escape rewrite kept every string value.
- Deviation logged: bare --help exits 1 by upstream design (mainhandler.usage rc=1); tests assert 1.
- Phase 1 collapsed into TASKS-archive.md.

PATTERN: verification - After a mechanical literal rewrite, compare ast.dump of HEAD vs working tree per file; only files with intended semantic edits may differ.
PATTERN: testing - conary/constants.py defines lowercase `version`.

## 2026-11-26 - task 2.1 DONE: testrunner harness rebuilt

- Phase 2 planned (commit b74d4a5c6). The SAS harness (testrunner, testutils) is not in any branch or tag of the fork or of
  sassoftware/conary, nor on GitHub or PyPI, so it is rebuilt in testharness/ from what conary_test uses.
- testharness/testrunner/{testhelp,testcase,decorators,runner,suite}.py. SkipTestException subclasses unittest.SkipTest and
  is one class in every module. context() appends to func._contexts. mock() saves the raw __dict__ entry, delattrs inherited
  attributes and keeps staticmethod/classmethod wrapping. captureOutput captures at fd 1 and sys.stdout. mimicRoot logs
  chown to self.chownLog and executes chmod while logging it to self.chmodLog.
- Advisor plan: REVISE. It added self.logFilter/testcase.LogFilter (34 files, about 600 calls) and TestCaseWithWorkDir, dropped
  assertContent (webunit's WebTestCase; webtest.py skips without webunit), and required descriptor-aware mock.
- Review: REJECT, then MINOR after one fix round. Fixed: ignore() before add(), a str expected value is one record, and
  compare(allowMissing=True). Orchestrator tightened the testhelptest subprocess check to assert returncode and the exact
  summary line.
- MINOR notes (not fixed): the resolve scan does not follow `testrunner.x.attr` after a plain `import testrunner.x` (no such
  imports today); compile_check.sh roots do not include testharness/ (py3tests imports cover it).
- Gates: py3tests 410 passed (41 new); compile_check 475 files, 0 failures; pyflakes clean on the new files.

PATTERN: testing - Harness semantics must be checked against real call-site order (ignore() before add(), multi-line single log records, allowMissing=), not just self-consistent unit tests.
PATTERN: testing - Subprocess pytest runs must assert returncode as well as the summary text.
PATTERN: tooling - devenv/compile_check.sh runs on the host (it needs shasum, which the container lacks).
PATTERN: harness - conary_test/__init__.py imports testrunner itself, so running any conary_test module needs testharness/ on PYTHONPATH before collection.

## 2026-11-26 - task 2.2 DONE: testutils.mock

- testharness/testutils/mock.py: MockObject, MockInstance, MockParams, mock, mockMethod, mockClass, unmockAll. The ast scan
  of `<expr>._mock.<attr>` found the real API: set, assertCalled (consumes the matched call; updatecmdtest 1071/1082),
  setDefaultReturn, setReturn, appendReturn (FIFO), enableMethod, assertNotCalled, raiseErrorOnAccess. The default return
  is one stable child MockObject. mockClass builds a real subclass whose __new__ returns a MockInstance, because packagepolicy
  isinstance-checks a patched magic.jar.
- The 2.1 save/restore logic moved into testutils.mock (patch/restore) and is shared by TestCase.mock. TestCase.tearDown
  also calls mock.unmockAll(), since rpmtest and updatecmdtest leak patches on failure paths. mock.py never imports testrunner.
- Ran as a parallel batch with 2.3 in worktrees. Advisor plan PROCEED; review MINOR.
- MINOR notes: test_testutils_mock.py has its own conary_test source walker, duplicating test_testharness_resolve._sources;
  MockInstance mocks properties unless enabled (SystemModelFile.contents would be a MockObject), deliberate and tested.
- Gates: py3tests 443 passed; compile_check 475 files, 0 failures; pyflakes clean.

PATTERN: environment - Workflow worktrees are cut from garnet, not py3: reset the scratch branch to py3 first and copy the gitignored build outputs (conary/constants.py, conary/**/*.so) from the main checkout. Tell workers this up front.
PATTERN: testing - Scan `<expr>._mock.<attr>` with ast to find the harness API a module-attribute scan cannot see; assert known names are found so the scan cannot pass vacuously.
PATTERN: harness - testutils.mock must not import testrunner; testrunner.testhelp imports testutils.mock.

## 2026-11-26 - task 2.3 DONE: rest of testutils

- testharness/testutils/: sock_utils.tryConnect(host, port, count=100, interval=0.1) retries create_connection and raises
  ConnectionRefusedError; os_utils.effectiveUser/effectiveGroup are strings (rephelp formats them into the squid config);
  base_server.BaseServer; sqlharness.start() and servers/ (SkippedServer base for Nginx, Gunicorn, Uwsgi, Memcache) raise
  SkipTestException on start/getUrl/getHostPort.
- Advisor plan PROCEED; review MINOR. Orchestrator follow-ups: SkippedServer.errorLog is os.devnull (None crashed
  ConaryServer.checkForTracebacks with TypeError), the resolve test now covers testutils.mock, the fd-count helper falls back
  to /dev/fd off Linux, and a task number was dropped from a comment in test_testutils_mock.py.
- Applied after 2.2 from a worktree patch, excluding the shared empty testutils/__init__.py.
- Gates: py3tests 468 passed; compile_check 475 files, 0 failures; pyflakes clean.
- For 2.7: sqlharness.start() skipping means every repository-backed and dbstore test skips (rephelp.openRepository,
  DBStoreTestBase.setUp). A SQLite-only sqlharness is likely the biggest unlock in Phase 3.

PATTERN: harness - Stand-ins that skip must still satisfy the teardown paths that touch them (errorLog is opened by checkForTracebacks); grep the callers of every attribute a stand-in sets.

## 2026-11-26 - task 2.4 DONE: pytest runner for conary_test

- Repo-root pytest.ini: `pythonpath = . testharness`, `python_files = test_*.py *test.py`, and markers for each CONTEXTS name.
  conary_test/conftest.py pops the proxy env vars, warns on old sqlite, loads _norpmlock.so through norpmlock.open, and maps
  `_contexts` on the function and class to markers, registered dynamically.
- Collection: 112 module errors -> 0, and 2810 tests collect. Causes: rephelp `import new` (111 modules; new.instancemethod
  became setattr); M2Crypto and conary.server.server.SecureHTTPServer imported unguarded (M2Crypto has no Fedora 45 /
  Python 3.15 package, so both are guarded and HTTPServerController skips SSL); a genuine conary bug in versions.py, where
  ThawVersion/VersionFromString encoded str to bytes (a 2to3 unicode->str inversion), which broke every str version parse.
- C: conary_test/pycompat.h was missing the `&` on PyModule_Create; norpmlockmodule.c needed PY_SSIZE_T_CLEAN. The Makefile
  builds norpmlock.so (Python 3 cannot import `<name>module.so`) and no longer links libpython.
- testsuite.py is now a thin `pytest conary_test` wrapper anchored to its own directory. The setupPaths logic lives in
  conary_test/conftest.py.
- Review MINOR. Orchestrator added the rpm/installed_conarydb wrapper marker test and anchored the wrapper path.
  Not fixed: the synthetic marker test writes a temporary file into conary_test/ (removed in finally); transporttest SSL
  tests fail rather than skip without M2Crypto (for 2.7 triage).
- For 2.6, other encode-str spots to review: trovetup.py:284, lib/pydeps.py:207, dbstore/psycopg2_drv.py:391,
  dbstore/base_drv.py:113, lib/openpgpkey.py:119, lib/openpgpfile.py:272, lib/http/request.py:204, lib/util.py:1753.
- Gates: py3tests 477 passed; collect-only 2810, 0 errors; compile_check 476 files, 0 failures; pyflakes clean on new files.

PATTERN: harness - pytest.ini `pythonpath` is the only reliable place for sys.path; conary_test/conftest.py is imported after conary_test/__init__.py already needs testrunner.
PATTERN: py3-port - 2to3 left `isinstance(x, str): x.encode(...)` inversions (from unicode); they break str callers. Check each hit.
PATTERN: c-api - Python 3 cannot import `<name>module.so`; build `<name>.so`, and extension modules must not link libpython.
PATTERN: environment - M2Crypto has no Fedora 45 / Python 3.15 package; SSL test paths skip or fail.
PATTERN: build - Build conary_test C extensions explicitly with `make -C conary_test`, never from a conftest.
PATTERN: testing - Re-measure any count an advisor gives before asserting it (acltest has 9 entitlements tests, not 4).

## 2026-11-26 - task 2.6 DONE: bytes/str at the C boundary

- Ran as a parallel batch with 2.5 in worktrees and was applied first. Advisor plan REVISE; review MINOR.
- Rule (conary/streams.py docstring plus comment blocks in pack.c, streams_set.c, streams_string.c, streams_numeric.c):
  frozen/wire data is bytes, so freeze()/diff() return bytes and thaw()/twm()/StreamSet() take bytes via y# only. StreamSet
  tag names are interned str. pack formats are str and S/D data is bytes. StringStream holds bytes (str is UTF-8 encoded on
  set). The Sha1/Md5/Sha256 streams are bytes only. Deps/flavor streams keep text freeze() (1.7). Version and strings
  streams hold str and freeze to UTF-8.
- Extra fixes: StreamSet equality called member.__eq__(other, skipSet), which raises TypeError on compiled streams (now
  rich compare); Md5Stream.set called StringStream.set without self; StreamCollection dropped sys.intern on bytes and its
  hasattr('__cmp__') check.
- MINOR notes: OptionalFlavorStream.diff() still returns str when both sides have flavors (the C bridge encodes it); the
  memberEq TypeError fallback could swallow a real TypeError; StringsStream.thaw(str) raises AttributeError.
- Ripple for 2.7/Phase 3: StringStream values (trove names, owner/group, changelog fields) are now bytes and need decoding
  at the trove.py/files.py layer. conary_test/streamstest.py went from 17 failed/6 passed to 18 failed/5 passed; its tests
  use str literals.

PATTERN: c-api - Compiled streams' __eq__ is the tp_richcompare slot wrapper (one argument); compare via PyObject_RichCompare from C.
PATTERN: c-api - There is no bytes-only 'z#'; use 'O' plus a None-or-bytes check so str is rejected.
PATTERN: py3-port - sys.intern() rejects bytes; do not intern wire data.

## 2026-11-26 - task 2.5 DONE: undefined Python 2 names

- conary/lib/compat.py gains cmp (None sorts first) and CmpMixin (__lt__/__le__/__gt__/__ge__ from __cmp__, NotImplemented
  passed through, __slots__ = ()). It is used by SerialNumber, Revision, VersionSequence, the deps classes, 10 trove.py classes,
  _ValueStream and sqllib.DBversion. DBversion gets __eq__.
- Sorts: single-field sorts use key=. Multi-key, None-safe and public comparator APIs use cmp_to_key. graph.NodeData.sort,
  NodeDataByHash.sort and sortSubset raised TypeError even with no comparator, so every graph walk was broken.
  local/update.py cmpLine and cmds/queryrep.py were also missed by pyflakes. cache._shrink had a float slice.
- file() became open(), mode checked against the Py2 original and the consumer. Binary: magic, javadeps, capsulepolicy,
  source (RPM/signatures), packagepolicy _markConfig, checkin, netserver pickle, logger syncFile. xmlrpclib became
  xmlrpc.client. 22 xxx_todo_changeme placeholders renamed.
- Review MINOR. Not fixed: magic.py and javadeps.py now read bytes but compare against str signatures, so file-type
  detection silently finds nothing (before, it raised NameError). Orchestrator replaced the test that pinned that behaviour
  with 3 strict xfails (gzip, script, java class magic). compat.cmp does not order None nested inside tuples. The trove
  classes' __cmp__ was tested on stand-ins (real instances could not be built before 2.6).
- versionstest went from 3 failed to 1 failed (that test uses builtin cmp itself).
- Gates after both: py3tests 651 passed, 3 xfailed; collect-only 2810, 0 errors; pyflakes 0 file/cmp/xmlrpclib;
  compile_check 476 files, 0 failures.

PATTERN: py3-port - Fixing cmp inside __cmp__ silences pyflakes but Python 3 never calls __cmp__; the class needs CmpMixin, plus __eq__ where it has none.
PATTERN: py3-port - Positional comparators (sorted(x, f), x.sort(f)) are invisible to pyflakes; find them with an AST scan.
PATTERN: bytes/str - Switching a reader to 'rb' without converting its literal comparisons to bytes turns a loud failure into silent wrong results; convert both together or add a strict xfail.
PATTERN: py3-port - Removing the builtin `file` name surfaced real Py2 bugs (display.getBuildLog returned the file type).

## 2026-11-26 - task 2.7 DONE: conary_test baseline and Phase 3 triage plan

- prds/research/conary_test-baseline.md. On Apple silicon the container is aarch64 and conary/build/use.py has no aarch64
  arch: 2303 of 2481 failures in the native run. The baseline (Run B) was made on linux/amd64 in a throwaway copy of the tree
  (no .git, so env.txt has no HEAD); it can only be reproduced with committed tooling once Phase 3 task 2 adds a platform switch.
- Run B: 2810 collected; 242 pass, 821 fail, 1653 skip, 0 xfail, 94 not run (91 requireChroot segfaults, 3 filestest leaving a
  deleted cwd), 1 timeout. 81 minutes, nearly all openRepository retries on SkipTestException.
- Classes (2819 failure/error elements): removed stdlib 2341 (util.rmtree os.path.walk in teardown, 2325), py3 semantics
  110, bytes/str streams/trove 69, hashing 67, file I/O 64; unknown 42. Skips: sqlharness 1585, other 60, missing binary 6,
  servers 1, M2Crypto 1. Run C (os.walk patched in the throwaway copy only): 199 fail->pass, 113 fail->skip.
- Static scan: 198 of 1018 embedded recipe strings do not parse on Python 3.
- Added python3-pytest-timeout (Dockerfile, check.sh), devenv/conary_test_baseline.sh, devenv/triage.py and py3tests/test_triage.py.
- Review MINOR. Orchestrator fixed the doc's task cross-references, explained table order vs order of work, and made the
  baseline script reject absolute or unsafe outdirs. Not changed: triage's harness-gap rule matches skip text anywhere in the
  traceback tail and captured output (9 elements now); narrow it to the exception message once repository tests run.

PATTERN: environment - On Apple-silicon Docker the devenv container is aarch64 and conary/build/use.py has no aarch64 Arch; conary_test needs linux/amd64 (or an aarch64 arch) to give meaningful results.
PATTERN: environment - devenv/run only passes --user on Linux, so on macOS the tests run as uid 0 in the container.
PATTERN: harness - util.rmtree still calls os.path.walk; rephelp tearDown raises on every test, so pytest records a skip plus an error for one id.
PATTERN: harness - conary_test requireChroot segfaults (ctypes libcap without restype/argtypes) and kills the pytest process; run per file and fall back to per id.
PATTERN: harness - rephelp.openRepository retries SkipTestException 4 times with sleeps, about 3 s per repository-backed test.
PATTERN: bytes/str - hashlib callers (util.getId, util.copyfileobj, sha1helper.sha1String/md5String) still pass str.

## 2026-11-26 - tasks 3.1 and 3.2 DONE

- 3.1: os.path.walk replaced by os.walk in util.rmtree, util.copytree and Policy.do (the only three sites). Topdown walking
  chmods children before os.walk lists them; followlinks stays False. py3tests/test_util_rmtree.py (11 cases). utiltest.py:
  31 failed/18 passed/2 errors -> 24 failed/25 passed, os.path.walk errors 501 -> 0. Review MINOR. The orchestrator changed the
  policy test so it runs Policy.do itself, and a mutation check now fails it. The permission cases skip as root (devenv on macOS); the reviewer
  ran them as uid 65534 and they passed.
- 3.2: rephelp.openRepository re-raises unittest.SkipTest before the bare except, so a skip costs no retries. acltest.py
  on amd64: 103 s -> 5.6 s, with identical per-id outcomes. Review PASS.
- py3tests 686 passed, 3 skipped, 3 xfailed; compile gate 476 files, 0 failures. Full re-baseline deferred to after 3.3.

PATTERN: testing - A test that copies the production loop into its own body does not guard the change; call the changed function.
PATTERN: testing - Permission-mode tests skip as root; until the container runs non-root, verify by dropping privileges (os.setuid in a wrapper).
PATTERN: harness - Put a narrow `except unittest.SkipTest: raise` in front of a bare except so retry behaviour stays otherwise unchanged.

## 2026-11-26 - task 3.3 DONE: platform switch, toolset, non-root, aarch64 arch

- devenv/run: DEVENV_PLATFORM (for example linux/amd64) gives a separate image tag per platform. It always passes --user uid:gid with HOME=/tmp;
  DEVENV_ROOT=1 opts out. Dockerfile: cpio, rpm-build, patch, unzip, xz-lzma-compat, python-unversioned-command (cmdlinetest
  execs a bare python). check.sh verifies them.
- aarch64: the arch is defined by data, not by use.py. Added config/arch/aarch64 and conary_test/archive/arch/aarch64 (LE, bits64, lib64)
  and the Makefile entry. py3tests/test_use_arch.py includes a negative case: without the file, 'No Such Arch aarch64' comes back.
- Re-baseline at HEAD b609b1f78 as uid 501:
  - native aarch64: 450 pass, 514 fail, 1755 skip, 91 not run, 7 min
  - amd64: 450 pass, 513 fail, 1756 skip, 91 not run, 12 min
  - Run B was 242 pass, 821 fail, 1653 skip, 94 not run, 81 min
  - Top classes: py3 semantics other 111, bytes/str streams 70, hashing 68, file I/O 64, py2 in tests 60.
- Review MINOR. Follow-up logged under Later: guard against stale .so files from the other arch.
- py3tests 702 passed, 3 xfailed as uid 501 (the rmtree permission tests now run); compile gate clean.

PATTERN: environment - Build outputs (.so) are arch specific in the shared checkout; after switching DEVENV_PLATFORM run make clean in conary/lib, conary/lib/ext and conary_test. A stale foreign-arch .so fails import with 'cannot open shared object file' although the file exists.
PATTERN: environment - Arches come from arch data files (config/arch, conary_test/archive/arch), not from use.py.
PATTERN: testing - Hardcoded x86 expectations in conary_test hide behind sqlharness skips; expect an arch-specific class to grow after 3.14.
PATTERN: tooling - devenv/conary_test_baseline.sh overwrites its outdir; use a dated outdir per run.

## 2026-11-26 - tasks 3.4 and 3.5 DONE

- 3.4 hashing: the rule lives in the sha1helper docstring and in sha1helper.toBytes: str becomes utf-8/surrogateescape bytes, bytes-like passes through, and
  anything else raises TypeError. Most text callers hash persisted identities (pathIds from md5String(path), fingerprints), so
  encoding at the helper boundary reproduces Py2 digests. Fixed getId (str in both branches), filetypes devnull 'wb' and RegularFile
  bytes, FromString (stores bytes, BytesIO), fingerprints (bytes join, decodebytes of str or bytes), build.sha1sum, proxy
  memcache keys, and netauth keys and passwords. copyfileobj is unchanged: the openers used the wrong mode.
  'Strings must be encoded' went to 0 in the measured modules (cmdlinetest 29 failed/28 passed -> 6 failed/51 passed). Most of the remaining
  failures there are streams class (files.py:419 str + bytes) or file I/O (util.py:908).
- 3.5: requireChroot uses typed ctypes and frees its pointers; _hasChrootCap parses bytes. files.UserGroupIdCache restores
  the chroot and cwd in nested finally blocks (_chrootTo), which was the real cause of the "deleted cwd" crash. All 91 not-run ids now report.
- Review MINOR on both. Orchestrator fixed: FromString encoding str (production trovecache passes str), fingerprint blocks
  arriving as str, a known vector for nonstandardSha256String, a memoryview case, printf in place of echo -n, and a public toBytes.
- py3tests 763 passed, 3 xfailed; compile gate clean; pyflakes clean on the touched files.

PATTERN: bytes/str - One encode rule, one helper: sha1helper.toBytes (utf-8, surrogateescape). Reuse it instead of local copies.
PATTERN: bytes/str - When a shared helper changes its return type (FromString.get to BytesIO), audit every caller, production and test.
PATTERN: harness - ctypes pointers that must be freed need restype c_void_p, never c_char_p; check for NULL before string_at.
PATTERN: harness - A "deleted cwd" crash can come from production code that chroots or chdirs without try/finally (files.UserGroupIdCache).

## 2026-11-26 - checkpoint baseline after 3.5 (native aarch64, uid 501, HEAD e39a4f7, tmp/baseline-20261126-e39a4f7)

- 2808 ids: 488 pass, 467 fail, 1 error, 1852 skip, 0 not run (was 450/514/1755/91 after 3.3).
- Classes (469): py3 semantics other 117, bytes/str streams/trove 83, file I/O 63, py2 code in tests 61, bytes/str other 43,
  unknown 56, removed stdlib 16, iterator 10, harness gap 8, sort/compare 6, integer division 2, network 2, arch 1, timeout 1,
  hashing 0.

## 2026-11-26 - tasks 3.7 and 3.8 DONE

- 3.7: The task text was wrong on three points: nothing subclassed sqlite3.Connection, DictAsCsf was not missing __next__ (2to3
  renamed the attribute read `self.next` to `self.__next__`), and has_key was in sqllib.CaselessDict. Fixes: a Connection subclass
  via factory= so dbh._BEGIN works; next(cu); self-recursive 2to3 methods; PEP 479; CaselessDict. The 7 target modules went from
  37F/17P to 27F/27P; the rest is streams/trove (files.py:419, troveinfo.py:43), removed stdlib (Marshaller.dump_string)
  and py2-in-tests.
- 3.8: Bytes signatures plus os.fsdecode for metadata, across magic, javadeps, rpmhelper, cpiostream, ar, logger, xmllog,
  filecontainer and util readers. The 3 strict xfails in py3tests are gone. Large module gains (magictest, cpiostreamtest,
  rpmhelpertest, artest, rpmtest).
- The two ran concurrently in one tree and overlapped in util.py, changeset.py and filecontainer.py. They were committed as two
  commits, with the overlap carried in the db commit and noted in its message.
- py3tests 819 passed; compile gate clean.

PATTERN: testing - A lock or transaction test that uses a statement exempt from the code path (SELECT) passes vacuously; assert the SQL actually sent with set_trace_callback.
PATTERN: py3-port - 2to3 turned attribute reads `self.next` into `self.__next__` and `items()` bodies into `list(self.items())` (infinite recursion); grep for both.
PATTERN: tooling - Parallel tasks in one tree must own disjoint files in practice, not just on paper: shared helpers (util.py) get touched by both.

## 2026-11-26 - tasks 3.9 and 3.6 DONE

- 3.9: Mechanism is a TextStream subclass of StringStream, so the wire format is unchanged and the str API is decided once per field.
  The rule table is in the conary/streams.py docstring. One decode helper: sha1helper.toStr (utf-8, surrogateescape), the inverse of toBytes.
  Files use bytes type tags with slice comparisons (bytes[0] is an int). trove.py had py2 '/' division and ord/chr in its
  freeze/thaw code. The ten target modules went from 100 failures to 43.
- 3.6: About 45 conary_test modules converted, with a pyflakes and AST guard in py3tests. 88 assertRaises-return uses are left for the harness.
- py3tests 880 passed; compile gate clean.

PATTERN: bytes/str - Decide str vs bytes per stream field with a TextStream subclass, not per call site; the wire bytes stay identical.
PATTERN: bytes/str - Indexing bytes gives an int, so compare single-byte tags with a slice (frz[0:1] == b'd'); an index comparison silently fails.
PATTERN: review - Run pyflakes on new py3tests files too, and compute "before" counts from the checkpoint junit.

## 2026-11-26 - checkpoint after 3.9/3.6 (native, HEAD 8fcd721, tmp/baseline-20261126-8fcd721)

- 2810 ids: 637 pass, 298 fail, 1875 skip, 0 not run (was 488/467/1852 after 3.5).
- Classes: py3 semantics other 83 (74 of them are IsADirectoryError in util.loadSourceModule = 3.10), unknown 61, file I/O 41,
  bytes/str other 41, streams/trove 25, removed stdlib 16, harness gap 11, sort/compare 10 (cml.iterFormat 8), py2 in tests 0.
- Skips: sqlharness 1719, rpm/chroot 91 (no cap_sys_chroot in the container), other 61.

## 2026-11-26 - tasks 3.10 and 3.12 DONE

- 3.10: Py2 behaviour reconstructed from imp.c: fopen of a directory succeeds, the read fails as EOF, and the result is an empty module, so no
  macros and no error. loadMacros now skips directories; loadSourceModule keeps raising for explicit files. The 74
  IsADirectoryError failures moved on to recipe.py:197 `__func__` (76 tests), which went to the front of 3.11.
- 3.12: openpgptest has 0 failures, from test-side bytes fixes only. Harness captureOutput gained _returnException and logLevel.
- py3tests 921 passed; compile gate clean.

PATTERN: py3-port - To reproduce Py2 behaviour, trace the C implementation (imp.c, fopen) and confirm with garnet history when python2 is unavailable.
PATTERN: tooling - Never git stash in a tree shared with a concurrent task; compare against `git show HEAD:<file>`.

## 2026-11-26 - tasks 3.11 and 3.13 DONE

- 3.11: Recipe.__init__ compares plain functions (getattr(x, '__func__', x)); that cleared the 76-test signature, and expansiontest,
  grouppolicytest, grouprecipetest, policytest, cmltest, xmllogtest and trovetuptest now pass fully. Harness assertRaises returns
  the exception. XML-RPC send side uses toBytes; the receive side is open (Later).
- 3.13: HTTP client bytes on the wire, with one basicAuth helper. The SSL tests were already skipping.
- py3tests 1027 passed; compile gate clean.

PATTERN: py3-port - Recipe-style method introspection: Py3 class attributes are plain functions; use getattr(x, '__func__', x).
PATTERN: bytes/str - Text bound for the wire (XML-RPC base64, HTTP auth) goes through sha1helper.toBytes so surrogate-escaped input reproduces the Py2 bytes.

## 2026-11-26 - checkpoint after 3.11/3.13 (native, HEAD f96366f, tmp/baseline-20261126-f96366f)

- 2810 ids: 757 pass, 177 fail, 1876 skip, 0 not run (was 637/298/1875 after 3.9/3.6; 242/821/1653/94 at the 2.7 baseline).
- Classes: unknown 94 (38 are PolicyError at policy.loadPolicy: 'missing required policy SharedLibrary'), bytes/str other 32,
  streams/trove 26, network/xmlrpc 7, harness gap 7, file I/O 0, hashing 0, py2 in tests 0.
- Skips: sqlharness 1720, rpm/chroot 91, other 61. Tasks 3.14 and 3.15 remain (repository milestone).

## 2026-11-26 - tasks 3.14 and 3.15 DONE

- 3.14 (scope extended by user decision: SQLite plus a stdlib app server instead of gunicorn/nginx): repository tests now open a
  live repository. Getting requests through took server-side bytes fixes in netclient, netserver, netauth, reposlog, wsgi_hooks,
  xmlshims and the sqlite driver. Commit is blocked in changeset/filecontainer text-mode I/O; that is new task 3.16, guarded by
  a strict xfail. 17 measured modules: 12/11/306 -> 76/236/18 (pass/fail/skip).
- 3.15: every embedded recipe string parses on Python 3 (scan of 1044 candidates, mutation-checked). Runtime gain waits on 3.16.
- py3tests 1071 passed, 1 xfailed; compile gate clean; pyflakes no new warnings (8 netserver undefined-name warnings fixed).

PATTERN: py3-port - `except X as e` unbinds e at the end of the block; code that inspects or re-raises e afterwards must save it first (raise err, not bare raise).
PATTERN: harness - Opening a skip gate moves tests to the next gate; check what sits behind it (here the app server) before sizing the gain.
PATTERN: testing - A scan test that skips inputs it cannot parse must report them, or a broken file silently drops out of coverage.

## 2026-11-26 - new baseline after 3.14/3.15 (native, HEAD 7c01d5e, tmp/baseline-20261126-7c01d5e, 15 min)

- 2810 ids: 856 pass, 1791 fail, 163 skip (was 757/177/1876). The sqlharness skip is gone; this replaces the old skip count.
- Skips: rpm/chroot 91, other 65, SSL/memcache stand-ins 4, missing binary 2, M2Crypto 1.
- Top signatures: filecontainer.py:__init__ text-mode write 977 (task 3.16), state.py CONARYFileMissing 432,
  sha1helper.sha1ToString str 149, PolicyError SharedLibrary 39, conarycfg append 16, versionops 12.
- 5 duplicate ids across files (new with this run); check before the next checkpoint.

## 2026-11-26 - task 3.16 DONE

- The repository commit path works: rephelp.addComponent commits and getTrove reads it back. FileContainer is strict bytes and
  changeset tags go through four helpers. filecontainer.py:__init__ 977 -> 0. Run tmp/baseline-20261126-07ef2067a-t316:
  1037 pass / 1606 fail / 167 skip (was 856/1791/163).
- CONARYFileMissing (596) is a case-insensitive macOS bind mount artifact, not downstream of commits: new task 3.17.
- py3tests 1113 passed; compile gate clean; pyflakes no new warnings.

PATTERN: bytes/str - Run new bytes tests under `python3 -bb`; a silent bytes == str comparison returns False and hides empty results.
PATTERN: tooling - The macOS bind mount is case-insensitive: os.path.exists('CONARY') is true for the repo's conary/ directory.
PATTERN: py3-port - tempfile.NamedTemporaryFile: setting `.delete = False` on the wrapper does nothing since 3.12; pass delete=False.
PATTERN: bytes/str - Wire base64 goes through sha1helper.toBase64/fromBase64; base64.encodestring/decodestring are gone.
PATTERN: testing - A driver hook used only by explicit callers (cu.encode) is not exercised by plain execute(); test it through the caller's path.
PATTERN: tooling - Do not edit source while devenv/conary_test_baseline.sh runs; the container bind-mounts the live tree.

## 2026-11-26 - task 3.17 DONE

- conary/state.py stateFileExists: exact-case listdir check plus isfile, shared with ConaryStateFromFile. Used at cook.guessSourceVersion,
  checkin.setContext and the cvc cook command. CONARYFileMissing 596 -> 0 in tmp/baseline-20261126-t317 (1038 pass / 1605 fail / 167 skip).
- The unblocked tests fail one step later: captureOutput passes `_printOnError` to cook.cookObject (626, new task 3.18). Next after that:
  sqlite CursorError bindings, sha1ToString 159, py3 semantics 71 (modelupdatetest UnboundLocalError `exception`).
- py3tests 1125 passed; compile gate clean; pyflakes no new warnings. Review MINOR (per-module counts: only buildtest moved, 0/56 -> 1/55).

PATTERN: testing - A guard test for a case-insensitive-filesystem fix must fold case itself (monkeypatch os.path.exists/isfile), or it passes vacuously on Linux.
PATTERN: testing - Removing a top failure signature can leave the pass count flat; check what the same tests hit next before sizing the gain.

## 2026-11-27 - task 3.18 DONE

- testhelp.captureOutput consumes `_printOnError` and `_removeBokenPipeErrors`; on error it echoes the capture to the real stdout
  (flag set) after restoring fd 1, then re-raises the original exception. `_printOnError` signature 626 -> 0.
- Run tmp/baseline-20261127-t318: 1041 pass / 1602 fail / 167 skip. Top signatures: 623 SystemExit at cook.cookObject (no conary
  policy directory; conary-policy is not in the container), 397 sqlite CursorError bindings, 159 sha1ToString, 49 streams.diff,
  41 PolicyError, 27 util.copyfileobj, 21 http OpenError, 20 sigprotect UnboundLocalError.
- py3tests 1132 passed; compile gate clean; pyflakes clean. Review PASS; orchestrator removed an unused assignment.

PATTERN: testing - When a harness helper must print after restoring redirected stdout, store the exception, restore, then print and re-raise the original object.
PATTERN: tooling - A full baseline leaves testcase.recipe, testcase/ and a CONARY entry in the repo root; on the case-insensitive mount never rm -rf CONARY (it is conary/), check git status instead.
PATTERN: harness - The cook tests need conary-policy on CONARY_POLICY_PATH; without it cook.cookObject calls sys.exit(1).

## 2026-11-27 - task 3.19 DONE

- User decision: conary-policy comes from the fork lhaig/conary-policy, cloned next to this repo, ported on its own py3 branch
  (commit 47638e8, pushed). devenv/run mounts it read-only at /policy and sets CONARY_POLICY_PATH; the baseline records its describe.
- 22 policy modules (not 23) parse and import on Python 3; policy.loadPolicy loads them with SharedLibrary.
- Run tmp/baseline-20261127-t319: 1134 pass / 1509 fail + 13 errors / 167 skip (t318 1041/1602/167). SystemExit 623 -> 0,
  PolicyError 41 -> 0. Top signatures, all in conary/: sqlite CursorError 491, cook._cookPackageObjWrap UnsupportedOperation 471,
  sha1ToString 159, streams.diff 49, util.copyfileobj 27, sigprotect UnboundLocalError 21, http OpenError 21.
- py3tests 1186 passed; compile gate clean; pyflakes clean. Review MINOR; orchestrator added the pyflakes undefined-name test.

PATTERN: py3-port - On Python 3.14+ (PEP 758) `except X, e:` parses as a tuple of types; parse/import tests miss it, pyflakes undefined-name catches it.
PATTERN: tooling - Commit a sibling repo before a baseline that depends on it, so env.txt records a clean hash.

## 2026-11-27 - task 3.21 DONE

- cook._cookPackageObjWrap and logger.Logger._becomeLogSlave dup fd 0 directly instead of sys.stdin.fileno() (pytest's captured stdin
  has no fileno). UnsupportedOperation 471 -> 0. Run tmp/baseline-20261127-t321: 1163 pass / 1480 fail + 12 errors / 167 skip.
- Those tests now fail at /policy/policy/libraries.py:301 dict changed size during iteration (296, task 3.20) and cook._callSetup
  CookError (107: recipe-level AttributeErrors such as 'Run'/'Make' object has no attribute 'args' in build.py).
- Top signatures t321: CursorError 491, policy doProcess RuntimeError 297, sha1ToString 159, CookError _callSetup 107, streams.diff 49.
- py3tests 1192 passed; compile gate clean; pyflakes no new warnings. Review MINOR.

PATTERN: py3-port - Save and restore the literal fds (os.dup(0)), not sys.stdin.fileno(): sys.std* may be a pseudofile under pytest or embedding.
PATTERN: testing - A fd 0 redirect test under pytest must point fd 0 at a pipe first; capture already makes it /dev/null, so a devnull check is vacuous.

## 2026-11-27 - task 3.22 DONE

- sqlite_drv.Cursor.executemany normalizes rows lazily (scalar -> 1-tuple, Row -> tuple, ':key' dicts stripped), as the old
  pysqlite3 driver did. CursorError bindings 491 -> 0. Run tmp/baseline-20261127-t322: 1270 pass / 1373 fail + 12 errors / 167 skip.
- Top signatures now: sigprotect.call UnboundLocalError 388, policy.doProcess RuntimeError 297 (conary-policy libraries.py:301,
  task 3.20), sha1ToString 159, cook._callSetup CookError 107, streams.diff 49, util.copyfileobj 27.
- py3tests 1215 passed; compile gate clean; pyflakes no new warnings. Review MINOR.

PATTERN: testing - stdlib sqlite3 binds a sqllib.Row and a plain dict without help, so those cases do not guard a row-normalization fix; str, int and ':'-dict rows do.
PATTERN: testing - A mutation check can monkeypatch the module attribute inside one pytest run instead of editing source.

## 2026-11-27 - task 3.23 DONE

- sigprotect.call saves the caught exception and re-raises the original; handlers restored in finally. UnboundLocalError 388 -> 0.
  Totals unchanged (t323 1270 / 1373 + 12 / 167): the same tests now show their real error, TypeError str + bytes at
  conary/local/journal.py:revert (388, task 3.25).
- py3tests 1224 passed; compile gate clean; pyflakes clean. Review PASS.

PATTERN: testing - A fix that stops hiding exceptions moves tests to a new signature with a flat pass count; report where they went.
PATTERN: py3-port - signal.__dict__ scans break on Python 3 (enum members compare equal to ints); use signal.Signals(num).name.
PATTERN: testing - Signal tests use SIGUSR1/SIGUSR2 with a recording handler, never SIGTERM/SIGINT under pytest.
PATTERN: tooling - A baseline started while Docker Desktop restarts dies after one file; check for rc.txt and rerun.

## 2026-11-27 - task 3.20 DONE

- conary-policy aacdc08: dict-view snapshots (libraries, enforcebuildreqs, badpathnames), normalize rewrites in binary, `_walk`
  for the removed os.path.walk. Dict-size RuntimeError 297 -> 0. Run tmp/baseline-20261127-t320: 1270 / 1373 + 12 / 167 (flat).
- The same 297 tests now fail on `0111` in config/components/base/config.py (py2 octal, SyntaxError 313, task 3.26).
- Top signatures t320: str+bytes concat 395 (journal.py:revert, 3.25), octal SyntaxError 313, bytes-like required 211
  (sha1ToString among them, 3.24), 'Run' has no attribute 'args' 86, unhashable StringVersionStream 49.
- py3tests 1236 passed; compile gate clean; pyflakes no new warnings. Review MINOR; orchestrator fixed the sys.path restore.

PATTERN: py3-port - os.path.walk is gone on Python 3; policy and build code that calls it raises AttributeError at runtime only.
PATTERN: testing - `saved = sys.path` then `sys.path[0:0] = ...` saves nothing; copy the list (list(sys.path)) and restore with sys.path[:] = saved.
PATTERN: py3-port - The ported tree's own data files (config/components/*.py) can still hold py2 syntax; parse them too, not just the packages.

## 2026-11-27 - task 3.24 DONE

- checkin.py placeholder fileIds are b"0" * 20 (4 sites). sha1ToString 159 -> 0. Run tmp/baseline-20261127-t324: 1292 pass /
  1351 fail + 48 errors / 167 skip (+22 pass). The worker was stopped before the baseline ended; the run finished on its own and
  the orchestrator triaged it and had the fix reviewed separately (PASS).
- Side effect: cook tests now reach cook.cookCommand's fork; the child runs the harness atexit cleanups and deletes the shared
  SQLite dir, so later tests in cooktest/factorytest error in teardown (48) and 4 cooktest passes regressed. Task 3.27.
- Top signatures t324: journal.revert str+bytes 388 (3.25), octal SyntaxError 313 (3.26), CookError _callSetup 132,
  util.copyfileobj 71, sqlite connect DatabaseError 53 (3.27), streams.diff 50, http_error.splitSocketError 47.

PATTERN: harness - atexit cleanups registered in the test process also run in forked children that exit through Python; guard them with the creating pid.
PATTERN: tooling - A baseline container keeps running when the client that started it is killed; wait for it to exit before editing source.

## 2026-11-28 - task 3.27 DONE

- Forked cook children no longer run the rest of the test module: testhelp.TestCase._callTestMethod _exits them with their status;
  harness cleanups are pid-guarded. Run tmp/baseline-20261128-t327full: 1296 pass / 1347 fail / 0 errors / 167 skip (t324
  1292 / 1351 + 48 errors). Duplicate ids 47 -> 0.
- Top signatures: journal.revert str+bytes 388 (3.25), octal SyntaxError 323 (3.26), CookError _callSetup 134, util.copyfileobj 93,
  streams.diff 50.
- py3tests 1249 passed; compile gate clean; pyflakes no new warnings. Review MINOR.

PATTERN: testing - A forked child that leaves a test method by SystemExit is caught by unittest/pytest and runs tearDown and every later test; _exit it from the test-method wrapper, and guard atexit too.
PATTERN: testing - More than one pytest summary line in a module log, or duplicate ids across files, means a forked child ran its own copy of the session.

## 2026-11-28 - task 3.26 DONE

- config/components/base/config.py 0111 -> 0o111. Octal SyntaxError 323 -> 0. Run tmp/baseline-20261128-t326: 1300 pass / 1343 fail /
  167 skip. The same tests now fail at conary/build/policy.py walkDir: 'str' object has no attribute 'decode' (286).
- Top signatures: journal.revert 388 (3.25), policy.walkDir .decode 286, CookError _callSetup 135, util.copyfileobj 93, streams.diff 50.
- py3tests 1254 passed; compile gate clean. Review PASS.

PATTERN: testing - The compile gate only covers conary/, conary_test/, commands/, scripts/; data files loaded with loadSourceModule (config/components, macros) need their own parse test.
PATTERN: testing - Loading component files with loadSourceModule registers bare names (test, locale) in sys.modules; restore sys.modules in tests.

## 2026-11-28 - task 3.25 DONE

- Journal entry paths are TextStream; rollback status/count/system-model writes are bytes. journal revert 388 -> 0. Run
  tmp/baseline-20261128-t325: 1307 pass / 1336 fail / 167 skip.
- Top signatures: conaryclient/update.py recordManifest str write 344, policy.walkDir .decode 286, CookError _callSetup 135,
  util.copyfileobj 93, streams.diff 50, localrep.openFile 19, files.restore 15.
- py3tests 1262 passed; compile gate clean. Review PASS.

PATTERN: bytes/str - Fix path fields at the stream type (TextStream), not with fsdecode at each call site; pin the on-disk bytes with a test built independently of freeze().
PATTERN: testing - Error-path code (revert, rollback) hides the original failure; after fixing it, expect the same tests to move to the next write on the main path.

## 2026-11-28 - task 3.28 DONE

- os.write gets bytes at recordManifest and six sibling sites; two sites deferred with a verdict (logger marker/Lexer, genExcepthook).
  recordManifest 344 -> 0. Run tmp/baseline-20261128-t328: 1365 pass / 1278 fail / 167 skip (t325 1307).
- Top signatures: policy.walkDir .decode 307 (3.29), deps.ThawFlavor AttributeError 236, CookError _callSetup 137,
  util.copyfileobj 99, streams.diff 50, files.freeze 31.
- py3tests 1279 passed; compile gate clean. Review MINOR.

PATTERN: bytes/str - An encode-only fix at os.write is wrong when the text it writes is itself mis-built (b'...' repr from formatting bytes); fix where the text is built or defer with a verdict.
PATTERN: testing - Extract a two-line helper for a forked child's pipe write and the parent's read, and test both over a real pipe.

## 2026-11-28 - task 3.29 DONE

- conary-policy NonUTF8Filenames: strict encode of str paths, ascii-safe error text. walkDir .decode 307 -> 0. Run
  tmp/baseline-20261128-t329: 1400 pass / 1243 fail / 167 skip (t328 1365).
- Top signatures: netclient.getPackageBranchPathIds str join of bytes 272, deps.ThawFlavor 238, CookError _callSetup 138,
  util.copyfileobj 99, streams.diff 50, files.freeze 31.
- py3tests 1284 passed; compile gate clean. Review MINOR.

PATTERN: bytes/str - Python 2 `path.decode('utf-8')` as a validity check becomes a strict `path.encode('utf-8')` on fsdecoded str; log an ascii-safe form, never the raw surrogate path.
PATTERN: testing - Test recipes that build "invalid" bytes with '\xe9' in a str literal produce valid UTF-8 on Python 3; they need os.fsdecode(b'...').

## 2026-11-28 - task 3.30 DONE

- Binary ids go over XML-RPC as ascii base64 text (xmlshims.b64Text), decoded by netserver._decodeFileIds. Join TypeError 272 -> 0.
  Run tmp/baseline-20261128-t330: 1409 pass / 1235 fail + 27 errors / 166 skip (t329 1400). The same tests now hit
  InternalServerError from netserver.py:2068 cu.binary(str dirname) (271).
- 27 teardown errors came from shadowtest leaving os.lstat wrapped after a failure, with a wrapper that rejected dir_fd;
  fixed in conary_test (shadowtest 6 pass / 0 errors again).
- Top signatures: InternalServerError 271, deps.ThawFlavor 238 (3.31), CookError _callSetup 138, util.copyfileobj 93, streams.diff 50.
- py3tests 1298 passed (+2); compile gate clean. Review MINOR.

PATTERN: bytes/str - Base64 for XML-RPC strings: base64.b64encode(bytes).decode('ascii') (no newlines, <string> on the wire); sha1helper.toBase64 adds newlines.
PATTERN: testing - A test that monkeypatches os.stat/os.lstat by assignment must restore them in a finally/addCleanup, and the wrapper must accept **kw (shutil passes dir_fd).
PATTERN: testing - Errors and duplicate ids reappearing in one module after a fix means a test now gets further and leaves global state broken; check that module first.

## 2026-11-28 - task 3.31 DONE

- ThawFlavor(None) is the empty flavor (NULL row by schema design, as on Python 2). ThawFlavor 238 -> 0. Run
  tmp/baseline-20261128-t331: 1509 pass / 1132 fail / 169 skip (t330 1409).
- Top signatures: InternalServerError 282 (netserver.py:2068 cu.binary on str dirnames), CookError _callSetup 138
  ('Run'/'Make' object has no attribute 'args'), files.freeze 131 ('list' object has no attribute 'freeze'),
  util.copyfileobj 100, streams.diff 50, base_drv.close ProgrammingError 21 (sqlite thread).
- py3tests 1309 passed; compile gate clean. Review MINOR.

PATTERN: py3-port - Before "fixing" a None that reaches a Py3-tightened function, check whether the None is by design (schema NULL) and what Py2 did with it; restore the Py2 behaviour at the reader.

## 2026-11-28 - task 3.32 DONE

- Path lookups: netserver getPackageBranchPathIds and getTrovesByPaths fsencode str paths for the BLOB columns and fsdecode
  them back; xmlshims.toPath returns str; XMLRPCUnmarshaller.end_base64 accepts str on Python 3.15. b00a47988.
  Run tmp/baseline-20261128-t332: 1697 pass / 944 fail / 169 skip (t331 1509). InternalServerError 282 -> 9.
- Top signatures: CookError _callSetup 146 (3.34), files.freeze 143 (3.33), util.copyfileobj 102 (3.35), streams.diff 50,
  localrep.openFile 43, files.restore 37, base_drv.close ProgrammingError 21.
- py3tests 1319 passed; compile gate clean. Review MINOR.

PATTERN: bytes/str - XML-RPC base64 round trip: non-ASCII str args arrive at the server as bytes, ASCII as str; server code taking client paths accepts both and os.fsencode's.
PATTERN: py3-port - Python 3.15 xmlrpc.client.Binary.decode takes bytes only; util.XMLRPCUnmarshaller.end_base64 encodes str first.
PATTERN: testing - In SQLite a TEXT value never equals a BLOB; a raw str bind against a path BLOB column silently matches nothing, so grep joins as well as cu.binary.
PATTERN: testing - A broad try/except pytest.skip in a test hides regressions; assert instead.

## 2026-11-28 - task 3.33 DONE

- StringsStream/ReferencedTroveList: Python 3 list.copy() shadowed InfoStream.copy(); pinned copy = InfoStream.copy. 6a952b04e.
  Run tmp/baseline-20261128-t333: 1735 pass / 906 fail / 169 skip (t332 1697). files.freeze 143 -> 0.
- Top signatures: CookError _callSetup 146 (3.34), util.copyfileobj 102 (3.35), files.ThawFile AssertionError 76
  (update.py:895 bytes[0] == '\x01', new), streams.diff 50, localrep.openFile 43, files.restore 37.
- py3tests 1324 passed; compile gate clean. Review PASS.

PATTERN: py3-port - Py3 added list.copy(); classes like (list, InfoStream) resolve .copy() to the builtin ahead of the mixin; pin the mixin method instead of reordering bases.

## 2026-11-29 - task 3.34 DONE

- BuildCommand pins addArgs = action.Action.addArgs (Py2 old-style depth-first lookup; C3 picked ShellCommand.addArgs
  before ShellCommand.__init__ set self.args); removed string-module uses replaced. c0776b5a2.
  Run tmp/baseline-20261128-t334: 1776 pass / 865 fail / 169 skip (t333 1735). CookError _callSetup 146 -> 0.
- Top signatures: util.copyfileobj 115 (3.35), files.ThawFile 77, streams.diff 50, files.restore 49, util._handle_rc 49,
  localrep.openFile 47, fixeddifflib.unified_diff 32.
- py3tests 1343 passed; compile gate clean. Review MINOR. The orchestrator's diagnosis was wrong; the advisor plan caught it.

PATTERN: py3-port - Py2 old-style classes resolve methods depth-first; Py3 uses C3. Pin the Py2 resolution on the subclass instead of reordering bases.
PATTERN: testing - Reproduce the reported traceback before fixing; an orchestrator diagnosis can be wrong.
PATTERN: py3-port - Removed string-module names include attributes (string.uppercase); .kid templates are invisible to the compile gate and pyflakes.

## 2026-11-29 - task 3.35 DONE

- Payload copies binary at both ends (loadrecipe temp recipe, getFile, read-back as bytes; localrep.openFile BytesIO;
  MSI, capsule save, do_PUT 'wb'); psycopg2 _formatBulk keeps text. 0ce99222d.
  Run tmp/baseline-20261129-t335: 1855 pass / 786 fail / 169 skip (t334 1776). copyfileobj 115 -> 0, openFile 47 -> 0.
- Top signatures: files.ThawFile 81, streams.diff 57, util._handle_rc 56, fixeddifflib.unified_diff 52, files.restore 50,
  base_drv.close 26, InternalServerError 21.
- py3tests 1356 passed; compile gate clean. Review MINOR. Batch 3.32-3.35 complete: 1509 -> 1855 pass.

PATTERN: bytes/str - A payload copy needs binary mode at both ends; flipping the sink to 'wb' forces every producer to 'rb' in the same change.
PATTERN: bytes/str - Read recipe source as bytes and pass it to compile(): keeps PEP 263 cookie semantics and avoids locale dependence.
PATTERN: testing - A DisconnectionError in a wsgi test can be the test client aborting the upload; read the client half first.

## 2026-11-29 - task 3.36 DONE

- Stored file diffs detected with files.fileStreamIsDiff at update.py _mergeFile, rpmcapsule and repository.ChangeSetJob. 76a75341f.
  Run tmp/baseline-20261129-t336: 1924 pass / 715 fail / 171 skip (t335 1855). files.ThawFile 81 -> 0.
- Top signatures: streams.diff 57 (3.37), util._handle_rc 56 (3.38), fixeddifflib.unified_diff 52 and files.restore 51 (3.39),
  base_drv.close ProgrammingError 30, InternalServerError 20, cook._getPathIdGen 20.
- py3tests 1363 passed; compile gate clean. Review MINOR.

PATTERN: bytes/str - Frozen file streams are tested with files.fileStreamIsDiff, never fileStream[0] == '\x01'.

## 2026-11-29 - task 3.37 DONE

- FrozenVersionStream keeps object.__hash__ (Py2 identity hash; ordered diffs rely on equal items not cancelling). ded28ba0b.
  Run tmp/baseline-20261129-t337: 1980 pass / 659 fail / 171 skip (t336 1924). streams.diff 57 -> 0.
- Top signatures: util._handle_rc 56 (3.38), fixeddifflib.unified_diff 53 and files.restore 51 (3.39), base_drv.close 30,
  InternalServerError 20, cook._getPathIdGen 20.
- py3tests 1382 passed; compile gate clean. Review MINOR. Orchestrator's value-hash idea was wrong; the advisor caught it.

PATTERN: py3-port - Before adding __hash__ to a Py2 class that defined __eq__, find what Py2 hashed (nearest __hash__ in the MRO, C tp_hash); identity is sometimes load-bearing.
PATTERN: testing - Trove.applyChangeSet rebuilds troveInfo from the absolute frozen form; test TroveInfo.twm directly to exercise the relative merge.

## 2026-11-29 - task 3.38 DONE

- Dev container installs glibc-static (test recipes link -static). cdbaa0e77.
  Run tmp/baseline-20261129-t338: 1987 pass / 652 fail / 171 skip (t337 1980). util._handle_rc 56 -> 11; files.restore 51 -> 70
  (tests get further).
- Top signatures: files.restore 70 and fixeddifflib.unified_diff 53 (3.39), base_drv.close 30, packagepolicy._getPythonSysPath 23,
  InternalServerError 20, cook._getPathIdGen 20.

## 2026-11-29 - task 3.39 DONE

- files.restore decodes the C sha1Uncompress temp path; config-file diffs stay bytes with patch.py decoding at its boundary.
  4cafe1d1f, 6de81e6d5. Run tmp/baseline-20261129-t339: 2089 pass / 550 fail / 171 skip (t338 1987).
  unified_diff 53 -> 0, files.restore 70 -> 0. Batch 3.36-3.39 complete: 1855 -> 2089 pass.
- Top signatures now small: base_drv.close ProgrammingError 32, cook._getPathIdGen 27, packagepolicy._getPythonSysPath 23,
  util.tupleListBsearchInsert 17, conarycfg.append 16, logger.command 14.
- py3tests 1391 passed; compile gate clean. Review MINOR.

PATTERN: bytes/str - A C extension that returns a path as bytes is fixed with os.fsdecode where it enters Python; the test must force the C path or it passes on the Python fallback.
PATTERN: bytes/str - Diff/patch logic stays str; decode and encode at the patch.py boundary so callers get bytes in, bytes out.
PATTERN: bytes/str - Py3 test helpers encode str fixtures as UTF-8, so a Py2 'binary' fixture like '\x80' becomes valid text; binary cases need bytes literals.

## 2026-11-29 - task 3.40 DONE

- Python 2 implicit orderings: cook sorts troves by (n, v, f); fileQueueCmp returns -1 where it returned None; unset troveVersion
  guarded in trove.applyChangeSet and fsrepos. 547a70445. Run tmp/baseline-20261129-t340: 2137 pass / 502 fail / 171 skip
  (t339 2089). The three signatures 53 -> 0.
- Correction to 3.37: Trove and File objects are hashed by real call sites (unhashable Trove/RegularFile in cooktest, derivedtest,
  sharedfiletest); the lost Py2 value hash is a live bug, not latent.
- py3tests 1410 passed; compile gate clean. Review MINOR. Orchestrator's diagnosis wrong on two of three; the advisor caught it.

PATTERN: py3-port - A comparator that falls off the end returns None; Py2 treated None < 0 as True. Fix inside the comparator.
PATTERN: py3-port - Objects with no ordering in Py2 sorted by id(); use an explicit key and document that the order is chosen.

## 2026-11-29 - task 3.41 DONE

- The update download thread closes the Database it opened (after the main thread sets stopSelf). b4b313ab9.
  Run tmp/baseline-20261129-t341: 2163 pass / 475 fail / 172 skip (t340 2137). same-thread ProgrammingError 32 -> 0.
- Top signatures: packagepolicy._getPythonSysPath 23 and logger.command 14 (3.42), conarycfg.append 16 (3.43), util._handle_rc 11,
  grouprecipe._getHashConflicts 11.
- py3tests 1414 passed; compile gate clean. Review MINOR.

PATTERN: py3-port - Python 2 Conary used a vendored pysqlite3 with no thread check; with stdlib sqlite3 a connection must be closed by the thread that opened it.

## 2026-11-29 - task 3.42 DONE

- packagepolicy decodes the python sys.path probe with os.fsdecode; logger marker protocol is bytes on the pty, str elsewhere,
  writes to fd 1 / reads fd 0. 3eaf9325f, 06ea96760. Run tmp/baseline-20261129-t342: 2184 pass / 454 fail / 172 skip
  (t341 2163). _getPythonSysPath 23 -> 0, logger.command 14 -> 0.
- Top signatures: conarycfg.append 16 (3.43), util._handle_rc 12, grouprecipe._getHashConflicts 11, transport.setEntitlements 8,
  pydeps ModuleFinderInitializationError 8, source._applyPatch 8.
- py3tests 1425 passed; compile gate clean. Review MINOR.

PATTERN: tooling - Check measurement outdir mtimes against the last source edit before trusting a before/after table.
PATTERN: bytes/str - A pty or pipe protocol carries bytes; decode once on read (incremental decoder for split multibyte chars) and encode once on write.

## 2026-11-29 - task 3.43 DONE

- RepoMap detects a mapping with hasattr 'items'. 4a63ca806. Run tmp/baseline-20261129-t343: 2184 pass / 454 fail / 172 skip
  (flat, as expected); conarycfg.append 16 -> 0, the same mirrortest ids fail next in createConfigurationFile.
- Batch 3.40-3.43 complete: 2089 -> 2184 pass.
- py3tests 1431 passed; compile gate clean. Review MINOR.

PATTERN: tooling - After a mutation with sed -i on macOS, grep the line to confirm the source changed before trusting the result.

## 2026-11-29 - task 3.44 DONE

- devenv/pkg_smoke.sh: end-to-end packaging check outside the harness, with the standalone repository server.
  First run: cook -> changeset -> install -> run -> verify -> erase all PASS (first time on Python 3).
  FAIL at cvc newpkg: standalone server returns 400 to every request (server.py getAuth base64.decodestring) -> task 3.47.
- User decisions: replace M2Crypto with stdlib ssl (3.46); do not port the kid/webunit web browser, build a new one later.

PATTERN: tooling - A cook of a recipe file gives a local@local trove that cannot be committed; the repository workflow is newpkg, commit, cook.
PATTERN: tooling - Standalone cvc/conary need the /etc/conary config (arch, use, components, site, macros); in a checkout copy config/* without the Makefiles.

## 2026-11-29 - task 3.47 DONE

- Standalone repository server accepts Python 3 clients (auth/entitlement decoding, bytes response buffer, PUT fall-through,
  changeset Content-Length). dcfadc649, aa0362699. devenv/pkg_smoke.sh ALL STEPS PASSED: cook, install, run, verify, erase
  from a changeset and from the repository (newpkg, commit, cook into the repository) on Python 3.
- Run tmp/baseline-20261129-t347: 2185 pass / 453 fail / 172 skip (t343 2184). transport.setEntitlements 8 -> 0.
- py3tests 1482 passed; compile gate clean. Review MINOR.

PATTERN: testing - The conary_test harness uses a WSGI test server, so the standalone server.py path is only exercised by the smoke test and the new end-to-end py3tests.
PATTERN: testing - End-to-end server tests check the server log for Traceback; a status code alone misses a fall-through after send_error.

## 2026-11-29 - task 3.46 DONE

- HTTPS through the stdlib ssl module (client verification of certificate and hostname, server-side TLS); M2Crypto removed.
  fc6d1f35b. Run tmp/baseline-20261129-t346: 2191 pass / 448 fail / 171 skip (t347 2185).
- py3tests 1496 passed; compile gate clean. Review MINOR.

PATTERN: py3-port - SSLVerificationError must not subclass OSError: transport turns every OSError into OpenError.
PATTERN: tooling - After wrap_socket the raw socket is detached; call settimeout and friends on the wrapped socket.

## 2026-11-29 - task 3.45 DONE

- Dev container: cap_sys_chroot on python3 (RPM capsule tests run), squid, cmake, lzop, breezy, desktop-file-utils,
  python3-setuptools. f8b3ac2ad. Run tmp/baseline-20261129-t345: 2217 pass / 526 fail / 66 skip (t346 2191 / 448 / 171).
  105 newly running tests: 26 pass, 78 fail. rpmtest segfaults in rpm._rpm on testRpmLibProvidesSet.
- Top signatures: rpmhelper.readSignatureHeader UnicodeDecodeError 31, mirrortest createConfigurationFile 16, util._handle_rc 15,
  grouprecipe._getHashConflicts 13, squid start 10, cookrpmcapsuletest FileNotFoundError 9, capsules.preload KeyError 8.

PATTERN: tooling - A file capability (setcap cap_sys_chroot=ep) on the container's python lets the non-root test user chroot; Docker's default bounding set includes CAP_SYS_CHROOT.

## 2026-11-29 - task 3.48 DONE

- RPM capsule path on Python 3 (binary opens, TextStream capsule fields, rpm.expandMacro, bytes rpm log, symlink-safe journal
  backup). rpm verification stays on in production; only the test harness skips it (user decision). 18d41ffca.
  Run tmp/baseline-20261129-t348: 2273 pass / 470 fail / 66 skip (t345 2217).
- py3tests 1514 passed; compile gate clean. Review MINOR.

PATTERN: security - A workaround that weakens a production check to make old fixtures pass goes behind a test-only switch, default off, with a test pinning the default.
PATTERN: py3-port - Guard file objects before the first read: a text stream's read() raises UnicodeDecodeError before a check on its result can run.

## 2026-11-29 - task 3.49 DONE

- rpm 6.1's python bindings segfault in rpm.ds.Rpmlib(); rpmlib features now come from rpm --showrc. ba9608d9e.
  Run tmp/baseline-20261129-t349: 2271 pass / 473 fail / 66 skip. rpmtest runs to completion.
- 8 tests flip pass/fail across t343..t349 with no related change (changesettest gitDiff x2, packagepolicytest
  testComponentPackageSpecDepLoop, shadowtest testReShadowBinaryGroupWithVersions, utiltest testPreferXZoverUNLZMA,
  redirecttest testDoubleRedirect, mirrortest testUnchangedConfigFileMirrorDistRepos, updatetest testUpdateMirrorOutOfDate):
  3.50 widened to all of them.

PATTERN: py3-port - rpm 6.1's python bindings segfault in rpm.ds.Rpmlib(); read rpmlib features from rpm --showrc.

## 2026-11-30 - task 3.50 DONE

- Hash-seed nondeterminism: gitDiff list alignment (real bug), sorted messages/walks, None compare in mirror, LZMAFile fd
  handling, splitSocketError args. 7e88669b1. Run tmp/baseline-20261129-t350: 2286 pass / 458 fail / 66 skip (t349 2271).
  The 8 flippers pass; grouptest testReplaceCreatesConflict is a new flipper.

PATTERN: py3-port - Python 3 randomises str and bytes hashes per process; sort set/dict-derived output at the source; a "real" bug can hide behind a lucky order.
PATTERN: testing - Sweep PYTHONHASHSEED 0..10 per test (devenv/run env PYTHONHASHSEED=N) to separate seed effects from order/state.

## 2026-11-30 - task 3.51 DONE

- squid 7 harness (rephelp.HTTPProxy): foreground cache init, squid 7 config syntax, synchronous stop. 09ab8593a.
  Run tmp/baseline-20261130-t351: 2291 pass / 451 fail / 68 skip (t350 2286). pkg_smoke ALL STEPS PASSED.
- Batch 3.48-3.51 complete: 2217 -> 2291 pass.

PATTERN: tooling - Start long background runs with run_in_background, never `( ... ) &` inside a foreground call: the job dies when the shell returns.
PATTERN: tooling - squid 7 backgrounds `squid -z`; run it with -N so the cache exists before the daemon starts.

## 2026-11-30 - task 3.52 DONE

- pydeps helper started through a -c bootstrap so conary/lib is not on its sys.path; modulefinder lazy imports preloaded.
  6bcae2ecc. Run tmp/baseline-20261130-t352: 2300 pass / 442 fail / 68 skip (t351 2291). ModuleFinderInitializationError 8 -> 0.

PATTERN: tooling - Running a module as a script puts its directory at sys.path[0]; a package dir holding stdlib-named modules (enum.py, http/) then shadows the stdlib.
PATTERN: tooling - A helper subprocess that execs a module file does not see parent-side monkeypatches; mutation-check helper code with a modified copy.

## 2026-11-30 - task 3.53 DONE

- Python 2 leftovers swept (izip, execfile in PythonSetup, file() in recipes, isAlive, exception indexing, deprecated
  threading aliases) with AST/pyflakes guards over conary/, conary_test/, testharness/. 6e134cd2d.
  Run tmp/baseline-20261130-t353: 2312 pass / 429 fail / 69 skip (t352 2300).

PATTERN: py3-port - pyflakes cannot see removed module attributes (itertools.izip, sys.maxint) or Py2 code inside recipe strings and generated source; guard them with AST scans.

## 2026-12-01 - task 3.54 DONE

- Recipe patches as bytes (subprocess, rc checked), trove cache bytes header/ids, cvc diff str lines written back as bytes,
  tab-indented test recipes fixed. a3eb25e78. Run tmp/baseline-20261130-t354: 2335 pass / 406 fail / 69 skip (t353 2312).

PATTERN: bytes/str - os.popen is text-only on Python 3 (mode 'rb' raises); read payload from a shell pipeline with subprocess and check the exit status.

## 2026-12-01 - task 3.55 DONE

- Capsule installs leave dependency checks to Conary: doApply no longer calls ts.check() (rpm 6.1 aborts run() after an
  unmet require and has no NODEPS filter). Conary's resolver proven to refuse unmet rpm requires. 65b86a683.
  Run tmp/baseline-20261201-t355: 2343 pass / 401 fail / 69 skip (t354 2335). Conflicts:/Obsoletes: gap accepted (Later).

PATTERN: py3-port - rpm 6.1 has no NODEPS problem filter; once ts.check() has seen an unmet requirement, ts.run() aborts and installs nothing, so skip check() rather than filtering probs after run().
PATTERN: tooling - devenv/pkg_smoke.sh runs as `devenv/run bash devenv/pkg_smoke.sh </dev/null`, not on the host.

## 2026-12-01 - task 3.56 DONE

- Mirror tests: text-mode config tempfile, binary keyring read, signing switched from the expired fixture key 7CCD34B5
  to F7440D78; base tearDown called. Test-side only. 6187018c2.
  Run tmp/baseline-20261201-t356: 2361 pass / 383 fail / 69 skip (t355 2343).

PATTERN: testing - Calendar-expiring fixtures (PGP keys) fail only with the date; read the server's rejection text before assuming a Py3 cause, and sign with a non-expiring key instead of weakening the expiry check.
PATTERN: tooling - To see what a time-bombed test hits next, shift time.time back via a scratch sitecustomize on PYTHONPATH (it reaches forked servers); delete it afterwards.
PATTERN: testing - A test subclass tearDown that skips the base tearDown leaks self.mock() patches into later tests.

## 2026-12-01 - task 3.57 DONE

- C fixtures fixed for GCC 14; pyver test uses sys.version_info; gcc-c++ and popt-devel added to the dev container
  (user approved). 817f374bf, acc6adc33. Run tmp/baseline-20261201-t357: 2360 pass / 384 fail / 69 skip (t356 2361):
  7 fixed, 8 hash-order or timing flips (Later).

PATTERN: testing - GCC 14 rejects implicit declarations and return-type mismatches; old C fixtures in recipe strings need prototypes and includes.
PATTERN: tooling - A throwaway DEVENV_ROOT=1 devenv/run container with dnf install verifies a missing-package diagnosis without editing the Dockerfile.
PATTERN: testing - Compare per-test outcomes between baselines (junit diff), not only totals; flat totals can hide fixes offset by flips.

## 2026-12-01 - task 3.58 DONE

- StreamSet value hash pinned on Trove, TroveInfo, File, InodeStream; fnmatchTranslate parses the (?s:...) wrapper;
  TroveNotFound tests categorised as arch. 143878f9b. Run tmp/baseline-20261201-t358: 2379 pass / 365 fail / 69 skip (t357 2360).

PATTERN: py3-port - Py3 sets __hash__ to None on a subclass defining __eq__; Py2 inherited the base hash (here the C StreamSet_Hash, a value hash). Pin `__hash__ = Base.__hash__`; check per class whether the base was a value or identity hash.
PATTERN: py3-port - fnmatch.translate output is (?s:...)\Z on 3.12-3.13 and (?s:...)\z on 3.14+; parse the wrapper.
PATTERN: testing - conary_test fixtures hardcode is:x86; on native aarch64 they fail with TroveNotFound (Closest alternate flavors found: [is: x86]): category arch.

## 2026-12-02 - task 3.59 DONE

- Flat datastore paths, model include text, elf.getRPATH text; dev container gets a passwd entry for the host uid
  (user approved). 8afd1a699, c885f5b66. Run tmp/baseline-20261201-t359: 2400 pass / 344 fail / 69 skip (t358 2379).

PATTERN: bytes/str - A C extension returning a path or name as bytes breaks every str caller downstream; decode at the C boundary with surrogateescape (elf.getRPATH), and check sibling functions in the same file (getDynSym still bytes).
PATTERN: tooling - devenv/run runs as the host uid; the image carries a passwd/group entry for it (Fedora gid 20 is games), so getpwuid/getgrgid work in tests.

## 2026-12-02 - task 3.60 DONE

- Call log binary writer, XML-RPC body encoded once in util.ServerProxy, chunked frames as bytes; acltest fake auth
  servers and the stdlib app-server stand-in fixed (no production auth change). c90c456cd.
  Run tmp/baseline-20261202-t360: 2417 pass / 327 fail / 69 skip (t359 2400).

PATTERN: testing - The stdlib wsgiref app-server stand-in differs from gunicorn: forks per request unless workers=1, keeps absolute-URI targets as PATH_INFO (now normalised), and does not de-chunk request bodies. Check the harness before suspecting production code.
PATTERN: security - Py2 cgi.parse_qs split on ';' and '&'; Py3.9.2+ parse_qs splits only on '&'. netauth uses ';' on the wire; test fakes need separator=';'.
PATTERN: bytes/str - XML-RPC request bodies are encoded once, in util.ServerProxy._dumpRequest; transports and ChunkedSender only see bytes.
PATTERN: py3-port - raise StopIteration inside a generator becomes RuntimeError (PEP 479); use return.
PATTERN: tooling - Apply mutation checks with a python replace that asserts the target text exists; a failed BSD sed leaves the mutation unapplied.

## 2026-12-02 - task 3.61 DONE

- None-first job sorts via compat.noneFirstKey, rollback scripts binary, path conflict exceptions decoded without
  widening, compareFileContents/Modes helpers restored. 736422e67.
  Run tmp/baseline-20261202-t361: 2434 pass / 310 fail / 69 skip (t360 2417).

PATTERN: py3-port - Sorts over job tuples (name, (oldV,oldF), (newV,newF), abs) hit None in many places; grep every sort over jobs and use compat.noneFirstKey, then re-run the whole test set for the next site.
PATTERN: py3-port - A bytes-vs-str fix that thaws a blob Py2 iterated as characters widens behaviour; when Py2 matched nothing, keep skipping it with a comment and pin it with a py3test.
PATTERN: testing - A chroot'd trove script failing ENOENT on the script path means no #!/bin/sh inside the empty test root; os.chroot works as uid 501 in the container.

## 2026-12-02 - task 3.62 DONE

- conary-policy eggrequires parses requires.txt with packaging (pkg_resources gone in setuptools 81+), user approved;
  egg and perl test helpers read the right types. conary ff2b2c9df, conary-policy 5bae8d5.
  Run tmp/baseline-20261202-t362: 2452 pass / 292 fail / 69 skip (t361 2434).

PATTERN: testing - buildRecipe/cook results (`built`) are not ordered the same in py3; tests indexing built[0] select the trove by name.
PATTERN: bytes/str - subprocess output is bytes; test helpers comparing it to str use text=True / universal_newlines.
PATTERN: tooling - The container perl lacks some core modules (File::Find); perl dep tests fail inside scripts/perlreqs.pl: blocked on a container package.

## 2026-12-02 - task 3.63 DONE

- elf.getDynSym returns str (ref leak fixed), base85 ported to bytes, group script/prelink/elf tests fixed.
  e4196bffa. Run tmp/baseline-20261202-t363: 2454 pass / 290 fail / 69 skip (t362 2452). Batch 3.60-3.63 done:
  t359 2400 -> t363 2454.

PATTERN: py3-port - Py3 extension modules export PyInit_NAME, not initNAME; code scanning symbols for the Py2 prefix silently finds nothing once the bytes/str crash is fixed.
PATTERN: bytes/str - git base85 emits all 5 chars for a trailing partial group; base64.b85encode(pad=True) gives an independent vector.

## 2026-12-02 - task 3.64 DONE

- Python extension provides find PyInit_ (version-aware); perl-File-Find in devenv; perl tests select by name.
  0d4fc2983, 62fc1a78a. Run tmp/baseline-20261202-t364: 2447 pass / 297 fail / 69 skip (t363 2454; 7 hash-order flips).

PATTERN: tooling - For symbol-based provides tests, name the exported symbol differently from the file stem (PyInit_bar in foo.so) or a reverted prefix passes via the filename provide.
PATTERN: testing - Fedora 45 perl 5.44 no longer ships CGI::Util; Module::ScanDeps silently drops unresolvable modules.

## 2026-12-02 - task 3.65 DONE

- Group conflict, bad info key and source path conflict messages in a chosen fixed order; detection unchanged.
  be3d7c5bb. Run tmp/baseline-20261202-t365: 2455 pass / 289 fail / 69 skip (t364 2447).

PATTERN: py3-port - Sort hash-ordered reports at the formatting site (errors.GroupPathConflicts), never inside conflict detection, so dedup and detection stay identical.
PATTERN: testing - Separate a seed sweep from repeats at one seed: a test that flips at a fixed seed is timing (e.g. inode(mtime) across a second boundary), not hash order.

## 2026-12-02 - task 3.66 DONE

- Build policy fixes (ExcludeDirectories owner, Config binary check, CIL getchildren, OBSS.set sort, Create bytes,
  sorted policy walks, logger stream redirect) and build test expectations. e42b841f0.
  Run tmp/baseline-20261202-t366: 2491 pass / 253 fail / 69 skip (t365 2455).

PATTERN: bytes/str - `stream.freeze() != 'str'` on a TextStream is always True; compare stream() instead. Grep for `.freeze() ==`/`!=` against str literals.
PATTERN: py3-port - Element.getchildren() was removed in 3.9; bare excepts turn it into silently missing results.
PATTERN: py3-port - A Py2 subclass inheriting set() from StringsStream sorted; a port adding its own set() must keep that, since freeze order feeds digests.
PATTERN: tooling - Under pytest capture sys.stdout/stderr are not fds 1/2; conary build log output bypassed the pty.
PATTERN: testing - testharness LogFilter is a reconstruction; tests disagreeing with its add/compare semantics are evidence about the harness.
PATTERN: arch - conary/lib/elf.c has no EM_AARCH64 case; elf.inspect returns ([], []) on aarch64.

## 2026-12-02 - task 3.70 DONE

- conary-policy lang.py accepts a single locale expression string; phprequires.py lists multiple providers sorted.
  conary-policy 83f2b5f, conary d54c776e7. Measured in t369.

## 2026-12-03 - task 3.69 DONE

- aarch64 and riscv64 ELF read for soname deps; aarch64/riscv64 loaders for the Linux ABI flag. b76980acc.
- pkg_smoke installs a host libc trove before hello, so installs resolve dependencies. 948a9386f.
  Run tmp/baseline-20261203-t369: 2507 pass / 237 fail / 69 skip (t366 2491), 0 regressions.

PATTERN: arch - The ld-linux Linux-flag provide is declared by hand in a glibc recipe (r.Provides('soname: ld-linux-*.so.1(Linux)', regex)); Conary never adds it automatically.
PATTERN: build - FixupMultilibPaths moves /lib files to /lib64 on 64-bit; match provides filters by basename, not path.

## 2026-12-03 - task 3.67 DONE

- Streams/files/changeset tests: bytes fixtures; iterFilesInJob None-first path sort; gitDiff removed-file order; testhelp owner/group/findUnknownIds and mimicRoot mknod tolerance. 3fc036b3e.
  Run tmp/baseline-20261203-t367: 2536 pass / 208 fail / 69 skip (t369 2507), 2 flakes flipped.

PATTERN: testing - rPath testutils helpers (owner, group, findUnknownIds) were never in this repo; git log -S finds nothing, so reconstruct them in testharness/testrunner/testhelp.py.
PATTERN: py3-port - Trove.diff lists removed files in the old trove's idMap insertion order, which is deterministic on Py3; do not impose a path sort where Py2 output followed that list.
PATTERN: tooling - Start a baseline with the Bash run_in_background flag, never `cmd &` in a foreground call; the devenv container outlives the killed shell and must be docker-stopped.

## 2026-12-03 - task 3.68 DONE

- Source and update leftovers: captureOutput captures stderr and the log handler; several Py3 production fixes; inode(mtime) flakes pinned; replace-files restore and redirect loop fixes (user accepted). 55b325a77.
  Run tmp/baseline-20261203-t368: 2583 pass / 168 fail / 69 skip (t367 2536), 0 regressions.

PATTERN: testing - captureOutput must route fd 1, fd 2, sys.stdout, sys.stderr and conary log.hdlr (bound to sys.stderr at import) into one stream; a stricter capture can expose a test that passed only because errors went uncaptured.
PATTERN: py3-port - Default arguments like f=sys.stdout bind at import; under redirection resolve the stream at call time.
PATTERN: py3-port - util.loadSourceModule registered component filter files by name; one called locale.py shadowed stdlib locale for gettext's lazy import.
PATTERN: testing - The repository stores mtimes in whole seconds; tests editing a file after commit pin its mtime instead of sleeping.
PATTERN: review - A harness helper used by rephelp has suite-wide blast radius; rely on the full baseline, not a module subset.

## 2026-12-03 - tasks 3.71 and 3.72 DONE

- LogFilter rebuilt to the contract its call sites show (add keeps, compare clears on success, unordered). 6a7089335.
- Python 3 ABI-tagged module names stripped for provides/requires. 581456cce.
  Run tmp/baseline-20261203-t371: 2598 pass / 168 -> 165 fail / 69 skip, 0 regressions.

PATTERN: tooling - The norman workflow ran two isolate:false tasks concurrently; a batch's full-suite gate then sees the other task half-done. Re-run gates on the final tree, or launch one task per workflow when files overlap.
PATTERN: testing - Mutation-check a module-level regex by monkeypatching the constant, keeping the check read-only.

## 2026-12-03 - task 3.73 DONE

- devenv installs genisoimage (isoinfo); both ISO archive tests pass. c450bd0ea.

## 2026-12-03 - task 3.74 DONE (spike)

- Classified the t371 unknown failures (96) and 'other' skips (61); research/t374-failure-classification.md. Scopes of 3.75-3.77 amended; new tasks N1-N8 proposed.

PATTERN: tooling - devenv/triage.py 'other' under Skips is the skip-reason fallback, not a failure class; failure classes alone sum to the fail count.

## 2026-12-03 - task 3.75 DONE

- Build leftovers: multi-URL digest, lookaside basic auth, Macros.items, many test-side fixes. f312a26ee. 'Running policy' progress change rejected by the user (harness fix in 3.82).
  Run tmp/baseline-20261203-t375: 2635 pass / 128 fail / 69 skip (t371 2598), 3 flakes.

PATTERN: py3-port - 2to3 turned iteritems() into items(); on a dict subclass with its own iteritems (Macros) that bypasses the override. Define items() on such subclasses.
PATTERN: testing - Fedora usrmerge: /usr/sbin links to bin and is ahead on PATH, so util.checkPath returns /usr/sbin/<prog>; path fixtures must cover both.
PATTERN: testing - Python 3.14+ accepts `except A, B:` (PEP 758), so ast.parse no longer catches Py2 `except X, y`; check the source segment.

## 2026-12-03 - task 3.76 DONE

- Network: util.rethrow double wrap, wsgi stand-in de-chunking, harness mock on TestCaseWithWorkDir, test bytes fixes. b06c8f324.
- Entitlement key listing returns stored text (user approved). c456c83df.
  Run tmp/baseline-20261203-t376: 2653 pass / 110 fail / 69 skip (t375 2635), 0 regressions.

PATTERN: py3-port - Py2 `raise cls, instance` re-raised the instance; a mechanical `raise cls(instance)` wraps it twice. Re-raise the value.
PATTERN: testing - The harness 'test' user has canMirror (sqlharness), unlike upstream; tests about non-mirror visibility must clear it.

## 2026-12-03 - task 3.77 DONE

- Arch-specific tests follow the host arch via conary_test/archhelp.py; x86 multilib tests skip with arch-named reasons. 8a8dd1c7d.
  Run tmp/baseline-20261203-t377: 2685 pass / 76 fail / 71 skip (t376 2653 / 110 / 69), 1 flake.

PATTERN: testing - Keep per-arch expectations as literals in one table (conary_test/archhelp.py); never derive expected values from use.Arch or cfg.buildFlavor, or the assertion becomes a tautology.
PATTERN: testing - ELF32 x86 fixture tests can run on aarch64 with overrideBuildFlavor('is: x86'): policy filters ELF deps by build flavor, not host.
PATTERN: tooling - Twice now a baseline was started with `&` in a foreground Bash call; always use the run_in_background flag for devenv/conary_test_baseline.sh.

## 2026-12-03 - task 3.78 DONE

- URL credentials decoded once on Py3; entitlement generator errors reach stderr; binary script output via sys.stdout.buffer. a5a44f7db.
  Run tmp/baseline-20261203-t378: 2691 pass / 70 fail / 71 skip (t377 2685), 0 regressions.

PATTERN: security - Test credential handling at the header that goes on the wire (basicAuth(URL.parse(url).userpass)), not only the parser.
PATTERN: py3-port - In a forked child under pytest capture, sys.stderr is not fd 2; write diagnostics to os.fdopen(2, closefd=False) and flush before os._exit.

## 2026-12-04 - task 3.79 DONE

- Local DB: read-only probe, legacy id migrations, GC-cycle release of UpdateJob, bytes link-group marker. be80a59c7.
  Run tmp/baseline-20261204-t379: 2697 pass / 64 fail / 71 skip (t378 2691), 1 known flake.
- User decision: no old Python 2 deployments exist; skip Py2-era upgrade paths.

PATTERN: py3-port - A frame holding its own traceback (or a saved exception wrapping it) is a reference cycle freed only by the cyclic GC on Py3; objects with __del__ that close shared resources then run at arbitrary points. Test with gc disabled and weakref.
PATTERN: sqlite - BEGIN IMMEDIATE succeeds on a read-only file; probe writability with a no-op write (PRAGMA user_version=<read value>) and roll back.
PATTERN: sqlite - Columns declared BINARY have NUMERIC affinity, so legacy TEXT-class ids stay TEXT; read with CAST(col AS BLOB) and key updates on the rowid.

## 2026-12-04 - task 3.80 DONE

- devenv installs cvs, mercurial, subversion and perl-CGI; vercontroltest and the perl requires tests pass. c7fefecc6.

## 2026-12-04 - task 3.81 DONE

- Trove-script tests use an opt-in fakeChroot; rpm 6.1 scriptlet wording; PreScriptError text. 716c77fdf.
  Run tmp/baseline-20261204-t381: 2705 pass / 56 fail / 71 skip (t379 2697); sigtest testSignTrove hash-order crash surfaced.

PATTERN: testing - cap_sys_chroot on the container's python makes real chroot succeed; tests written for a faked chroot (host-absolute script paths under mimicRoot) need fakeChroot.

## 2026-12-04 - task 3.82 DONE

- Stable build requirement order (user accepted); harness CR collapse; Py3 stdlib drift and order expectations; fixture key re-issued. 47d6bddb7.
  Run tmp/baseline-20261204-t382: 2727 pass / 34 fail / 71 skip (t381 2705), 0 regressions.

PATTERN: py3-port - Python 3.13 strips docstring indentation at compile time; code that re-indents __doc__ (cvc explain) changes output.
PATTERN: testing - Re-issue an expired fixture key's self-signature (gpg --quick-set-expire <fpr> 60y in a throwaway GNUPGHOME) keeps the fingerprint; 80y overflows gpg's 32-bit offset.
PATTERN: py3-port - A list built through set() and back (buildRequires merges) changes order run to run; use dict.fromkeys for an ordered union.

## 2026-12-04 - task 3.83 DONE

- Unexplained failures root-caused: tag handler output and child errors, multitag tagInfo, assertRaises traceback cycle, rpm 6.1 fixture differences, info-package install order. e204943d1.
  Run tmp/baseline-20261204-t383: 2735 pass / 26 fail / 71 skip (t382 2727), 0 regressions.

PATTERN: py3-port - Py2 `print x,` added no space after a trailing newline (softspace); a mechanical print(x, end=' ') always adds one.
PATTERN: py3-port - Forked children must write diagnostics to fd 2 (os.write), not sys.stderr, which may not be fd 2.
PATTERN: testing - rpm 6.1 rejects old fixture RPMs at ts.run() (arch, no digest) though ts.check() passes; filter IGNOREARCH|VERIFY as the capsule code does.

## 2026-12-04 - task 3.84 DONE

- Bytes/str and ordering leftovers: metadata text, showfile output, StreamCollection equality, exploder and VersionSequence order, utiltest fd isolation. 579cdd759, 1027726cf.
  Run tmp/baseline-20261204-t384: 2757 pass / 4 fail / 71 skip (t383 2735 / 26). After 1027726cf: 2 known out-of-scope failures left (sqldbtest testVersion20Migration: Py2 db; netclienttest testUpdateUsesCache2: harness 127.0.0.1).
- Planned queue 3.67 to 3.84 complete (start of batch t369: 2507 pass / 237 fail).

PATTERN: py3-port - Python 3 dict comparison reuses stored key hashes; a stream mutated after being used as a dict key compares unequal to a thawed copy.
PATTERN: testing - pytest drops duplicate path arguments; running a module twice in one process needs --keep-duplicates.
PATTERN: bytes/str - Decode streamed bytes with an incremental decoder; fixed-size chunks split multibyte characters.

## 2026-12-04 - task 3.85 DONE

- Verify gap tests: update.py job order and re-raise, script binary stdout. 442f5d3cf. Found script bugs recorded in Later.

## 2026-12-04 - task 3.86 DONE

- Emulated amd64 run of the 3.77 modules: 832 pass / 18 skip / 5 fail; 3.77 conversions hold on x86_64; 5 x86_64-only findings recorded. Native rebuilt.

PATTERN: tooling - For an emulated amd64 check, clean and rebuild conary/lib, conary/lib/ext and conary_test inside DEVENV_PLATFORM=linux/amd64 devenv/run, run, then clean and rebuild natively (tmp/t386-run.sh).

## 2026-12-04 - task 3.87 DONE

- isoinfo runs without a shell for ISO sources (sweep finding). 3ddd77284.

PATTERN: security - Pass archive/ISO paths and member names to external tools as argv lists; a quoted shell string breaks on a quote in the name.

## 2026-12-04 - task 3.88 DONE

- Archive extraction contained: ISO entries and rpm header dirs checked with _checkInside, cpio gets --no-absolute-filenames, archive paths and the deb member name shell-quoted. tar, deb and zip shown safe by tests. e24e8da41.

PATTERN: security - Containment checks compare realpath(root) to realpath(root/name), never the raw root, so symlinked parents do not break normal archives.
PATTERN: security - SourceError does msg % args: pass archive or entry names as arguments, never concatenate them into the message.
PATTERN: tooling - GNU cpio 2.15 refuses '..' members by default but keeps absolute paths under -iumd; --no-absolute-filenames closes that.
PATTERN: testing - A shell-injection marker must be the exact file the injected command creates, or the assertion can never fail.

## 2026-12-04 - task 3.89 DONE

- Lookaside credentials unquoted once: split the raw URL, then decode path, query and fragment. f0eccf264.

PATTERN: testing - Pin unchanged behaviour with literal values captured from HEAD in the container, never values recomputed by production code in the test.

## 2026-12-04 - task 3.90 DONE

- StreamCollection.rehash after signature blocks change in place. 7ed9d1bad.

PATTERN: py3-port - A dict keyed by a mutable stream needs rehash after the member changes; rebuild in place and outside any loop over the dict.

## 2026-12-04 - task 3.91 DONE

- CHANGESET computed in conary/Makefile, explain docstrings normalised, softspace leftovers fixed. 525f24f63.

PATTERN: py3-port - Python 3.13+ dedents docstrings at compile time; normalise docstrings at the source before formatting so output does not depend on the interpreter.
PATTERN: py3-port - Py2 'print x,' left no space after text ending in \r or \n and dropped a pending space at the newline; print(..., end=' ') does neither.

## 2026-12-04 - task 3.92 DONE

- Archive scripts and dumpcontainer work on Py3. 97e3f29bd. 3.90 rehash test made seed-independent: ed0639b63.

PATTERN: testing - A stale-hash 'in' miss on a small dict is seed-dependent (slot collision); assert dedupe of an equal member instead, which compares stored hashes first and fails on every seed.
PATTERN: testing - The dev container has a bare python; a test proving a script does not call it needs a failing python stub first on PATH.

## 2026-12-04 - task 3.94 DONE

- VCS and patch commands quoted; extraction pipelines checked per stage; plain data.tar deb. be77a1bb5.

PATTERN: tooling - os.popen close() reports only the last pipeline stage; run stages as a Popen chain and check each, tolerating SIGPIPE upstream.
PATTERN: security - Expand recipe macros in a command template first, then interpolate shlex.quote'd values; quoting first breaks on a '%' in a value.

## 2026-12-04 - task 3.95 DONE

- Lookaside proxy auth registers the proxy URL's own credentials; ECONNRESET retry reads err.errno. 3c2d65bc4.

PATTERN: py3-port - OSError is not unpackable on Python 3 ('num, msg = err' raises TypeError); read err.errno.

## 2026-12-04 - task 3.93 DONE

- x86_64-only failures: 2 emulation artefacts (tar ENOSYS), capsuletest binary md5 + rpm lua output flush, flavor-preference version order. 7a631f98c.

PATTERN: tooling - The emulated amd64 devenv's GNU tar fails with ENOSYS; check plain tar before blaming conary for an amd64-only extraction failure.
PATTERN: py3-port - rpm 6 runs lua scriptlets in-process; their io.write stays in the C stdio buffer when stdout is a pipe until fflush(NULL).
PATTERN: testing - A test that returns early on the wrong arch passes vacuously; check durations (0.01s) before trusting a native pass.

## 2026-12-04 - baseline after follow-ups 3.88-3.95

- tmp/baseline-20261204-t395: 2759 pass / 2 fail / 71 skip (t384 2757 / 4). 2 fail -> pass (cooktest testCookPromotesMetadata, packagepolicytest testSetDescription: fixed by 1027726cf after t384), 0 pass -> fail. Remaining 2 are the known out-of-scope sqldbtest testVersion20Migration and netclienttest testUpdateUsesCache2.

## 2026-12-04 - norman import: RPM capsule boot proof

- PRD prds/backlog/prd-rpm-capsule-boot-proof.md imported as Phase 4, tasks 4.1-4.11 (user split capsule commit and group install into two tasks each). Decisions recorded in the PRD header.

## 2026-12-04 - 4.1 devenv support, 4.2 zstd payloads (parallel, worktrees n41/n42)

- Workflow isolation created worktrees from the default branch garnet (Py2 tree); both workers stopped BLOCKED with no changes. Rerun in orchestrator-made worktrees from py3 (.claude/worktrees/n41, n42).
- 4.1 DONE (advisor MINOR): devenv/run first-arg --root, /distro mount (CONARY_DISTRO_SRC), conary-distro-build volume at /build (root one-shot chown on creation, volume removed if chown fails), Dockerfile +dosfstools mtools e2fsprogs util-linux dracut dnf5-plugins, README, devenv/test_run.sh 15 cases (9 failed first; mutation-checked --root shift and chown). Orchestrator fix: unsafe-path case now creates $TMP/a:b so only the character check can fire. Logged: no test for volume creation/rollback when the volume already exists; absent default conary-distro is silent (policy prints a note).
- 4.2 DONE (advisor MINOR): rpmhelper zstd branch via `import compression.zstd as _zstd` + ZstdFile; 4 py3tests (rpmbuild-built zstd and gzip fixtures vs rpm2cpio, hidden module, unknown compressor), mutation-checked; capsule modules identical to t395. Orchestrator fix: unknown-compressor test uses BytesIO instead of an unclosed /dev/null. Manual cook of which-2.25-2.fc45.aarch64 produced which:rpm capsule.
- Found: source._extractFilesFromRPM cpio -f skip list hits E2BIG on Fedora filesystem rpm (noted on 4.5).

PATTERN: tooling - Workflow isolation: 'worktree' branches from the default branch (garnet), not the current branch; for py3 work create worktrees from py3 yourself and pass their paths.
PATTERN: tooling - A fresh worktree needs make -C conary constants.py, make -C conary/lib, make -C conary/lib/ext and make -C conary_test, and CONARY_POLICY_SRC=/Users/stokvis/dev/lhaig/conary-policy (no sibling checkout) for py3tests and pkg_smoke.
PATTERN: testing - rpm2cpio zero-pads after TRAILER!!!; compare a payload stream as an exact prefix plus NUL remainder.
PATTERN: py3-port - Inside a function, `import pkg.sub` binds local `pkg`; use `import pkg.sub as _x`. `from pkg import sub` ignores sys.modules['pkg.sub']=None when the attribute is cached, so hiding tests need the aliased import.
PATTERN: testing - A negative-path test given a nonexistent path cannot tell an early check from a later one; create the path so only the check under test fires.
PATTERN: tooling - Hand cooking with cvc needs a cfg with policyDirs, defaultMacros, buildFlavor is: aarch64, an archDirs dir without config/arch/Makefile, and --unknown-flags.
PATTERN: tooling - macOS sed -i takes the next arg as a backup suffix; use python or perl in scripts.

## 2026-12-04 - 4.3 conary-distro repo and pinned RPM set

- DONE (advisor MINOR). conary-distro 17a4767: roots.txt (PRD roots, Conary runtime needs derived by ldd and import grep, boot extras), fetch-rpms.sh, closure.py (offline requires/conflicts check incl. rich deps, rpmlib from rpm --showrc, rpm ts.check oracle), manifest.py, 128 tests. 220 RPMs, 182 MB (PRD guessed 250-400 / 400-800 MB). Largest: kernel-modules-core 57 MB, kernel-core 25 MB, python3-libs 11 MB.
- Orchestrator fixes: cleanup trap also removes manifest.tsv.new/.pending; new test that the reported NEVRA carries the epoch (mutation hard-coding epoch 0 now fails).
- Logged, not fixed: oracle comparison is bool-only (both report problems but different ones goes unflagged); rich Conflicts not evaluated by closure.py (ts.check covers them).

PATTERN: tooling - dnf5 download --resolve --alldeps on an empty installroot downloads every provider of a capability (conflicting pairs); use --installroot ... install --downloadonly -y --setopt=destdir for a single-provider closure.
PATTERN: tooling - dnf5 --arch takes one value; an installroot gets an empty rpmdb once dnf runs, so assert rpm --root R -qa is empty instead.
PATTERN: py3-port - rpm.ds((name, flags, evr), tag).Compare(other) gives rpm's own range semantics in the python bindings.
PATTERN: tooling - /tmp in a devenv/run container is per run; keep state on /build or /distro/work.
PATTERN: tooling - Fedora kernel-core hard-requires dracut; any complete closure contains it.

## 2026-12-04 - 4.4 capsule recipe generator

- DONE (advisor MINOR). conary-distro c55c201: capsules.py (conary_version, conary_name, class_name, check_collisions, render_recipe, generate), make-capsules.py WORKDIR. Conary version chars from versions.Revision: [A-Za-z0-9] and ()+,.;_~; loadrecipe rejects '-'. Mapping: [A-Za-z0-9._+~] unchanged, '^' -> '_', else reject. Names unchanged if they start alnum and avoid info-/group-/fileset-; class names Rpm_ + _%02x escape. rpm hard-linked next to the recipe, sha256-verified. Cooked libstdc++ and libpsl to changesets.
- Orchestrator fix: per-field check_entry/render_recipe tests (release, arch, epoch, sha256), mutation-checked (removing the release check fails 5 cases); README failure format matches the repr output. Logged: header comment uses %s after check_entry (validated first, now tested).

PATTERN: tooling - cvc cook has no --output-dir; the .ccs lands in the cwd, so cook from a scratch dir.
PATTERN: tooling - py_compile leaves __pycache__ next to recipe files; compile in memory, since recipe dirs get committed.
PATTERN: testing - A rejection test whose input also fails a later check (missing file) passes without the check under test; give it otherwise-valid input and match the specific message.

## 2026-12-05 - 4.5 commit and cook every capsule

- DONE (advisor MINOR). conary-distro c6d23d6; conary fix commit below. 220 capsules committed and cooked to localhost@bootstrap:fc45 (SQLite, /build/bootstrap, 196 MB), 558 s; rerun skips all in 1 s; kill/resume, broken recipe, port-in-use covered by slow e2e tests (243 conary-distro tests).
- Conary fixes (py3tests first, mutation-checked): source._extractFilesFromRPM skip patterns via cpio -E pattern file, subprocess.Popen with errno in the error, newline names refused (test_source_rpm_cpio_argv.py, 7); addCapsule ghost regular file with children treated as a directory (test_source_rpm_ghost_parent.py, 3). sourcetest 54, cookrpmcapsuletest 26+1 skip, capsulepolicytest 21: same as t395. py3tests 2346.
- capsules.py now emits clearBuildReqs() and a glibc postin WarnScriptSharedLibrary exception.
- Dependency proof: conary update fedora-release into an empty root fails naming fedora-release-common:rpm and 7 more; --resolve resolves but rpm ts.run fails NOKEY (4.8).
- Cook warnings: 44406 lines, 32414 of them kernel() hash-format dep warnings.
- Orchestrator: README notes resume keys on name=version only (recipe change at same version needs a reset).
- Logged, not fixed: ghost-parent path recorded as S_IFDIR in Conary while rpm says regular ghost (watch verify in 4.8); cpio pattern matching is O(members x patterns) (filesystem 14 s); unchanged-set test lacks symlink and '[' cases; util.excepthook/formatTrace/BoundedStringIO TypeError hides tracebacks (py3 bug).

PATTERN: tooling - set -e is ignored inside a function called from `if !`; chain steps with || return 1, and verify the end state against the manifest.
PATTERN: py3-port - os.fork + print + os._exit loses the message; subprocess.Popen raises OSError with the real errno in the parent.
PATTERN: py3-port - Fedora filesystem rpm has %ghost regular files with children; treat them as directories.
PATTERN: tooling - Capsule recipes need clearBuildReqs(); glibc postin needs a WarnScriptSharedLibrary exception.
PATTERN: tooling - cvc progress uses \r; split logs on \r too before counting warnings.
PATTERN: py3-port - rpm 6.1 ts.run reports NOKEY for Fedora-signed rpms even with _RPMVSF_NOSIGNATURES on the TransactionSet.

## 2026-12-05 - 4.6 Conary as a source-built package

- DONE (advisor MINOR). conary-distro b360704: recipes/conary/conary.recipe (@VERSION@/@CHANGESET@ rendered into work/conary), commit-conary.sh (version <Makefile VERSION>_git<12 hex>, gzip -n tarball byte-identical across runs, skip when cooked), check-conary.sh (requirement -> provider report, site-packages owned by python3-libs:rpm, ccs2tar smoke), conary_state.py, resolve_deps.py. 295 conary-distro tests.
- Fixes in conary-distro: repo.sh copies config/components/{base,invariant} (else everything lands in :runtime); repo_cvc puts /usr/bin before /usr/sbin (python dep policy takes the interpreter from PATH; F45 lists /usr/sbin first -> file: /usr/sbin/python3); Config exceptions for binary keyrings.
- Orchestrator fixes: dead loop in resolve_deps.resolve, recipe comment script name, README pyflakes list, dropped-deps test now matches each DROPPED dep against the recipe's exceptDeps regexes (mutation: dropping the perl exception fails it).
- Logged: check-conary.sh has no automated test (manual run reproduces 144/144); resume keys on version only.

PATTERN: tooling - F45 container PATH lists /usr/sbin before /usr/bin; Conary python dep policy takes the interpreter from PATH.
PATTERN: tooling - Capsule troves provide soname:, python: and file: deps, so a source-built trove's automatic requirements resolve against them.
PATTERN: tooling - cvc componentDirs needs config/components/base and invariant subdirectories.
PATTERN: tooling - The scratchpad dir is not visible in the devenv container; put helper scripts under the bind-mounted work/ dir.

## 2026-12-05 - 4.7 group recipe (blocked) and 4.7a Conary capsule dependency fixes

- 4.7 first run BLOCKED (conary-distro 6552486 committed: group_state.py, commit-group.sh; GroupRecipe autoResolve=False, depCheck=True, checkPathConflicts=True; recipe generated into work/). 26 unresolved deps on 12 capsules plus a /usr/bin/rpm2cpio path conflict. User chose: fix in Conary; remove rpm2cpio from conary.
- 4.7a DONE (advisor MINOR). Conary c98f9881e, 6bab315bd; conary-distro 8878785. Causes: rich deps emitted as literal rpm: names (rpm 6.1 sets no RICH flag bit; detect leading '('); loader never provided the synthesized Linux flag; noProvDirs blocked soname provides under libexec; capsule bare soname vs dir-qualified provide (user accepted bare-soname provide for private capsule libraries); python requires kept __pycache__ (py3 gap); capsule import scanning added pytest etc.; file: provides only for bindirs (krb5 crypto-policies /etc symlink). Requirer-side soname drop was tried and discarded (broke capsulepolicytest.testRPMCapsuleDepCulling).
- Orchestrator fixes: soname tests use m.contents['soname'] not the provides list; check-conary.sh rpm2cpio check captures the listing (grep -q + pipefail SIGPIPE could hide a match). Re-cooked conary at 6bab315bd: check 144/144, group 221 members.
- Logged: test_provides_libexec_soname and test_capsule_etc_file_provides build binDirs/sysconfDirs by hand instead of through preProcess.

PATTERN: py3-port - rpm 6.1 sets no RICH flag bit on rich deps; detect them by the leading '(' (rpmdsIsRich).
PATTERN: testing - Run the affected conary_test modules after every redesign of a policy change; per-test junit diff caught a broken x86_64 fixture.
PATTERN: tooling - grep -q at the end of a pipe under pipefail can make the producer die of SIGPIPE and the if treat a match as a miss; capture first or grep >/dev/null.
PATTERN: py3-port - GroupRecipe is an imageGroup, so autoResolve defaults True and skips the depCheck closure; set autoResolve = False and depCheck = True for a real check.
PATTERN: tooling - commit-conary.sh archives HEAD; uncommitted Conary fixes reach capsule/group cooks (live tree) but not the conary package.

## 2026-12-05 - 4.8 group install into an empty root

- DONE (advisor MINOR). conary-distro a12290d + 7c5e90b; Conary 507a86bdf, 2971c7a4d. install-root.sh installs group-bootstrap into /build/root with dependency checks on (no --no-deps/--resolve) in 17 s; 664 MB; checks: 222 troves, rpm -qa equals the manifest, conary verify only accepted differences (25261 %ghost from rpmdb FILEFLAGS, passwd/group/shadow/gshadow, gconv-modules.cache, /var/lib/dhcpcd host-gid lookup), root/sshd/systemd-* users, chroot conary --version 2.5.9 and query 222.
- Conary fixes: util.genExcepthook traced into bytes BoundedStringIO (TypeError hid every traceback); rpm 6 verifies signatures against the target root's keyring, so --root installs now use the host keyring (verification stays on; trust change: the signing key must be in the host rpmdb); capsule transactions set _install_langs=all and _excludedocs=0 before creating the TransactionSet (the container image's en_US setting dropped ~29000 files).
- Orchestrator: README count 222; re-cook showed install-root.sh (root) re-created repo config dirs as root and broke the uid-501 stages: repo_render_config now chowns etc/ and home/ back to $BOOT's owner (test + mutation), volume repaired, conary 2.5.9_git2971c7a4d5a1 and group fc45_fc74b9d75d9d re-cooked, root reinstalled: all checks pass, nothing root-owned outside logs.

PATTERN: py3-port - rpm 6 verifies signatures against the transaction root's keyring (%_pkgverify_level=all); vsflags do not change it.
PATTERN: py3-port - rpm reads %_install_langs and %_excludedocs when the TransactionSet is created; set macros before it, delMacro restores.
PATTERN: tooling - The Fedora container image sets %_install_langs en_US; rpm transactions there drop locale and man files.
PATTERN: testing - conary verify on rpm capsules reports every %ghost as Del/Mod; classify against the rpmdb FILEFLAGS, not globs.
PATTERN: tooling - A stage run as root on a shared volume must hand re-created files back to the volume owner, or the non-root stages break.

## 2026-12-05 - 4.9 GPT disk image

- DONE (advisor MINOR). conary-distro ca2a337. make-image.sh ROOT IMAGE [SIZE]: staging copy, root's dracut in chroot (--no-hostonly, virtio_net and vfat added; virtio_blk/pci and ext4 built in), sfdisk GPT (ESP 512 MiB + root aarch64), mkfs.vfat -i + mmd/mcopy, mkfs.ext4 -U -d, dd into the image, copy to work/image.raw owned by /build's owner. 9 checks; rebuild after orchestrator changes: 79 s, all pass.
- Orchestrator fixes: 4 surviving mutations now covered (partition overlap, entry console/selinux, vfat id lowercase, size headroom; each mutant fails a test); root-unchanged manifest includes mtime; caps.before vs caps.after compared. Reviewer's OUT_DIR owner suggestion not taken: under devenv/run --root, stat on the /distro bind mount reports 0:0, so /build's owner is the right source.
- Exploratory boot: edk2 -> systemd-boot -> kernel -> initramfs -> root -> login prompt in ~6 s; systemd-logind failing (for 4.10); cloud-init cannot restart networkd or set hostname without a datasource; sshd keygen ran on first boot.

PATTERN: tooling - The dev container's zstd binary does not match its libzstd; its lsinitrd and dracut --sysroot fail; use the root's dracut/lsinitrd in a chroot.
PATTERN: tooling - Under devenv/run --root, stat on a /distro bind-mounted path reports 0:0; take ownership from /build.
PATTERN: tooling - sfdisk rounds an unsized last partition down to a MiB; allow up to 2047 sectors before the backup GPT.
PATTERN: tooling - The macOS bind mount does not keep sparse copies sparse.
PATTERN: tooling - /build/root/dev/null is a regular file (capsule payload); chroot work needs a real /dev/null in a staging copy.

## 2026-12-05 - 4.10 boot checks in QEMU and Lima

- DONE (advisor MINOR). conary-distro ad95bc0. Diagnosed logind: "Failed to connect to system bus" (no D-Bus: systemd only Recommends it). Added roots dbus-broker and systemd-pam; full pipeline rerun twice; 225 troves. QEMU 14 s to OK then poweroff; Lima vz ~10 s with limactl shell conary query = 225; user's Lima instances untouched; FAIL, wrong-count and timeout paths demonstrated (exit 1, 1, 124).
- Orchestrator fix: the selftest captured conary stderr into the count (a warning would hide a missing trove); now stdout only, with stub-driven tests of count, FAIL paths and poweroff-only-with-credential (5 mutants all caught); image rebuilt and both runners re-passed.

PATTERN: tooling - A no-weak-deps closure of systemd needs dbus-broker and systemd-pam as explicit roots for logind and user sessions.
PATTERN: tooling - Fedora's 90-default.preset disables systemd-networkd; enable it in the image staging tree.
PATTERN: tooling - Lima vz's serial log is hvc0: use console=hvc0 console=ttyAMA0 so /dev/console works under vz and QEMU virt.
PATTERN: tooling - SMBIOS type 11 io.systemd.credential strings become system credentials; ImportCredential= gives a QEMU-only switch vz never sets.
PATTERN: tooling - An EXIT trap runs after a function's locals are gone; with set -u keep trap state in globals.
PATTERN: testing - A generated shell script needs behaviour tests with stub commands, not substring checks.

## 2026-12-05 - 4.11 one-command proof; Phase 4 complete

- DONE (advisor MINOR). conary-distro a1e73ba. run-proof.sh: 9 stages, PASS/FAIL with 40-line tail, --from/--only/--clean, ALL STAGES PASSED only for a full run. Audit fixes: commit-conary recipe via .part; /build/root.ok written after install-root's checks, make-image refuses the default root without it. Clean run from an empty work/: 618 s (repo 515 s).
- Orchestrator fixes: root_ok_needed helper with a table test for the default-root rule (mutation caught); run-proof creates a missing work/ (mutation caught); 597 tests; `run-proof.sh --from image` passed for real.
- Baseline tmp/baseline-20261205-p4: per-test outcomes identical to t395 (2759 passed, 71 skipped, 2 known failures).
- Phase 4 closed; PRD moved to done/ with an Outcome section (trust change, staging deviation, added roots).

PATTERN: testing - subprocess.communicate() closes stdin; to prove a script redirects stdin from /dev/null, hold an os.pipe write end open.
PATTERN: tooling - A tree built in place needs a completion marker outside it, cleared first and written last; consumers refuse without it.

## 2026-12-06 - Branches renamed to main

- User decision: conary and conary-policy work moves to `main` (fast-forward of py3; garnet/master kept as upstream history); py3 deleted in both, py3-port-wip deleted (was efb990dd696a). conary-distro to get a private GitHub repo.
- The broker token cannot change a repository's default branch or create repositories (GitHub "Resource not accessible by integration"); the user does those in GitHub.

## 2026-12-06: Phase 5 imported (hosted repository server)

PRD prds/backlog/prd-hosted-repository-server.md (US-001..US-007, FR-1..FR-13), 10 tasks 5.1-5.10. User decisions: local Lima VM `conary-repo`, gunicorn + nginx, PostgreSQL, done = boot proof through the hosted repo; label kept, source tree on PYTHONPATH, no anonymous read, 40 GiB. Container change for 5.1 (postgresql-server, python3-gunicorn, nginx) approved at import.

## 2026-12-06: 5.1 devenv packages and PostgreSQL harness mode

Files: devenv/Dockerfile (postgresql-server, python3-gunicorn, nginx; user-approved), devenv/check.sh, testharness/testutils/sqlharness.py, py3tests/test_testharness_sqlharness_pg.py (20 tests). Versions: PostgreSQL 18.3, gunicorn 23.0.0, nginx 1.30.8. Review MINOR; orchestrator applied sql.Identifier quoting and kill-leftover-postmaster on failed start (mutation-checked). py3tests 2467 passed, pkg_smoke passed.
PATTERN: testing - In a container with no init, an orphaned postmaster becomes a zombie under PID 1, so os.kill(pid, 0) still succeeds; treat state Z in /proc/PID/stat as gone.
PATTERN: tooling - BSD sed -i on macOS needs an explicit suffix; a failed sed mutation silently tests the unmutated file. Mutate with python and confirm the failure.
PATTERN: tooling - In the Fedora 45 container initdb, pg_ctl, postgres, gunicorn and nginx live in /usr/sbin (/usr/bin symlinks to it).
PATTERN: tooling - dbstore connect strings cannot express a unix socket host; the PostgreSQL harness uses 127.0.0.1:port TCP.

## 2026-12-06: 5.2 PostgreSQL driver on Python 3

Files: conary/dbstore/{postgresql_drv,psycopg2_drv,pgpool_drv,base_drv}.py, py3tests/test_dbstore_postgresql.py (26), py3tests/test_imports.py (dropped stale pgsql allowed failures). dbstoretest 31/31 on PostgreSQL and sqlite. Review MINOR; orchestrator added the err_code/__cause__ test (mutation-checked). py3tests 2493 passed, compile gate clean.
PATTERN: tooling - devenv/run does not forward host environment variables; use `devenv/run env VAR=value cmd`, or a test mode silently runs on the default.
PATTERN: py3-port - psycopg2_drv _row re-encoded every column with BaseCursor.encode (str -> bytes on Py3); match sqlite_drv encode/decode.
PATTERN: bytes/str - Register the BYTEA-to-bytes typecaster per psycopg2 connection, never globally, so rows match sqlite BLOB semantics.
PATTERN: testing - schema.loadSchema(doMigrate=True) re-runs createSchema; an idempotence test needs catalog snapshots plus a createSchema-must-not-run assertion.
PATTERN: testing - py3tests/test_imports.py ALLOWED_FAILURES asserts listed modules still fail; fixing an import drops the entry in the same change.
PATTERN: testing - An uncommitted DDL mutation is rolled back by the test's own rollback and passes vacuously; commit the mutation.

## 2026-12-06: 5.3 known PostgreSQL bytes bugs

Found and fixed: psycopg2 2.9 copy_from() quotes identifiers, so every commit failed on PostgreSQL (tmpNewPaths); _bulkload uses COPY via copy_expert with an identifier check. The listed netserver/netauth/transport bugs were already fixed and are now pinned on both backends; migrate.py 15.6/17.2 paths unreachable at schema 18. Files: conary/dbstore/psycopg2_drv.py, py3tests/test_dbstore_postgresql.py, test_netserver_pathids.py, test_netauth_entitlements_pg.py. py3tests 2500 passed. Review MINOR.
PATTERN: py3-port - psycopg2 2.9 copy_from() quotes table/column names; unquoted mixed-case temp tables fold to lower case. Use COPY ... FROM STDIN with copy_expert.
PATTERN: testing - A server test in a harness-selected backend must assert the backend it ran on, or a fallback to sqlite passes vacuously.

## 2026-12-06: 5.4 server suites on PostgreSQL

23 modules (acltest, dbstoretest, entitlementtest, repositorytest/ incl. netrepostest/) on sqlite and PostgreSQL from the same tree: no PostgreSQL-only failures; only changelogtest testChangeLogTable skips on PG by design. No production change. dbstoretest testUTF8 moved off the stale CONARY_REPOS_DB selector. Review MINOR.
PATTERN: testing - Matching sqlite/PostgreSQL tables can mean PG was never used; prove the backend with a sentinel (harness type and each server's reposDB.driver) before trusting the comparison.
PATTERN: testing - conary_test branches on os.environ CONARY_REPOS_DB are stale; the selector is CONARY_TEST_DB, so branch on db.driver.

## 2026-12-06: 5.5 WSGI under real gunicorn

conary/server/wsgi_dispatcher.py bytes bodies; py3tests/test_wsgi_dispatcher_bytes.py (12), test_wsgi_gunicorn.py (5, both backends). Finding: concurrent commits on PostgreSQL race on Dirnames/Basenames (dirnames_uq) unless serializeCommits True; decision needed from the user before the hosted config (5.7). Review MINOR.
PATTERN: testing - A str WSGI body only shows as an AssertionError in gunicorn's error log; assert the log is non-empty and has no Traceback.
PATTERN: testing - wsgi_hooks repos-error-*.txt files land in the system temp dir under gunicorn; scan /tmp by mtime, not the configured tmpDir.
PATTERN: testing - The dispatcher looks up the vhost file by Host; name it after the URL host (127.0.0.1), not the serverName.

## 2026-12-06: 5.5a race-safe commits on PostgreSQL

User decision: fix the race, keep serializeCommits False. Commit retried on PG unique violations (driver flag retryUniqueViolations), PG deadlock/serialization codes mapped to DatabaseLocked. Files: conary/dbstore/{base_drv,psycopg2_drv}.py, conary/repository/netrepos/{netserver,fsrepos}.py, py3tests/test_commit_race_pg.py (new), test_dbstore_postgresql.py, test_wsgi_gunicorn.py. Review MINOR; orchestrator added the exhaustion traceback. Open: FilePaths, LabelMap, FlavorMap, shared Provides/Requires have no unique index.
PATTERN: testing - Reproduce a lost race deterministically: pause the real method after its uncommitted insert, detect the other session blocked via pg_stat_activity wait_event_type = Lock, then release. No sleeps, no copied SQL.
PATTERN: py3-port - PostgreSQL deadlock 40P01 was mapped to CursorError, so Conary's DatabaseLocked retry never fired on PG; map 40P01/40001 to DatabaseLocked.
PATTERN: testing - Audit unique indexes with pg_indexes on a freshly reset harness DB; createIdTable adds *_uq indexes that schema.py does not spell out.

## 2026-12-06: 5.5b unique indexes on commit-path tables

conary/server/schema.py: FilePaths, LabelMap, FlavorMap unique indexes (fresh DBs, no version bump); Provides/Requires left unindexed with evidence. py3tests/test_commit_path_unique_pg.py (index presence, duplicate -> ColumnNotUnique, FilePaths race with and without the index). Review MINOR.
PATTERN: testing - pytest.mark.parametrize does not work on unittest-style rephelp classes; loop inside the test.
PATTERN: testing - Subclassing an imported test class re-collects its tests; borrow helpers by class-attribute assignment.
PATTERN: testing - Mutation-check a multi-line db.createIndex call by replacing it with a no-op; commenting out one line gives a syntax error, not a result.
PATTERN: py3-port - NULLs are distinct in UNIQUE indexes on sqlite and PostgreSQL; a unique key with a nullable column does not cover NULL rows.

## 2026-12-06: 5.6 TLS and auth behind nginx

Real nginx + gunicorn, admin-only repository, https URLs from forwarded headers, spoof-proof headers, loopback binds. Security fix in conary/repository/netclient.py: trustedCerts now reaches changeset upload, changeset download and file-contents fetches (were unverified). Open redirect in the new port-80 template fixed in review. User decisions: verify TLS by default (5.6a) and fix proxy upstream TLS (5.6b), both before the VM.
PATTERN: security - A trust setting passed to one transport may not reach the others; assert no 'trustedCerts' warning across a full commit/readback and mutation-check every call site.
PATTERN: tooling - nginx as non-root: set every *_temp_path, pid, -e and `access_log off` at http level (the compiled default path is opened otherwise).
PATTERN: testing - The Conary client tries only the first getaddrinfo address; loopback TLS tests use 127.0.0.1 with an IP SAN.
PATTERN: security - An nginx redirect built from $host echoes the client's Host header (open redirect); use a configured name.

## 2026-12-06: 5.6a TLS verification by default

conary/lib/http/connection.py: no unverified client context remains; empty trustedCerts uses the system CA store. conarycfg help text, NEWS.src fragment, conary_test fixture trust, py3tests updated. py3tests 2568 passed; conary_test https/opener modules unchanged per id. Review MINOR.
PATTERN: py3-port - On Python 3.15 + OpenSSL 4 in the container, ssl load_default_certs()/create_default_context() did not pick up SSL_CERT_FILE/SSL_CERT_DIR; load ssl.get_default_verify_paths().cafile/capath explicitly.
PATTERN: testing - Pin an empty system store (SSL_CERT_FILE/SSL_CERT_DIR at empty paths) in default-trust tests so the host CA bundle cannot change the result.

## 2026-12-06: 5.6b server outbound TLS trust

Server option trustedCerts wired to proxy upstream XML-RPC, proxy URL fetches, PUT forwarding and netauth external checks. py3tests/test_server_upstream_tls.py (28), each site mutation-checked. Review MINOR. Pre-existing open relay in proxy-only PUT forwarding logged under Later (hosted repo not proxy-only).
PATTERN: security - When wiring trust into N outbound sites, the right-CA test (CA not in the system store) is the one that catches a missing wire; the wrong-CA test passes either way.

## 2026-12-08: 5.6c proxy PUT relay closed

Proxy-only servers forward uploads only to URLs they handed out in a same-origin prepareChangeSet reply; everything else 403 with no outbound connection. do_PUT completes its response. py3tests/test_proxy_put_relay.py (54), proxytest testCommitThroughProxy end to end. Review MINOR. XML-RPC relay SSRF remains, reported.
PATTERN: security - An allowlist that WSGI workers must share goes on disk in a private 0700 directory (checked with lstat, owned by euid), not in memory: the harness forks per request and gunicorn runs several workers.
PATTERN: security - Validate a recorded URL against the origin the request actually went to, not just "seen before": an attacker-controlled upstream can return any URL.

## 2026-12-08: 5.6d proxy upstream allowlist

proxyAllowedUpstreams: a proxy contacts only listed upstreams (empty = none), checked before DNS/connect on every outbound path; file:// fetches refused in proxy mode. py3tests/test_proxy_upstream_allowlist.py (127), each site mutation-checked; real proxied commit still passes. Review MINOR.
PATTERN: security - Host globs must not apply to IP literals: '*.1' as a suffix match covers every address ending in .1.
PATTERN: process - Check a reviewer's "test was skipped" claim with -rA before acting on it; here the test had run and passed.

## 2026-12-08: 5.7 repo-vm.sh provisioning

conary-distro repo-vm.sh builds Lima conary-repo with PostgreSQL, gunicorn, nginx+TLS and an admin user; idempotent (second up 1.8 s, nothing changes). conary-repo left running at https://127.0.0.1:8443/conary/. extra/repos sysconfig fixed and a systemd unit added. Review MINOR.
PATTERN: deploy - Fedora SELinux: nginx -> gunicorn on a high port needs the port labelled http_port_t AND httpd_can_network_relay; the label alone still gives 502.
PATTERN: deploy - systemd EnvironmentFile does not accept `export`; gunicorn -u/-g only work when started as root.
PATTERN: deploy - A provisioning step that replaces code or app config must restart the app server; gunicorn max_requests respawns otherwise mix old and new code.

## 2026-12-08: 5.8 repo-vm deploy, secrets, container access

repo-vm.sh deploy (no-op when unchanged), admin password to work/repo-vm/ over stdout only, robust admin probe. devenv container reaches the VM at https://host.docker.internal:8443/conary/ with verified TLS; listener stays 127.0.0.1. Review MINOR.
PATTERN: deploy - Docker Desktop for Mac relays host.docker.internal to the host's loopback, so a 127.0.0.1-only forward is reachable from containers without exposing it on the LAN.
PATTERN: shell - In pipefail mode `printf | grep -q` can fail on SIGPIPE; feed grep with a here-string.

## 2026-12-08: 5.9 run-proof.sh hosted mode

run-proof.sh --repo hosted points the repo, conary, group and root stages at the VM over verified HTTPS; local default unchanged. Read-only check against the VM passed. Review MINOR; orchestrator added REPO_URL validation in lib/repo.sh and checked root can read the VM files.
PATTERN: shell - Validate any value written into a config file where it is written, not only in the caller; the library can be used directly.

## 2026-12-08: sweep of Phases 4 and 5 (invariants + comments)

Invariants: 47 enumerated across TLS/auth, proxy relay, database, distro operations; 28 kept and broken in throwaway worktrees.
swept 28: 26 guarded, 2 confirmed unguarded, 0 refuted, 0 could-not-break/stale.
- DB-6 (low): fsrepos.commitChangeSet's stderr message and traceback for a non-retried ColumnNotUnique (sqlite) can be removed with no test failing; the exception is still raised, only the server-log diagnostic is lost. Test would go in py3tests/test_commit_race_pg.py (capsys on the no-retry path).
- IR-1 (medium): install-root.sh clearing ROOT.ok before touching ROOT can be disabled with no test failing; test_install_root_clears_before_prepare_and_sets_after_checks only checks the script text, so `true || root_ok_clear` passes. A failed --force rerun would keep the old root.ok and make-image.sh would image a half-installed root. Test would run install-root.sh with a stale root.ok and a forced early failure.
Comments: conary scope had no task/requirement references; conary-distro had 16 in 12 files (US-/FR-/D-/task numbers), removed with the facts kept; long blocks are script usage headers and were left. Ratio 0.13. conary-distro 693 passed after the edits.

## 2026-12-08: 5.9a, 5.9b sweep gaps closed

IR-1: behavioural install-root.sh test (root-only) for the stale root.ok marker; DB-6: fsrepos stderr logging tests on the unretried and retried paths. Both mutation-checked.
PATTERN: testing - A text test that checks a script with str.index() passes when the call is neutralised (`true || cmd`); anchor to a line of its own or run the script.

## 2026-12-08: 5.10 hosted boot proof, Phase 5 closed

- run-proof.sh --clean --repo hosted: ALL STAGES PASSED, 836 s (fetch 72, repo 661, rest under 30 each). Both boots troves=225. nginx: 450 PUT + 449 GET to https://host.docker.internal:8443, no errors (only client-body buffering notices). --only repo re-run: 0 cooked, 223 skipped, 1 s.
- Baseline tmp/baseline-20261208-p5: identical per test to baseline-20261205-p4, plus testCommitThroughProxy (new in 5.6) passing: 2760 passed, 71 skipped, 2 known failures, no crashes.
- PRD moved to done/ with an Outcome section.

- 2026-12-08: user named the distro Warren (no distro or Foresight/rPath clash found on the web; trademark registries not checked). No renames made.

- 2026-12-10: conary-distro is now Warren: local checkout ../warren, devenv/run mounts ../warren by default (the Docker volume keeps the name conary-distro-build). Older entries keep the old name. Plain `make` fails in the devenv on a fresh clone (kidc missing); the Warren README uses the targeted build.

## 2026-12-16: Phase 6 imported (rMake on Python 3)

PRD prd-rmake-python3-port.md moved to backlog/; 9 tasks (6.1-6.9). Phase 5 collapsed into TASKS-archive.md. lhaig/rmake now has `main` (pushed from master c7c5df6; the user switches the default and deletes master on GitHub, the token cannot rename branches: 403). conary-policy's merged `master` deleted. Fresh-clone Warren build from the public repos passed (779 s, troves=225 on both boots). Long-term goal recorded: Warren from scratch, a separate PRD after this phase.

## 2026-12-16: 6.8 zlib-ng-compat source recipe (DONE), 6.1 rMake tree (BLOCKED)

6.8 (warren 1e4efcb): recipes/zlib-ng-compat builds zlib-ng 2.3.3 (Fedora f45 version; tarball SHA512 matches dist-git) with ZLIB_COMPAT=ON, WITH_NEW_STRATEGIES=OFF; SHA-256 pinned and checked with sha256sum -c before extraction; RISC-V-only Fedora patches left out. provides_diff.py + fixtures: soname libz.so.1 and the libz paths match the capsule; accepted differences listed. Warren 705 passed, 4 skipped. Review MINOR, for 6.9: cmake package files land in :lib (Fedora: -devel; r.ComponentSpec('devel', '%(libdir)s/cmake/')); the cook did not use Fedora's hardening/linker flags (no GLIBC_ABI_DT_RELR require); fixture test does not assert the cooked trove name.
PATTERN: conary - Conary source actions have no SHA-256 keyword; pin the hash in the recipe and run `sha256sum -c` via r.Run before extracting.
PATTERN: tooling - cvc cook ./x.recipe via repo_cvc produces a .ccs in cwd without committing; showcs needs `--root <tmpdir>` or it tries to create /var/lib/conarydb.
PATTERN: conary - r.CMake sets only CMAKE_INSTALL_PREFIX; pass -DCMAKE_INSTALL_LIBDIR=%(libdir)s or the library lands in /usr/lib.

6.1: garnet b627032 applied by hand (rmake/lib/keystore.py removed, helper.py uses conary.lib.keystore). 2to3 + hand fixes over the whole tree; asyncore/telnetlib vendored from CPython 3.11 (rmake/lib/_asyncore.py, _telnetlib.py); pycap.c replaced by ctypes rmake/lib/pycap.py; osutil.c on the Py3 C API, setproctitle reads argv area from /proc/self/stat 48-51 plus PR_SET_NAME; M2Crypto absent, gencert imports it lazily (rMake's own HTTPS/cert generation unavailable, decision needed). devenv/rmake_src.sh mounts ../rmake at /rmake. compileall clean, all 112 modules import, rmake/py3tests 16 passed, devenv tests pass. BLOCKED: chroothelper needs libcap-devel (sys/capability.h, -lcap) in devenv/Dockerfile.
PATTERN: py3-port - Py_GetArgcArgv returns wchar_t copies on Python 3; setproctitle must find the real argv area via /proc/self/stat fields 48-51.

## 2026-12-17: 6.1 rMake tree on Python 3 (DONE)

rmake ed8858d; conary devenv: rmake_src.sh mounts ../rmake at /rmake (CONARY_RMAKE_SRC), Dockerfile adds libcap-devel (user-approved 2026-12-17). chroothelper needed sys/sysmacros.h for makedev. Review rounds: (1) REJECT, frozen failure reasons used \0/\001 separators that stock xmlrpc (expat) rejects: now JSON, and xmlrpc_null replaces XML-invalid characters with U+FFFD (debug log gives only the length), CR escaped; (2) REJECT, jobstore wrote str to cu.binary (pre-existing) and the sanitising Marshaller copied the dispatch table at import time, losing ProtectedString registered later by apiutils: fixed with _binaryFailure and a __missing__ fallback; (3) MINOR, authcache wrote a hexdigest str to cu.binary (only with the rBuilder password check) and __missing__ broke '_arbitrary_instance': fixed by the orchestrator with tests. Mutation-checked: import-order and jobstore tests go red when the fixes are reverted. 40 rmake py3tests, compileall, make, imports, devenv tests pass. M2Crypto (gencert, rMake HTTPS) left unported until needed (user decision). Not done: strncpy -Wstringop-truncation warnings in chroothelper assert_correct_perms are false positives (stat fails with ENAMETOOLONG first). For 6.2: rmake_test has undefined names (urllib2, file, testsuite, time in daemontest.py; e in rephelp_old.py:1221).
PATTERN: py3-port - 2to3 keeps Py2 in-band separators (\0, \001) in text that now crosses an XML parser; freeze such data as JSON and sanitise in the marshaller as a backstop.
PATTERN: py3-port - Copying a stdlib dispatch table at import time loses types other modules register later; use a call-time lookup or __missing__ (and remember string keys like '_arbitrary_instance').
PATTERN: py3-port - Conary's py3 dbstore binary() rejects str; grep `.binary(` for every BLOB write when porting a caller.

## 2026-12-17: 6.2 rMake tests on Python 3, 6.4 chroot builds (DONE)

6.2 (rmake a94956a): rmake/pytest.ini (no root conftest, so py3tests are unaffected) and rmake_test/conftest.py import conary_test.conftest hooks; rmake_test/baseline.sh (one pytest per file, timeouts, JUnit XML to /build/rmake_test_baseline) and triage.py (reuses /src/devenv/triage.py with SRC_ROOTS and innermost overridden). Baseline: 371 tests, 130 passed, 219 failed, 22 skipped, 0 collection errors, none crashed; copied to prds/research/rmake-test-baseline.md. Main causes: rmakehelp starts the server with a pre-overhaul signature (~60), internal repository addUser unpack error via conary fsrepos (~50), message bus "No active exception to reraise", testutils.mock/sock_utils.findPorts gaps in conary's harness, bytes/str in messagebus envelope and rootfactory. Review MINOR: removed M2Crypto import left SSL.Context undefined in rephelp_old (orchestrator switched it to conary's makeServerContext); stray .pytest_cache removed.
6.4 (conary devenv/run-rmake, rmake test_chroot_helper.py in a94956a): run-rmake is a symlink; run adds --cap-add SYS_ADMIN only under that name; SYS_ADMIN was enough. test_run.sh pins both argument lists. Review MINOR: the "no cap-add with DEVENV_ROOT=1" check unset DEVENV_ROOT in stub_args; now runs `run --root` and asserts no --user.
PATTERN: testing - Capability skips check CapEff (CAP_SYS_ADMIN bit 21, CAP_SYS_CHROOT bit 18), not euid, so the run-rmake entry point really runs them.
PATTERN: testing - Removing an "unused" import without pyflakes leaves undefined names on rare paths; run pyflakes over every helper you touch.

## 2026-12-17: 6.3 unit and smoke tests (DONE)

rmake 66e055b + conary testharness: unit_test 37 passed, smoke_test collects nothing (only __init__.py). Conary testutils.mock gained setReturns (last value sticks), popCall, mockFunction, replaceFunctionOnce, and mockMethod returns a stable MockObject when no value is given (upstream semantics; only packagepolicytest:1465 relied on the old None, and it still passes). rMake bug: query.py bound out=sys.stdout at import time. Stale tests: chrootcache fingerprints are bytes; buildertest mocks need explicit ordering. New py3tests: non-ASCII name/label/uuid/owner round-trip the job store as str (Conary rejects non-ASCII revisions); bytes and str fields survive a real XML-RPC request, bytes arriving as Binary (parsers use use_builtin_types=False). Baseline now 142 passed, 207 failed, 22 skipped. Review MINOR: chrootcachetest.testStore expects the class as first argument because Conary's harness keeps a patched classmethod a classmethod (deliberate divergence from upstream mock).
PATTERN: testing - Conary's rebuilt testutils.mock follows upstream semantics only where a caller needed it; check rmake_test/mock.py (the old SAS copy) for the intended behaviour before adding a helper.
PATTERN: py3-port - A default argument out=sys.stdout binds at import; pytest capture and captureOutput then miss the output. Use out=None and resolve at call time.

## 2026-12-17: 6.5a functional harness and server start-up (DONE)

rmake 64b20a8, no Conary change. Baseline 142/207/22/0 -> 199 passed, 149 failed, 22 skipped, 1 error; causes A-C gone (rmaketest checked by a targeted re-run after its two in-process tests were ported). B: repos.startRepository assigned a string to CfgContentStore contentsDir (pre-existing rMake bug); pingServer used ConaryClient (needs /var/lib/conarydb). Conary's proxy refuses upstreams not in proxyAllowedUpstreams, so rMake gained proxyAllowedUpstreams (default empty, documented in rmake-server.8): operators must list external repositories builds pull from. C: busclient bare raise; envelopetest ported to bytes; createConaryRc with `with`; canChroot False with no rmake user. A: rmakehelp runs daemon.RmakeServerProc in its own process group, rmakeUrl as a list, reloadConfig patched in the child only; teardown stops servers before deleting their dirs. Also: nodestore.getSlotCount max(None, 1), aarch64 cpuinfo, 10s/None waits cut to 1s (PEP 475), ShimTransport.ok. Review MINOR: unreported setPayloadSize change reverted, BASELINE wording, canChroot test added by the orchestrator. Next causes (BASELINE.md "After 6.5a"): G no message bus for in-process Builder/shim tests (~30), H tests written for the removed in-process server (~25), I rmake/rmake-chroot users or CAP_SYS_ADMIN missing in the container (~20, Dockerfile change needs approval), J event/assertion mismatches, K conary harness gaps (mockClass keywords, sock_utils.findPorts, apache_server).
PATTERN: py3-port - PEP 475: a signal handler that only sets a flag does not interrupt a blocking poll/select; server loops need bounded timeouts.
PATTERN: conary - Config values with parsed types (CfgContentStore) must be set through configKey, not by assigning a raw string.
PATTERN: conary - Conary proxies refuse every upstream not listed in proxyAllowedUpstreams.
PATTERN: testing - Verify every hunk of a worker's diff against its report; unreported production changes slip through summaries.
User approved 2026-12-17: devenv/Dockerfile adds system users rmake and rmake-chroot (nologin, no home) for 6.5.

## 2026-12-17: 6.5 single-host build into a local repository (DONE)

rmake c22c42f; conary 031c3ae3b (loadSourceModule str(path): a cfgtypes Path as co_filename made marshal fail whenever bytecode was cached, hidden elsewhere by PYTHONDONTWRITEBYTECODE; py3test added), 7cabdc7d3 (Dockerfile rmake and rmake-chroot system users, user-approved). US-005 met: rmake_test/e2e/driver.sh prepares a local repository with Warren's scripts unmodified (146 capsules on localhost@bootstrap:fc45, own state /build/rmake-e2e and port 17720, conary trove from a /src snapshot, conary-policy on localhost@rmake:support), starts rmake-server as root on a Unix socket plus an rmake-node, `rmake ping`, builds hello (one C file) in a chroot, commits to localhost@rmake:e2e, conary rq lists it. chroothelper installed setuid 4750 root:rmake in the container's /usr/libexec/rmake by the driver only. test_e2e.py: 4 passed under run-rmake --root (cold start from an empty state 212 s, warm 32-157 s), skipped under devenv/run. Baseline (non-root) 211/138/26/0; with buildtest.py test fixes about 222/127/26 (derived, provisional). Cause I _getPathList was tab-indented test recipes. Review MINOR: cold start unverified (orchestrator ran it: pass), _getPathList note, getArch alphabetical fallback commented. Open, listed in BASELINE.md 'After 6.5' (many not diagnosed): cause G bus for in-process Builder, dephandlertest arch expectations, chroottest, rootfactorytest "No Such Arch aarch64", testChrootCache, servertest/libtest.servertest, resolvertest, stale cooktest/workertest API. Fedora filesystem capsule logs cpio mkdir /afs warning in the chroot (harmless).
PATTERN: py3-port - A str subclass used as a code object's co_filename makes marshal fail; pass str(path) to importlib loaders.
PATTERN: testing - Verify an e2e flow from an empty state once; warm runs hide setup failures.

## 2026-12-17: 6.6 build against and commit to conary-repo (DONE, toolchain split to 6.6b)

rmake 52b6f67; conary 0554d8472 (genuine bug: standalone proxy do_PUT dropped X-Conary-Servername/X-Conary-Entitlement, so commits through a proxy to the multi-repo hosted server got 404; py3tests for both headers and for not relaying others). rMake: trustedCerts server option (empty = system store, no verify-off) copied into the internal proxy config; all repository traffic goes through the internal proxy (proxy is the TLS endpoint; the chroot's conary talks plain HTTP to 127.0.0.1:7778). Job configs stored as SanitizedBuildConfiguration (no user, entitlement, rmakeUser); Builder.initializeBuild adds serverCfg.reposUser, so builds use server-held credentials only (behaviour change: client user/entitlement lines no longer reach builds; no server-side entitlement counterpart yet). Bus transcript redacts credentials (it held the password on the first run). setupReposUser keys on reposName. e2e hosted mode: 10 tests (resolve from hosted capsules, commit to localhost@rmake:e2e, rq --full-versions, wrong CA only on the proxy fails with CERTIFICATE_VERIFY_FAILED in proxy.log, argv/log/DB scans 0 with positive controls, bootstrap label byte-identical). Hosted capsules have no toolchain, so hosted builds a data-only recipe; user chose a separate label (6.6b). Review MINOR fixed by a fix agent (builder re-injection test mutation-checked, header tests, serverrc-hosted includes serverrc, wrong-CA pinned to proxy, deslop: shared jobDb fixture and helpers). The stricter wrong-CA check exposed that a hosted run after a local run in one container reused rMake's internal repository (both modes name their upstream "localhost"): File Stream Missing on a shadow; the driver now starts from empty server state. Full e2e 14 passed (180 s). Security findings for 6.7 (user decision): getRepositoryInfo returns reposUser to Unix-socket clients; job config carries credentials over the bus to the node.
Test troves on conary-repo: localhost@rmake:support (conary snapshots, conary-policy), localhost@rmake:e2e (hello 1.0-N, one per run).
PATTERN: conary - The standalone proxy must relay X-Conary-Servername on PUT; a multi-repository server selects the repository by it.
PATTERN: testing - A stricter assertion can expose a hidden ordering bug; reset server state at the start of an e2e driver instead of trusting the previous run's cleanup.

## 2026-12-17: 6.6b toolchain on conary-repo (DONE)

rmake 3a4a592, no Conary or Warren change. 17 toolchain capsules (e2e manifest names missing from fc45, minus systemd-standalone-sysusers) committed to conary-repo on localhost@bootstrap:fc45-devel by prep-hosted-toolchain.sh using Warren's commit-capsules.sh unmodified (it commits exactly the manifest given; idempotent skip via capsule_state.py verify; refuses if a delta name is on fc45). glibc-devel pinned to 2.44-2 to match the runtime glibc: downloaded from Koji's signed path (data/signed/f577861e/), rpm -K against the container's Fedora 45 key, sha256 in manifest-devel.tsv. Hosted e2e builds the C hello (gcc from fc45-devel, glibc from fc45), all 6.6 checks plus group-bootstrap unchanged. Full e2e 19 passed. Review MINOR (non-blocking, logged): aarch64 hard-coded in the glibc-devel URL; no explicit devel-capsules count marker; driver.sh shellcheck warnings predate the change.
PATTERN: tooling - Koji's plain package directory has unsigned rpms; the signed copy is under data/signed/<keyid>/.
PATTERN: rmake - Put a supplementary label last in installLabelPath so names on the main label always win.

## 2026-12-17: 6.7 multinode build and the 6.6 security findings (DONE, rmake 24c9de6)

US-007 in one container: dispatcher, message bus and node e2e-node; the node registers (rmake list nodes), the hosted build runs on it and commits; SIGKILL of the node mid-build fails the job with "Worker node e2e-node disconnected while running sleeper:source", the server keeps running. Production (rmake only): bus binds 127.0.0.1 (was '' on AF_INET6 = all interfaces; standalone --bind default too; listener family from host), getMessageBusInfo returns 127.0.0.1 for a local bus; dispatcher.nodeDisconnected publishes errored status for a lost node's commands (NodeList.remove returns node and commands); builderproxy ignores a second status for a settled command. Credentials: getRepositoryInfo returns only the internal repository account (reposName entry); BUILD/ACTION/LOAD/RESOLVE messages freeze configs sanitized; nodes add credentials from their own noderc reposUser (new option, documented in rmake-node.8; noderc now holds secrets, keep it 0600). e2e: bus tap scans raw bus traffic (2 build commands) and the getRepositoryInfo reply for the password: 0; runtime /proc/net/tcp check shows only 127.0.0.1:50900. Multinode functional tests 31 passed, 11 failed, 3 skipped, all pre-existing, reasons in BASELINE.md 'After 6.7'. Review MINOR fixed by the orchestrator: argv-leak diagnostic order, trailing newline, rmake-node.8 reposUser, py3test for the builderproxy guard.
SECURITY FINDING (open, user decision: track): The rMake message bus neither authenticates sessions nor encrypts traffic. ConnectionRequest carries user/password headers that messagebus.handleMessage/completeConnection never check; plain TCP. Any local process can connect, register as a node, subscribe to command/event channels and read build commands (recipes, job configs, trove data), or publish forged status/events. Loopback binding limits it to local users; multi-host (messageBusHost set) exposes it on the network. Needs per-node shared-secret or mTLS session auth plus TLS before any multi-host use.
SECURITY RESIDUAL (accepted for now): any Unix-socket client gets the internal rMake repository account (write access to the internal repository), needed for rmake build to commit job sources. Alternatives: server commits sources for the client (large change), or anonymous write (not recommended).
OPEN: graceful SIGTERM of a node mid-build not tested; it likely reports the node's own commandErrored without naming the node.
PATTERN: rmake - Job configs cross the bus sanitized; nodes read credentials from noderc reposUser.
PATTERN: testing - A redacted log proves nothing about the wire; tap the bus raw and scan that, with a positive check that the tap saw a build command.
PATTERN: py3-port - Binding '' with AF_INET6 listens on every interface (dual-stack); bind 127.0.0.1 explicitly.

## 2026-12-18 6.9 in progress: unapproved fc45 commits, release drift
- INCIDENT: the 6.9 worker's first full `run-proof.sh --repo hosted` reran fetch; Fedora had moved since 2026-12-08, so the repo stage committed newer releases of 10 capsules to localhost@bootstrap:fc45 (ca-certificates, dbus-common, expat, kernel-core, kernel-modules-core, openssl, openssl-libs, python3, python3-libs, python3-pycryptodomex). Outside the D3 approval. User decision 2026-12-18: keep them. Backup from before the run: ../warren/work/repo-vm/backup-2026-12-17/ (pg_dump + contents tar).
- capsule_state compares upstream versions only, so release-only bumps (glibc 2.44-2 -> 2.44-3, curl 8.21.0-12 -> -13) were never committed and root check 2 failed. User decision 2026-12-18: resync on release change (approves committing glibc, glibc-common, glibc-minimal-langpack, curl, libcurl newer releases to fc45).

## 2026-12-18 — 6.9 The working set (US-009): Warren script or run-proof stage runs rmake build/commit of zlib-ng-compat against conary-repo (second run builds nothing); group-bootstrap holds the source build; run-proof.sh --repo hosted ALL STAGES PASSED, both boots at the expected trove count; times recorded. Blockers handled by D4 (one new task per package down the chain). Accept: US-009 criteria; Conary baseline and Warren tests unchanged; PRD to done/ — DONE

- warren+rmake: rMake builds zlib-ng-compat from source into conary-repo (run-proof source stage; 2.3.3-2-1 on fc45, cmake + 7 deps on fc45-devel); second run skips; group-bootstrap pins the source build; run-proof.sh --repo hosted ALL STAGES PASSED 212s (fetch 29, recipes 5, repo 62, conary 15, source 6 skip, group 11, root 32, image 24, boot-qemu 18, boot-lima 10), both boots troves=225; cold rMake build 29s (39s stage); capsule_state resyncs on release change, holds source-built names; 10 + 9 Fedora updates committed to fc45 (user kept them); review REJECT then MINOR
- PATTERN: repo-state - Classify a query result as ok, notfound or error before acting; never let || true turn a network error into a silent choice
- PATTERN: repo-state - Use a hold action that stops before any irreversible commit when only a human can resolve the state
- PATTERN: warren - A full run-proof from fetch follows Fedora updates and commits them; for verification without new commits use --from recipes

## 2026-12-18 Phase 6 sweep (invariants)
32 guarantees broken in container-local copies (rmake, Warren, the two conary fixes): 27 guarded, 5 confirmed unguarded after adversarial verification, none refuted, no could-not-break.
- HIGH rmake/server/repos.py:177 makeProxyConfig -> proxyAllowedUpstreams = cfg.getProxyUpstreams(): widening to ['*'] passes every test (test_proxy_upstreams tests getProxyUpstreams alone). Cost: internal proxy reaches any upstream a client names.
- HIGH message bus bind: the MESSAGE_BUS_BIND constant is pinned, but daemon.py:338 passing "0.0.0.0" and the standalone messagebus --bind default (messagebus.py:513) going back to 0.0.0.0 pass every test. Cost: bus reachable from the network.
- HIGH Warren lib/rmake.sh rmake_scan_secret: making the scan always report 0 passes every test. Cost: a password leak into rMake logs/files/job DB passes build-source.sh silently.
- MEDIUM Warren commit-capsules.sh hold gate (awk on "hold"): disabled gate passes (only the Python decision is tested).
- MEDIUM Warren install-root.sh c3 passes --ld-so-conf only with a source-built trove: `if true` passes (capsule-only root would accept an unexplained ld.so.conf change).
- Comments sweep: no edits. No Phase 6 task/requirement identifiers in the swept production code (only "rpm 6.1", a real version); comment ratio 0.11 over 100 files; the long blocks are claim-dense script usage headers, left as they are.
- Found while reading: warren commit-devel.sh / devel/manifest-devel.tsv pin glibc-devel 2.44-2 as "the glibc of the runtime label", but the 6.9 release resync moved fc45 to glibc 2.44-3. The toolchain label now pairs glibc-devel 2.44-2 with runtime glibc 2.44-3 (capsule installs skip rpm dep checks, so builds still pass). Re-pin glibc-devel to the runtime glibc and fix the comment.

## 2026-12-18 — 7.1 Proxy upstream allow-list test (US-001): makeProxyConfig wires cfg.getProxyUpstreams(), never '*' — DONE

- rmake 99a1b1f: py3tests/test_proxy_allowlist.py (3 tests through makeProxyConfig); all 3 fail with proxyAllowedUpstreams = ['*']

## 2026-12-18 — 7.2 Message bus bind tests (US-002): daemon _startMessageBus and standalone --bind default use 127.0.0.1 — DONE

- rmake 9e781a8: py3tests/test_messagebus_bind.py (daemon _startMessageBus host, standalone main() --bind default); each break to 0.0.0.0 fails its test; no production change

## 2026-12-18 — 7.3 Warren password scan test (US-003): rmake_scan_secret reports a planted dummy password in a log and a job DB dump — DONE

- warren 270c048: tests/test_rmake_scan_secret.py (7 tests, dummy password hidden from output; log, sqlite dump, build-source.sh caller block); 5 fail when the scan echoes 0. Found: the function header says it scans /tmp files below SCRATCH, the code does not
- PATTERN: testing - Hide a planted secret from pytest output with a str subclass whose repr is masked; assert on counts and exit codes

## 2026-12-18 — 7.4 commit-capsules.sh hold gate test (US-004): exits before any commit on a hold row — DONE

- warren d2c4162: tests/test_commit_capsules_hold.py (copy of the script with a stub lib/repo.sh, real capsule_state plan); fails when the gate matches nohold (the row would fall through to repo_cvc cook)

## 2026-12-18 — 7.5 install-root.sh ld.so.conf condition test (US-005): --ld-so-conf only with a source-built trove — DONE

- warren c1c7d53: tests/test_install_root_ld_so_conf.py (c3 extracted and evaluated with stubs, real root_checks.py behind an argv-logging wrapper); the capsule-only case fails under if true; no refactor needed

## 2026-12-18 — 7.6 glibc-devel re-pin (US-006): fc45-devel glibc-devel matches the runtime glibc (2.44-3), with a consistency check and corrected commit-devel.sh header; one new fc45-devel capsule — DONE

- warren 0415057, rmake 3f04576: glibc-devel 2.44-3.fc45 (rpm -K OK, sha256 08e5fcbf...); one capsule committed to fc45-devel (glibc-devel:source/glibc-devel 2.44-1 -> 2.44-2, fc45 unchanged); commit-devel.sh glibc-pin guard plus release-aware idempotent skip; tests in both repos fail under a 2.fc45 break; run-proof --only source PASS; hosted e2e 26 passed, 1 failed: test_node_loss_fails_the_job_and_the_server_survives has no hosted branch in driver.sh (pre-existing since 24c9de6)
- PATTERN: warren - A release-only Fedora move does not change the Conary version; compare rpm file names (rq --ls) when deciding whether a label matches a manifest

## 2026-12-18 — 8.1 Local e2e test pins E2E_REPO=local (US-001): test_e2e.py no longer inherits E2E_REPO=hosted; full e2e directory passes in both modes — DONE

- rmake ebfa8b2: test_e2e.py builds driver.sh's env via _localEnv (E2E_REPO=local, strips REPO_URL/MODE/CA/PWFILE/USER); test_e2e_env.py 7 fast tests, the fixture test fails with env=None; shared _driver() with test_e2e_hosted.py after deslop flagged the duplicate call; full e2e 34 passed with and without E2E_REPO=hosted
- PATTERN: testing - A test that runs a mode-switched driver must pin the mode in its own env; an exported mode variable otherwise leaks into it

## 2026-12-18 — Sweep of Phases 7-8 (invariants + comments)

- Comments: nothing to change; no phase/task/PRD references in the Phase 7-8 files, new comment blocks are short
- Caught: glibc_pin_problem mismatch (if False and ...), _localEnv stripping REPO_* (7 fail), E2E_REPO forced local via setdefault (2 fail), _runDriver passing os.environ (1 fail); hosted fixture run in local mode would fail its fc45/wrongca marker tests (by reading)
- GAP M1: capsule_state.glibc_pin_problem compares raw strings instead of _natural(); warren not-slow suite 786 passed. Cost: with glibc 2.44-9 and 2.44-10 on fc45, "9" sorts newest, a stale glibc-devel pin passes the guard
- GAP M3: capsule_state glibc-pin subcommand returning 0 on a problem; suite green. Cost: the guard in commit-devel.sh never fires
- GAP M4: commit-devel.sh `|| die` on glibc-pin replaced by `|| true`; suite green. Cost: a mismatched glibc-devel is committed to fc45-devel
- GAP M5: commit-devel.sh idempotent skip with the plan --files skip-only clause neutralised; suite green. Cost: a release-only re-pin (the 7.6 case) is silently skipped, the label keeps the old rpm
- Mutations run in container copies (/tmp/sweep-*), working trees unchanged; only test_devel_manifest.py references glibc-pin/commit-devel, no slow or e2e test exercises the script

## 2026-12-18 — 9.1 glibc_pin_problem numeric order and glibc-pin CLI exit code tests (US-001): M1 and M3 breaks fail — DONE

- warren 2451c6d: tests/test_devel_manifest.py: 2.44-3 vs 2.44-10 row, pin-at-10 test, glibc-pin CLI subprocess test (exit 1 + message, exit 0); M1 fails 3 tests, M3 fails 2; _glibc_devel helper after deslop flagged the repeated Entry stubs
- PATTERN: testing - Assert on a row where text and numeric order disagree; a row both orders agree on cannot catch an ordering break

## 2026-12-18 — 9.2 commit-devel.sh stops on a bad glibc pin and does not skip a release-only re-pin (US-002): M4 and M5 breaks fail — DONE

- warren 99a53d2: tests/test_commit_devel.py (3 tests: stop on runtime glibc mismatch, release-only re-pin not skipped, control skip) with failing dnf/curl stubs on PATH; script_copy/STUB_COMMON extracted to tests/script_stub.py, hold test uses it; M4 and M5 each fail one test; warren not-slow 793 passed, 4 skipped
- PATTERN: testing - Stub network tools on PATH that log and exit 1 to prove a script got past a skip without network access

## 2026-12-19 — 10.1 TLS on the bus listener and MessageBusClient: messageBusCert/Key/CA settings, CERT_REQUIRED both sides, TLS 1.2 minimum, no plaintext fallback, server refuses to start without them (US-001, US-002 transport) — DONE

- rmake 6a0df15: bustls.py (BusTls settings, server/client SSLContexts, NonBlockingTlsMixin); messageBusCert/Key/CA on rMakeBuilderConfiguration (serverrc+noderc); sanityCheckForStart refuses start naming the setting; MessageBus/MessageBusClient require tls (keyword-only, no default); session announced only after handshake; pending() drained. rmake_test/bustlshelp.py generates throwaway certs (openssl CLI, 0700/0600, cleanup only in owner pid, orchestrator fix). test_messagebus_tls.py 32 tests; py3tests + messagebustest 186 passed 1 skipped; existing bus-related files same counts pre/post. Mutations caught: server CERT_NONE, client check_hostname/CERT_NONE, minimum_version (spy test only: Fedora policy already refuses TLS 1.1 client-side), startup check, pending drain (server), _announced gate. Review MINOR, open for later: no test for client-side pending() drain; no server handshake timeout for idle TCP. Needs 10.2/10.3: CLI EventReceiver (monitor, commit --wait) fails 'messageBusCert is not set'; e2e bustap.py MessageBusClient call lacks tls (TypeError); driver.sh and Warren lib/rmake.sh need certs.
- PATTERN: py3-port - ssl.SSLError errnos 1..8 are outside asyncore's _DISCONNECTED: catch SSLWant*/ZeroReturn/EOF by class in send/recv, and drain SSLSocket.pending() in read handlers
- PATTERN: testing - A blocking client TLS handshake deadlocks tests that run the server in the same thread; drive it from the asyncore poll
- PATTERN: testing - When a hardening line equals the platform default (TLS minimum_version on Fedora DEFAULT), pin it with a spy SSLContext patched into the module's ssl name only
- PATTERN: rmake - MessageBusLogger/MessageBusClientLogger are per-process singletons; in-process bus tests call rmake.lib.logger.shutdown() before each test
- PATTERN: testing - pytest --timeout=60 for files that hang; timeout -s KILL leaves orphans holding the docker pipe

## 2026-12-19 — 10.2 All bus clients (dispatcher, builder proxies, subscribers, worker node, cmdline client, rmake-admin) on the TLS path; node registers only under its certificate CN/SAN; node certs cannot register as dispatcher (US-002, US-003) — DONE

- rmake 06d9876: bus identity = DER equality with the bus's own messageBusCert (server session, any class); other bus-CA certs only WORKER or CLI; REGISTER_NODE from a non-server session must have header nodeType == payload type and a WORKER name in cert CN/DNS SANs; reconnect sessionId honoured only for the owning cert (_sessionOwners); closeSession drops never-registered sessions. CLI: messageBusCert/Key/CA in BuildConfiguration (rmakerc), stripped from SanitizedBuildConfiguration; listenToEvents/EventReceiver/monitorJob/waitForJob take required cfg. bustap.py takes CERT KEY CA (driver.sh still passes 4 args: TypeError until 10.3, needs the server cert). test_bus_connections_use_tls.py AST allowlist. py3tests+messagebustest 227 passed 1 skipped; bus-related functional files same counts. Mutations caught: name check, server-class check, reconnect owner, plain socket + MessageBusClient without tls in admin.py, client pending() drain, header/payload type. Review MINOR, open: 5 committest tests now hang in waitForJob until --timeout (were failing fast; counts unchanged); _sessionOwners never pruned; AST guard misses aliased imports; any bus-CA cert can still subscribe to any channel (authorisation out of scope, documented in man BUGS).
- PATTERN: rmake - Bus identity is DER equality of the peer certificate with the bus's own messageBusCert; other bus-CA certs may only be WORKER or CLI, and a node's name must be in the cert CN or DNS SANs
- PATTERN: security - Honour a requested session id on reconnect only for the certificate that registered it
- PATTERN: testing - In-process bus tests share the MessageBusLogger singleton with their clients; spy on bus._logger.error instead of reading the bus log

## 2026-12-19 — 10.3 Bus certificate script, e2e driver throwaway CA and certs per run, secret scan covers bus keys, docs; local and hosted e2e pass with TLS (US-004) — DONE

- rmake 7cc9ebf, warren aaf0b18: commands/rmake-bus-certs (rmake/lib/buscerts.py; ca/server/node/client/key-pattern; umask 077, 0700 dir, names validated, paths only on stdout) is the one generator (bustlshelp, driver.sh, Warren lib/rmake.sh). driver.sh: throwaway certs per run, settings in serverrc/noderc/rmakerc, bustap gets server cert, hosted scan counts bus key lines (buskey-control positive control before rMake starts), check_bus_tls plain probe must add a new 'TLS handshake refused' line (orchestrator: count before/after). Warren: rmake_bus_certs under $RMAKE_BUS_DIR (default $SCRATCH/buscerts), CA reused, server/node files chowned rmake (daemons drop root before reading); rmake_scan_secret counts key material; build-source.sh message names password or bus key (orchestrator). Results: rmake green 257+2 buskeys = 259 passed 1 skipped; Warren 804 passed 4 skipped; e2e dir 39 passed (orchestrator rerun after driver fix); hosted driver rc 0 with buskey-control 4, bus-tls refused-plain, all leak counts 0. run-proof --repo hosted --only source passed but skipped (zlib-ng-compat already built); TLS for lib/rmake.sh proven by a manual start under run-rmake --root (ping alive, node registered, plain connect refused, scan 0). Mutations caught: script umask/CA guard/key-pattern filter/output/dir mode/name check, driver key-pattern append, Warren key-pattern. Review MINOR, open: Warren scan tests skip as a module when /rmake not mounted; server SAN names capped at 64 chars; local e2e mode does not run the key scan (hosted only, as the password scan).
- PATTERN: rmake - Server and node keys, ca.crt and the cert dir must be owned by rmake: the daemons drop root before reading the bus keys
- PATTERN: testing - A positive control that scans the key dir itself with the scan pattern makes a disabled key scan fail before rMake starts
- PATTERN: warren - run-proof --only source usually skips; prove rMake start-up changes by running lib/rmake.sh by hand under run-rmake --root

## 2026-12-19 — 10.4 Two-container multi-host proof: optional DEVENV_NETWORK in devenv/run (approved 2026-12-19), server and rmake-node in separate containers build and commit; plain and wrong-CA clients refused; no containers or networks left (US-005) — DONE

- conary 5f22451cf (DEVENV_NETWORK + DEVENV_NAME, user approved DEVENV_NAME 2026-12-19), rmake edb4d4c: rmake_test/e2e/multihost.sh (host script, temporary bridge network, server container runs local repo + rmake-messagebus --bind on its network address + rmake-server with http rmakeUrl; node container runs only rmake-node with handed-off node cert/key/ca.crt/noderc), driver.sh E2E_ROLE local|server|node, busprobe.py plain/wrongca. Proof PASSED in 46 s (orchestrator rerun): Built, committed localhost@rmake:e2e/1.0-29-1, bus bound 172.20.0.2:50900 only, plain and wrong-CA refused from node 172.20.0.3, nothing left behind; failure path cleanup checked by reviewer. rmake green 267 passed 1 skipped; local e2e 56 passed; devenv/test_run.sh all pass. Orchestrator: removed leftover /build/rmake-multihost-dbg13194, restricted E2E_HANDOFF to /build/rmake-multihost-<suffix> (4 tests, fail when the guard is removed). Config-only findings, open as later items: gunicorn (http rmakeUrl) workers lose the generated internal-repo password (403 prepareChangeSet; worked around with reposUser in serverrc) - likely production bug; rmakeUrl later line replaces earlier (list both on one line); messageBusHost set means no built-in bus; conary never proxies loopback destinations; node-to-server rmakeUrl, internal repo, proxy and log streamer are plain (PRD non-goal).
- PATTERN: rmake - messageBusHost set means rmake-server starts no bus; run rmake-messagebus --bind and track it via its pid file
- PATTERN: conary - Conary never proxies loopback destinations; a remote node must address a repository by a non-loopback name
- PATTERN: rmake - rmakeUrl is a line list where a later line replaces the earlier one; list unix and http URLs on one line

## 2026-12-19 — 11.2 capsule_state detects an epoch-only change (rpm file names carry no epoch; fc45-devel has epoch 1/2 packages): investigate where Conary exposes the capsule epoch, then make plan/verify see it, with a failing test first — DONE

- warren bd50065. Spike: the epoch is in troveinfo capsule (_TROVEINFO_TAG_CAPSULE 28) rpm epoch (TroveRpmCapsule _TROVECAPSULE_RPM_EPOCH 4) of NAME:rpm, None means 0; the CLI never prints it; read via repos.getTroveLeavesByLabel + getTroveInfo(_TROVEINFO_TAG_CAPSULE). No Conary change. capsule_epochs.py LABEL [--rq] prints name, version, epoch per :rpm leaf (fails closed when rq lists capsule binaries but no :rpm leaves). capsule_state plan/verify --epochs: epoch-only change = resync (cook priority kept for a stale binary), verify reports the mismatch; parse_epochs rejects a name listed twice (orchestrator, test). commit-capsules.sh and commit-devel.sh pass the epochs file and stop when the query fails. Real data: fc45-devel 25 lines (5 non-zero epoch), fc45 223 (11 non-zero); verify --epochs passes on both. Mutations caught: plan check, verify check, commit-devel skip wiring, epoch_differs, cook priority. Review MINOR, open: no not-slow test fails if --epochs is dropped from commit-capsules.sh plan/verify.
- PATTERN: conary - A capsule's rpm epoch is only in troveinfo (capsule.rpm.epoch, None = 0); read it with getTroveLeavesByLabel + getTroveInfo(_TROVEINFO_TAG_CAPSULE), the CLI never shows it

## 2026-12-19 — 11.1 One rMake start-up: Warren lib/rmake.sh and rmake_test/e2e/driver.sh share one implementation (configs, rmake(), node wait, secret scan); Warren source stage gains the argv sampler and bus bind check; run-proof --only source and local+hosted e2e pass — DONE

- rMake host setup moved to rmake extra/rmake-host.sh (rmake f85963e); e2e driver and Warren lib/rmake.sh source it (warren 8f8d807); static e2e rc files deleted; build-source.sh checks the bus binds 127.0.0.1 and samples argv after a canary. Review fixes: /srv/rmake/repos 0700, BASELINE.md. rmake green 277/1, Warren 841/4, local e2e 70 passed, multihost passed. Open: no behavioural test that start_rmake dies on a failed bind check or argv control.
- PATTERN: [rmake] host setup for e2e and Warren lives in rmake extra/rmake-host.sh; change it there, not in Warren lib/rmake.sh

## 2026-12-19 — 11.3 Small Warren fixes: rmake_scan_secret header matches its code; shared Mod/---> verify fixture for test_install_root_ld_so_conf.py and test_root_checks.py; commit-group.sh logs a source-built name missing from the manifest instead of a silent continue; build-notes gives hold recovery commands (--only source, then --from repo); rename root_checks classify_verify parameter ld_so_conf_ok — DONE

- warren 03c6dd1. classify_verify parameter renamed allow_ld_so_conf; Mod/---> fixture shared in tests/verify_output.py; build-notes gives hold recovery (--repo hosted --only source, then --from repo). rmake_scan_secret header already matched its code after 11.1 (rmake extra/rmake-host.sh); no change. Mutation (accept Mod ld.so.conf without the flag) fails 3 tests across both files.

## 2026-12-19 — 11.4 Shell-level tests for hosted-mode commit-group.sh and install-root.sh failure paths (stub lib/repo.sh, tests/script_stub.py pattern) — DONE

- warren f9459ba. tests/test_commit_group_hosted.py (6 cases: missing source build in hosted, query error local+hosted, failed cook, failed commit, missing-from-manifest log) and tests/test_install_root_hosted.py (green control, failed update local+hosted, hosted capsule instead of source build); script_stub.py gained run_copy, stub_tools, links. commit-group.sh logs a source-built name missing from the manifest. 8 mutations caught; orchestrator parametrized the failed-update test over local so the ROOT.ok assertion bites alone (fall-through mutant reaches all checks passed). Warren 851/4; 31 passed under DEVENV_ROOT=1. Open: commit-group members-mismatch and repo_start failure paths untested.
- PATTERN: [testing] A failure test in a fixture that also fails a later check cannot prove its own guard; add a variant where the fixture is otherwise green

## 2026-12-19 — 11.5 Move the source stage's conary and conary-policy off the rMake e2e label localhost@rmake:support to localhost@warren:tools (user approved 2026-12-19: new conary-repo label and commits of conary and conary-policy only); point Warren's source stage there; run-proof --only source passes — DONE

- warren a57034c. commit-tools.sh (run first by the source stage, hosted only) commits conary via commit-conary.sh and conary-policy (recipes/conary-policy) to localhost@warren:tools, label pinned, skip via conary_state plan NAME. build-source.sh uses TOOLS_LABEL; run-proof source stage runs both. Writes to localhost@warren:tools: conary:source=2.5.9_gitefe877e521ec-1, conary=...-1-1, conary-policy:source=1.4_git8a9e69cc80e9-1, conary-policy=...-1-1; second run committed nothing. run-proof --repo hosted --only source passed, buildreqs from 22 localhost@warren:tools. INCIDENT: a comment edit to recipes/zlib-ng-compat made the source stage commit zlib-ng-compat:source=2.3.3-3 and zlib-ng-compat=2.3.3-3-1 to localhost@bootstrap:fc45 (unapproved). User 2026-12-20: keep it, defer the group-bootstrap recook to a later approved group run. Warren 860/4. Open: commit-tools do_policy resync copies commit-conary do_one (share, or have rMake prep-hosted call commit-tools); build-notes ~1129 over wrap width; group-bootstrap still pins zlib-ng-compat 2.3.3-2-1.
- PATTERN: [warren] A comment-only edit to recipes/* is a content change: the source stage commits and rebuilds it on fc45. Never touch recipes/* unless writes to their label are approved; dry-check commit-source.sh recipe-state before a real source-stage run

## 2026-12-20 - Import: Warren self-hosting toolchain (milestone 1)
- PRD moved to prds/backlog/prd-warren-self-hosting-toolchain.md; Phases 12-14 added (10 tasks).
- User decisions: stage 1 on localhost@warren:1-stage1, stage 2 on :1 and :1-devel; expected-fail lists from our own first run, each failure explained.
- Approved writes: localhost@warren:1, :1-devel, :1-stage1, commits only. Nothing to fc45, fc45-devel or group-bootstrap.

## 2026-12-20 — 12.1 Spike: how rMake resolves build-root troves across localhost@warren:1-stage1 and fc45-devel, and whether stage 2 can exclude the capsule toolchain (research note) — DONE

- Spike: docs/build-roots.md (warren). ILP order decides (first label with the name wins, fall-through on miss); stage 1 ILP tools :1-stage1 fc45 fc45-devel works; stage 2 blocked: every fc45 ELF capsule requires rpm: rtld[GNU_HASH], only glibc:rpm provides it, recipes cannot declare rpm: provides (packagepolicy Provides). Advisor MINOR: :1-devel commit path unspecified, experiment commands not kept verbatim, libxcrypt scope.
- PATTERN: rmake - installLabelPath order decides build-requirement labels: first label holding the name wins, a missing name falls through silently; buildLabel is not searched.
- PATTERN: rmake - rmake query JOB --info --troves --logs lists the chroot troves as name=label/version; use it for build-root checks.
- PATTERN: rmake - the dispatcher withholds jobs from a node whose load average exceeds loadThreshold (default 2); on a busy host a job sits at Loading. Set loadThreshold in the node config.
- PATTERN: conary - every fc45 ELF capsule requires rpm: rtld[GNU_HASH] (only glibc:rpm provides it) and r.Provides cannot add rpm: provisions, so a chroot with any capsule pulls the glibc capsule.
- PATTERN: process - spike notes must keep the literal experiment commands and output; container /tmp is gone afterwards.
- 2026-12-20: decision after 12.1: extend Conary Provides policy for rpm: provisions (Phase 15, task 15.1), so stage 2 can exclude toolchain capsules. 14.1 must not start before 15.1 is DONE.

## 2026-12-20 — 12.2 Source-build path to localhost@warren:1-stage1, :1 and :1-devel; refuses capsule troves, idempotent rerun, docs list the labels (US-001) — DONE

- warren 5eb66ee: build-source.sh STAGE=1|2, toolchain-stage{1,2}.txt (NAME [runtime|devel]), labels 1-stage1 / 1 / 1-devel, pre- and post-commit capsule refusal (rmake changeset + showcs), per-label buildreq log; fc45 path unchanged; 884 passed, 25 mutations. Advisor MINOR: refuse top-level NAME:rpm (fixed by orchestrator, mutation-proven); pre-commit path and installing fixture not yet run against real rMake (capture in 12.3); stage-2 ILP lacks :1/:1-devel so a stage-2 package cannot buildRequire an earlier stage-2 build (open for 14.1); capsule-files downloads a full changeset per commit.
- PATTERN: warren - conary rq --capsules --ls is not capsule-only (lists every file of a source trove); use a changeset plus showcs --capsules --ls.
- PATTERN: warren - rmake query --troves drops components; to inspect a job result for :rpm components use rmake changeset JOB and conary showcs --troves.
- PATTERN: testing - safety checks that parse tool output need a captured real-output fixture, not a hand-written one.

## 2026-12-20 — 15.1 Conary r.Provides accepts rpm: provisions so source troves can satisfy capsule rpm: requirements (FR-7); unit tests, conary_test subset green — DONE

- Provides accepts rpm: provisions (RpmDependencies.parseDep, ParseError -> policy error, added via providesMap like abi:); docstring maps rpm names (rtld(GNU_HASH) -> rpm: rtld[GNU_HASH]). Tests: testRpmProvides, testRpmProvidesMalformed, testRpmProvidesOtherPrefixesRejected, deptest testRpmDependencySatisfaction; 4 mutations caught; py3tests 2799 passed. Advisor MINOR: repository-side getDepSuggestions path inferred (generic by class/name/flag), not read.
- PATTERN: conary - rpm names map into Conary deps with parentheses as brackets: rtld(GNU_HASH) is rpm: rtld[GNU_HASH]; libc.so.6(GLIBC_2.17)(64bit) is rpm: libc.so.6[64bit](GLIBC_2.17).

## 2026-12-20 — 12.3 kernel-headers from source to :1-stage1 (US-002) — DONE

- warren: kernel-headers 7.3.3 (kernel.org tarball, sha256 pinned) -> localhost@warren:1-stage1 kernel-headers=7.3.3-1-1 (:devel 996 headers = capsule, missing 0; :supdoc 135 doc files extra); make ARCH=arm64 headers (headers_install needs rsync, absent); rerun skips; compare-files and installing-blocks subcommands; real fixtures; 902 passed. Advisor MINOR: drop :supdoc at the next kernel-headers source count (stage 2); empty flavor though arm64-specific; installing_lines now skips indented non-trove lines (untested rule).
- PATTERN: warren - make headers_install needs rsync, which no capsule label has; use make ARCH=arm64 headers and install usr/include/*.h.
- PATTERN: conary - AutoDoc puts README/COPYING/ChangeLog of an unpacked tree into :supdoc; remove them in the recipe if the component is unwanted, before the first source commit.
- PATTERN: rmake - a header-only build took about 400 s for the dry run alone (tarball extraction in the chroot); a stage-1 build runs the cook twice (dry run, then the real build).
- 2026-12-20: 12.4 BLOCKED before any write: gmp needs m4, absent from fc45 and fc45-devel. User: build m4 from source on :1-stage1 first (FR-8); approved refreshing localhost@warren:tools with conary at HEAD (commit-tools.sh). Advisor corrections for 12.4: no --enable-cxx (no gcc-c++/libstdc++-devel capsule); no gmp/mpfr/libmpc -devel capsules; check capsule rpm: requires before spending mpfr/libmpc source counts.

## 2026-12-20 — 12.4 gmp, mpfr, libmpc from source to :1-stage1, file lists checked against the capsules (US-002) — DONE

- warren 1a4a22e: m4 1.4.21-1-1, gmp 6.3.0-2-1 (provides rpm: gmp[aarch-64]), mpfr 4.2.2-1-1, libmpc 1.4.1-1-1 on :1-stage1; gmp capsule was in mpfr/libmpc chroots via python3-pycryptodomex, fixed in gmp source count 2, confirm absence in 13.1 chroot
- PATTERN: rmake - build-source.sh checks the chroot only after the commit: scan every capsule in the chroot for rpm: requirements (python3-pycryptodomex requires rpm: gmp[aarch-64]) before the first source count
- PATTERN: warren - gmplib.org can refuse automated downloads; fetch gmp from ftp.gnu.org (same sha256)

## 2026-12-20 task 12.4 review notes (advisor MINOR)
- tests/test_kernel_headers_recipe.py keeps a private copy of code_of (now in tests/recipe_ast.py); import it at the next kernel-headers change.
- test_gmp_provides_the_rpm_name_capsules_require guards only the presence of the line; the cook and the chroot contents prove the path and syntax.
- :supdoc on gmp carries every mpn/*/README (AutoDoc); same follow-up as kernel-headers.
- Confirm in the 13.1 (binutils) job installing lines that no gmp capsule is in the chroot now that gmp 6.3.0-2-1 provides rpm: gmp[aarch-64].

## 2026-12-21 — 13.1 binutils stage 1: testsuite with explained expected-fail list, hello-world assembles and links (US-003) — DONE

- warren ac1aea7: tcl 9.0.4-1-1, expect 5.45.4-1-1, dejagnu 1.6.3-1-1, binutils 2.47-1-1 on :1-stage1; binutils testsuite gas 1248/ld 1899/binutils 283 passes, 6 explained expected fails; hello-worlds via stage-1 as/ld pass; capsule as/ld built binutils (gcc capsule requires rpm: binutils)
- PATTERN: warren - build-source.sh DRY_RUN_ONLY=NAME runs one package's dry run, logs everything, commits nothing; use it to iterate on a recipe before any source count
- PATTERN: process - lint a recipe for debug lines before the real run: anything left in costs a source count to remove
- PATTERN: rmake - gcc:rpm requires rpm: binutils, so the binutils capsule is in every stage-1 chroot unless a source binutils provides that name

## 2026-12-21 task 13.1 review notes (advisor MINOR)
- recipes/tcl test step keeps a debug `id;` and a noisy grep -A40; drop at the next tcl source count.
- libtcl9.0.so has no SONAME (Fedora's conf patch needs autoconf); dependents record the file name. Revisit when autoconf exists; adding the soname changes what dependents record.
- ld testsuite: 1899 passes vs Fedora's 2262 on aarch64 (157 unsupported). Compare per sub-suite before stage-2 binutils; some suites may skip silently (no g++).
- binutils 2.47-1-1 provides rpm: binutils; check in 13.2's job installing lines whether the binutils capsule drops out of the glibc chroot, and which as/ld built glibc.
- libc-free hello-world exit code is not asserted (output goes through tee).
- pyflakes flags tests/test_repo_sh.py (existing, untouched).

## 2026-12-22 — 13.2 glibc stage 1: testsuite against an explained expected-fail list, chroot program reports 2.44 (US-004) — DONE

- warren dd260f0: bison 3.8.2-1-1 (377 pass, 0 fail, 399 skipped) and glibc 2.44-1-1 (6024 pass, 0 fail, expected-fail list empty) on :1-stage1; program check reports 2.44 from the new libc and loader; binutils capsule absent from the chroot; suite 1070 passed
- PATTERN: conary - the strip macro is eu-strip; when it is not in the chroot the Strip policy silently leaves programs and shared libraries unstripped. Set r.macros.strip = 'strip -g' in new recipes and compare ELF sizes with the capsule
- PATTERN: conary - FixupMultilibPaths moves a loader out of /usr/lib unless given an exception
- PATTERN: rmake - the glibc-devel, glibc-common and langpack capsules require rpm: glibc-2.44-3.fc45, so a bare glibc-devel buildRequire pulls the capsule glibc back; name the source glibc components
- PATTERN: conary - the installed libc.so is a linker script with absolute paths; link destdir checks against explicit crt files and libc.so.6 and prove it with /proc/self/maps

## 2026-12-22 task 13.2 review notes (advisor MINOR)
- All stage-1 packages ship unstripped programs and shared libraries (eu-strip absent from the chroot). Set the strip macro in gcc (13.3); decide for the others at the stage-2 rebuild (14.1).
- Extra UNSUPPORTED glibc tests (malloc, nss, elf, debug, nptl, resolv) were not checked test by test; read their .out files in a later run.
- 13.3: 1-stage1 now satisfies soname requirements with the new glibc while some capsules pull in the capsule glibc by versioned name. Name glibc components and check that only one glibc is installed in the gcc chroot.

## 2026-12-22 — 13.3 gcc stage 1: C and C++, make bootstrap compare, chroot C and C++ test programs (US-005) — DONE

- warren 308a258: gcc 16.2.0-1-1 (C, C++, LTO) on :1-stage1; make bootstrap comparison passed in the dry run and asserted in the cook; execute.exp 24628 and g++ eh 884 passes, 0 fail; check-stage1-chroot.sh compiles and runs C and C++ in a root with 0 toolchain capsules; suite 1215 passed; the working recipe differs from the label (accepted by the user)
- PATTERN: warren - a shell check in r.Run that sets a flag inside a cmd | while read loop never fails; use exit 1 in the loop and done || exit 1, and test it by running the recorded step with fake tools
- PATTERN: rmake - once a source package on 1-stage1 provides rpm: names that capsules require, the resolver installs it next to the capsule and one silently overwrites the other; a label-pinned buildRequire does not prevent it
- PATTERN: conary - buildRequires accepts name=@namespace:tag or name=:tag, not name=host@namespace:tag

## 2026-12-22 task 13.3 review notes
- gcc:source 16.2.0-1 has a symbol version check that cannot fail. The user accepted the build (2026-12-22): no second stage-1 source count; the working recipe has the fixed check, tested on the committed libraries but not yet in a cook.
- build-source.sh STAGE=1 now stops at gcc: the recipe differs from the label and its guard refuses a chroot that holds the stage-1 gcc. The guard must not apply to stage 2, where the stage-1 gcc is the compiler.
- Conary cannot parse an rpm: name with a '+', so libstdc++ names are not provided; only the gcc-c++ and libstdc++-devel capsules require them.
- /usr/lib64/bfd-plugins/liblto_plugin.so is missing: use gcc-ar, gcc-nm and gcc-ranlib for LTO archives.

## 2026-12-22 task 14.1 findings before the start
- Read-only resolve of a stage-2 root (conary update --resolve --test, ILP tools 1-stage1 fc45 fc45-devel): with source components named, no gcc, binutils, glibc, gmp, mpfr, libgcc or libstdc++ capsule comes in. tcl:devellib requires trove: glibc-devel:rpm and pulls in the capsule glibc-devel, glibc, glibc-common, langpack and libxcrypt-devel; only expect needs it to build.
- User decision: labels split by use (FR-12).

## 2026-12-22 group-bootstrap recook and approvals
- User approved the push (done: conary 5297c87b2, warren 308a258, rmake add6685), the deferred group-bootstrap recook, and the sweep for Phases 12-15.
- group-bootstrap=fc45_1af4f4bbd959-1-1 on localhost@bootstrap:fc45 replaces fc45_42195567b960-1-1. The only member change is zlib-ng-compat 2.3.3-2-1 to 2.3.3-3-1; 224 members; a second run skips. Not installed or booted yet: 14.3 does both. "group-bootstrap unchanged" in 14.3 means this version.
- Sweep (invariants and comments, Phases 12-15) runs after 14.3.

## 2026-12-22 — 14.1 Stage 2 build-root check (no toolchain trove from fc45 or fc45-devel), all seven rebuilt to :1 and :1-devel (US-006) — DONE

- Eight packages on :1 and :1-devel, one source count each, second run skips; 1-stage1 unchanged; suite 1268 passed. Open: branch protection (BTI/PAC/GCS) is lost in everything the source-built gcc links, needs a user decision before 14.2.
- PATTERN: A gcc whose target libraries are built without branch protection silently drops BTI/PAC/GCS marking from everything it links; check readelf -n and glibc's configure answers after a toolchain change
- PATTERN: gnulib's posix_spawn_file_actions_addchdir replacement recurses with glibc 2.44 headers: set ac_cv_func_posix_spawn_file_actions_addchdir=yes
- PATTERN: When a dry run shows a security or design regression, stop before the irreversible commits and ask

### 14.1 review notes (2026-12-22)

- Checked by the orchestrator: labels and versions, suite (1268 passed, 4 skipped), and branch protection in scratch roots of both stages. Stage-1 libc.so.6 and ld.so are marked BTI/PAC/GCS, stage-2 are not; libgcc.a is 0 of 398 marked in both stages; libstdc++, libgcc_s, gmp and mpfr are unmarked in both.
- Review fixes that touch no committed recipe are in the Warren commit. gmp.recipe's stale --enable-cxx comment waits for its next rebuild.
- FR-12 clarified: "builds search both" means packages built after stage 2.
- Open: whether to rebuild for branch protection before 14.2.

### Decision (2026-12-22): branch protection

The user chose to fix it and rebuild all: gcc with --enable-standard-branch-protection gets a second count on :1-stage1, then the seven compiled stage-2 packages (FR-13, task 16.1). 16.1 runs before 14.2, whose comparison uses the new versions.

## 2026-12-22 — 16.1 gcc built with --enable-standard-branch-protection on :1-stage1, then the seven compiled stage-2 packages rebuilt and marked for BTI/PAC/GCS (FR-13) — DONE

- gcc 16.2.0-2 on 1-stage1 and :1, six more packages at count -2; all marked BTI/PAC/GCS except libhwasan and the GCS bit of libitm; BTI enforcement proven; suite 1339 passed.
- PATTERN: gcc 16 marks C objects in .ARM.attributes (readelf -AW) and assembly and linked output in .note.gnu.property (readelf -nW); check both on objects and archives
- PATTERN: One input object without the property note, even without code, drops BTI/PAC/GCS marking from the whole linked output
- PATTERN: Prove BTI is enforced with a marked program that calls a function without a landing pad (SIGILL, rc 132) and an unmarked control

### 16.1 review notes (2026-12-22)

- Checked by the orchestrator: marking in scratch roots of both stages, all recipes unchanged against their labels, suite 1339 passed and 4 skipped, BTI enforcement (rc 132 marked, rc 0 unmarked).
- Open conary defect: a real install of the eight packages into an empty root fails with FileNotFoundError in tmpDir (mkstemp in netclient._getChangeSet), 3 of 3 runs; works with "threaded False". Traceback and build logs: ../warren/work/logs-16.1/ (git-ignored). Needs its own task and a user decision.

## 2026-12-23 — 14.2 Stage 1 vs stage 2 binary comparison; rMake e2e C build passes with :1-devel as toolchain (US-006) — DONE

- gcc stage 1 = stage 2 up to ar dates, build ID and executable_checksum; binutils and m4 rebuilt from :1/:1-devel equal the committed builds (binutils meets US-006 by this fixed point); e2e with E2E_TOOLCHAIN=warren 23 passed; hello 1.0-38 and 1.0-39.
- PATTERN: cc1's executable_checksum is an MD5 over objects and .a files; non-deterministic ar dates make it differ between any two gcc builds
- PATTERN: A comparison tool must report a byte difference that none of its normalisations explains
- PATTERN: rmake e2e driver.sh creates a missing /build/rmake-e2e as root and then refuses it; create it as the user first (open defect)

## 2026-12-23 — 17.1 conary update into a separate root: the chroot for user and group lookups must not break the download thread (FileNotFoundError in mkstemp); failing test first, then fix and baseline — DONE

- download thread unshares its root (os.unshare CLONE_FS), unthreaded fallback where refused; cause was rpm's own chroot; baseline identical per test plus 4 newer tests: 2764 passed, 71 skipped, 2 known failures
- PATTERN: rpm's ts.run chroots the whole process from C while a capsule installs; a wrapper around os.chroot does not see it, compare os.stat('/') in the rpm callback
- PATTERN: os.unshare(CLONE_FS) is refused (EPERM) under devenv/run, also with --root; tests that need it run only under devenv/run-rmake --root
- PATTERN: When a race does not reproduce reliably, force the interleaving with events on both old and fixed code

### 17.1 review notes (2026-12-23)

- Checked by the orchestrator: privileged test passed under run-rmake --root; forced interleaving with the eight packages failed 2 of 2 on old code and passed 2 of 2 on fixed code; group-bootstrap installed 2 of 2 with threads (222 rpm packages).
- Unforced, the old code failed only 1 of 8 runs, so the proof rests on the forced runs.
- Open: the unthreaded path does not check cancelOperation between jobs, and installs into another root now take it where unshare is refused (devenv/run --root).
- US-006 criterion for binutils reworded to the fixed-point rebuild.

## 2026-12-23 — 14.3 run-proof.sh (non-committing stages) and VM boot pass with group-bootstrap unchanged; build-notes documents order, commands and testsuite results (US-007) — DONE

- root, image, boot-qemu and boot-lima passed with group-bootstrap fc45_1af4f4bbd959-1-1, 225 troves; labels unchanged; build notes have the bootstrap order and commands; boot-vm.sh and boot_check.py fixed; Warren suite 1412 passed, 4 skipped
- PATTERN: A 1-byte-at-a-time serial log makes qemu boots 4 to 8 times slower when the host disk is busy; sample the qemu process before blaming the image
- PATTERN: Match console output only after stripping terminal control sequences; a login shell's query can precede any line

### 14.3 review notes (2026-12-23)

- The orchestrator ran the proof itself: `run-proof.sh --repo hosted --from root`; version lists of the eight labels equal before and after.
- Follow-ups for the sweep: boot-vm.sh could buffer the serial log (pipe through cat) so a busy disk does not slow the qemu boot past SHUTDOWN_WAIT.
- cloud-init-local can start before dbus-broker and then fails to set the hostname (1 of 3 Lima boots); harmless for the proof.

## 2026-12-23: sweep of Phases 12-17 (invariants + comments)

- Comments: task, phase, FR and US numbers removed from Warren docs, tests and stage lists (b9cb9e8) and rMake's e2e files (1f4047c). Recipes not touched (a comment there costs a source count); long script headers left, they are usage text.
- Invariants: 40 one-line breaks in container copies (script: ../warren/work/sweep-20261223-mut.py, git-ignored), 32 caught, 8 not. The Warren survivors ran against the whole suite (1408 passed each time). The three conary guarantees were mutation-proven in 15.1 and 17.1 and not repeated.
- GAP S1: build-source.sh dry run without `wait_job`: with STAGE=1 or the zlib-ng-compat path the source is committed before the build has succeeded
- GAP S2: commit-devel.sh signature check (`rpm -K`) reduced to a log line: an unsigned rpm is committed to fc45-devel
- GAP S3: commit-devel.sh duplicate-name guard reduced to a log line: a name of the runtime label also lands on fc45-devel (a test covers today's manifest, not the guard)
- GAP S4: a recipe's `sha256sum -c` followed by `|| true`: the test looks at the order of the steps only, for every source recipe; a changed tarball is built
- GAP S5: glibc.recipe symbol version check with `bad=1` instead of `exit 1` (lost in the pipeline subshell); gcc's is tested by running it, glibc's only by its text
- GAP S6: boot-vm.sh final log check reduced to a message: a FAIL written after the first OK line passes
- GAP S7: rMake driver.sh, warren mode: labels changed during the run reduced to a log line, the marker still says unchanged
- GAP S8: rMake driver.sh, warren mode: a Fedora toolchain in the build root no longer stops the run before the commit; test_e2e_hosted.py checks the trove list afterwards, so partly covered
- PATTERN: testing - rMake's test_sampler_records_pid_and_comm_of_a_canary_process fails when several copies of the e2e tests run at once in one container; run them alone

### Sweep gaps closed (2026-12-23)

- S1 to S5 have tests (Warren, "test: guard the checks before an irreversible commit"); all five breaks and four variants fail a test. Suite 1422 passed, 4 skipped. S6 to S8 left open by the user's choice.

## 2026-12-24 — 18.1 Spike in scratch roots: log every handler call for install, update, binary-only change, removal, rollback and handler removal; choose how to tell first install from update and how to notice a binary-only change; build notes (US-001) — DONE

- No Conary change needed. First install is told from an update by a list of known units kept by the handler, fed by files preupdate; a binary-only change by a second tag on the binary, same handler file (multitag). 20 tests as root, 15 + 5 skipped without. Review MINOR: restart rule and one limit corrected in the notes
- PATTERN: conary: r.Create expands macros in contents (%% becomes %); pass macros=False for shell scripts
- PATTERN: conary: warren tests/scratch_conary.py cooks and installs real packages with an in-process repository; rollback scenarios need DEVENV_ROOT=1
- PATTERN: conary: tag handler calls in one job run preupdate, preremove (old files on disk), then handler update, files update, files remove; never act on new content in a pre call

### 18.1 notes (2026-12-24)

- Known limit: removing the handler package and a service in one job calls only `handler preremove`, so that service is neither stopped nor disabled (against FR-7 in this one case). Documented; accepted as default unless the user says otherwise.
- `handler update` calls run before all `files update` calls, across handlers: the file-name order (FR-2) alone does not guarantee users before directories when only one handler changed. Given to 18.2.

## 2026-12-24 — 18.4 build-source.sh refuses a package with a userinfo: or groupinfo: requirement before rmake commit (US-004, FR-3) — DONE

- build-source.sh checks showcs --deps --all-troves of the dry run (before the source commit) and of the job (before rmake commit), with and without STAGE; unreadable output stops the build. 13 breaks caught. Review MINOR: test now checks the reason. Open: not yet seen on a changeset made by rMake
- PATTERN: conary: showcs CCS --deps omits NotByDefault components such as :debuginfo; add --all-troves
- PATTERN: conary: r.Ownership with a non-root owner records userinfo:/groupinfo: requirements even when the same build provides the user

### 18.4 notes (2026-12-24)

- (done with 18.2) added to warren docs/build-notes.md (held back while 18.2 edits the file): build-source.sh refuses userinfo:/groupinfo: requirements, also from r.User (info-* packages) and when the same build provides the user; package as root:root and let tmpfiles.d set the owner (d for a directory, z for a packaged file); the check reads `showcs --deps --all-troves` of the dry run and of the job.
- In 19.1: the first rMake run must be DRY_RUN_ONLY, to see the check accept a changeset made by rMake.

## 2026-12-24 — 18.2 Handler package recipe with tag descriptions and the sysusers and tmpfiles handlers, run order fixed, idempotent, stdin input checked (US-002, US-003, FR-1, FR-2, FR-4, FR-8, FR-9, FR-10) — DONE

- warren-tag-handlers 1.0: 10-sysusers and 20-tmpfiles, files update only, stdin, /etc overrides and masks honoured. 19 tests under run-rmake --root. Without /proc (install-root.sh today) directories and z lines are left to the first boot, with a message. Review PASS
- PATTERN: conary: declare only implements files update for ordered tag handlers; every handler update call runs before any files update call
- PATTERN: conary: NonBinariesInBindirs refuses a sourced file below /usr/libexec; use /usr/lib
- PATTERN: systemd: systemd-tmpfiles refuses a chroot without /proc; a /dev/null mask dangles in a root without /dev
- PATTERN: systemd: never call systemd-sysusers or systemd-tmpfiles with an empty name list, that means every file

## 2026-12-24 — 18.3 systemd unit handler for offline roots: preset on first install only, admin choice kept, disable on removal, no live calls (US-005, FR-5, FR-7, FR-8) — DONE

- 30-units serves the tags units and unit-program; known list /var/lib/warren/units, pending list /run/warren/units-pending, opt-out X-RestartIfChanged=no. Live part written and tested with a stand-in systemctl, to be proved on a VM in 19.2. 33 tests as root. Review MINOR: six test gaps closed, each proven by a break
- PATTERN: systemd: systemctl disable leaves links of a masked unit and follows Also=; with no preset file systemctl preset enables every unit
- PATTERN: testing: a stand-in for an external program must honour the arguments the code depends on and be able to fail for every verb
- PATTERN: testing: scratch_conary runs with tags_from write /etc/conary/tags of the container; one run per container at a time

### 18.3 notes (2026-12-24)

- To check in 19.2 on the VM: list-units and show output formats; a stop pattern that matches no instance; a service that dies a moment after its restart; a finished oneshot reported as not active; stopping a service that runs Conary.
- redhat-systemd-presets-common must be in the group with the first source-built service (19.4): without a preset file every unit is enabled.

## 2026-12-24 — 18.5 Test service package (two versions), recipe convention for service files with origin check, config merge and InitialContents tests, RPM config mapping in build notes (US-007, US-008) — DONE

- warren-test-service versions 1 to 6 from one table; file_origins convention checked for every recipe; config file behaviour pinned with real updates. Removing a package deletes its edited config files without a message or copy (Conary behaviour, not changed). Review MINOR: origin check now sees continued lines, ./ and globs
- PATTERN: conary: erasing a package deletes locally edited Config and InitialContents files with no message or saved copy; only rollback restores them
- PATTERN: conary: owner, group and mode conflicts are never reported and the local value wins (StreamSet twm returns None)
- PATTERN: conary: a Config file already on disk with other text refuses the first install; an InitialContents file is kept

### 18.5 notes (2026-12-24)

- 19.2: after version 4 of the test service start it by hand, because 5 opts out of restarts. Whether the handler reports the start failure of version 4 is open (Type=simple).
- 19.3: a capsule's %config(noreplace) file is not merged when a source package replaces it: an edited file becomes .rpmsave. Applies to /etc/chrony.conf and /etc/chrony.keys. Package chrony.keys root:root 0640 and set the group with a z line.
- Open, not approved: Conary deletes edited config files on package removal without a copy; attribute conflicts are not reported.

## 2026-12-24 — 19.1 Build path to localhost@warren:1-test; commit the handler package and test service there (FR-11) — DONE

- STAGE=test and STAGE=release in build-source.sh, list services.txt; warren-tag-handlers=1.0-1-1 and warren-test-service=1-1-1 on localhost@warren:1-test, other labels unchanged, a rerun skips. The release stage refuses what was not built on 1-test from the same files. The ownership check worked on a real rMake changeset
- PATTERN: warren: a recipe built against :1 must build-require glibc:runtime, or the build root setup stops with status 127 (no ldconfig)
- PATTERN: warren: the "/afs: cpio: mkdir failed" message of the filesystem capsule in rMake chroots is harmless
- PATTERN: warren: a package version cannot go back on a label: the latest source is the highest version, not the last committed

## 2026-12-25 — 19.2 Live updates in a booted VM: daemon-reload, one restart if running, opt-out, stop on removal, failed start reported (US-006, FR-6, FR-7) — DONE

- live-updates.sh: 14 of 14 checks on a booted VM (Lima, systemd 262). Found and fixed: a program that fails as it starts was reported in 0 of 10 rounds, now 10 of 10 (sleep 1 after try-restart); a finished oneshot is no failure. warren-tag-handlers=1.0-2-1 and test service 1 to 6 on 1-test. A failure later than a second is not reported
- PATTERN: systemd: try-restart of a Type=simple unit returns before the program ran; is-active says active for 4 to 38 ms even if it fails at once
- PATTERN: bash: calling a function as f || return 1 disables set -e in its whole body; give each step that must stop its own || return 1

## 2026-12-25 — 19.3 chrony from source with the stage-2 toolchain, committed to :1-test; service files, ownership and test suite results (US-009) — DONE

- chrony=4.9-1-1 on localhost@warren:1-test from the upstream tarball with the stage-2 toolchain; quickcheck in the cook (unit 18 pass 8 skip, simulation 69 of 70, 139-nts skipped); no NTS, no line editing; libcap-devel and libseccomp-devel on fc45-devel. Review MINOR: contents of sysconfig and ntp-units.d now tested
- PATTERN: warren: rMake chroots have no which; test harnesses that use it fail wholesale (use command -v)
- PATTERN: warren: configure scripts that add hardening only when CFLAGS is empty get none under Conary; pass the flags to configure
- PATTERN: conary: AutoDoc packages README/COPYING/INSTALL of the whole build tree; r.AutoDoc(exceptions='/') turns it off

## 2026-12-25 — 19.4 Test group on :1-test with its own image; boots under QEMU and Lima with chronyd and the test service active; US-006 passes there (US-010) — DONE

- group-warren-test=test_263bd269384f-1-1 on 1-test (group-bootstrap, handlers, test service, chrony). Committed group installed, imaged and booted: 7 root checks, QEMU and Lima, no failed unit, 10 of 10 service checks, live-updates.sh 14 of 14 on this image. Other labels, /build/root and work/image.raw unchanged
- PATTERN: conary: verify --all leaves out a locally cooked group and all below it and prints nothing; verify it by name
- PATTERN: conary: the latest version on a label is in Conary's own order; never sort digest versions by name
- PATTERN: warren: host copies of image.raw are not sparse (about 5 GB each); delete test images after use

## 2026-12-25 — 19.5 Commit the handler package and chrony to localhost@warren:1; run-proof.sh --repo hosted --from root passes; other labels unchanged (FR-11, US-010) — DONE

- warren-tag-handlers=1.0-1-1 and chrony=4.9-1-1 on localhost@warren:1, same files as the builds tested on 1-test; a rerun skips; run-proof.sh --from root passed (root, image, QEMU, Lima); only the two packages and their sources added on seven labels; suite 1782 passed, 102 skipped
- PATTERN: warren: a release rebuild can be checked against the tested build by comparing conary rq --ls --sha1s, --lsl, --tags and --deps of both labels

## 2026-12-25 — Sweep of phases 18 and 19 (service integration)

- Comments: no phase, task or requirement number left in the code; the blocks over 10 lines are file headers with usage and contracts, left as they are. Recipes on a label were not touched.
- Invariants: 85 breaks on private copies: 77 guarded, 7 confirmed gaps, 1 refuted (a hidden quickcheck failure: the count check after it still stops the cook). Gaps in tests, not bugs. Not yet decided which get a test:
  1. 20-tmpfiles: a failure of systemd-tmpfiles can be hidden (no test with a bad tmpfiles.d file)
  2. 30-units: "cannot list the running services" can end with status 0
  3. 30-units: "cannot examine UNIT" can end with status 0 (for 2 and 3 the systemctl stand-in cannot fail list-units or show)
  4. 30-units preset: with a full copy of a new unit in /etc/systemd/system, the enabling link can be removed again
  5. root_checks.py service-root: a missing service user is not noticed
  6. root_checks.py service-root: a missing service group is not noticed
  7. chrony.recipe: the check of chronyd's feature line (+SCFILTER, +PRIVDROP) can be made harmless with "|| true"
- PATTERN: sweep: several mutations at once in one container gave 3 false "guarded" results; run one per container and read the failure text, not only the name of the failing test

### Sweep gaps closed (2026-12-25)

- All 7 gaps have a test in warren (9 test cases), each shown to fail under its break. Suite 1787 passed, 106 skipped, 0 failed; the 4 new root-only cases passed in the root runs. Tests only: no recipe, package or label changed.

## 2026-12-26 — 20.1 When a package is removed, or an update drops a config file, Conary saves a locally edited Config or InitialContents file beside the original and prints a message, as RPM does with .rpmsave; unedited files are deleted as today; rollback still restores the original. Tests with real updates; Warren build notes updated — DONE

- conary 907c82aad, warren 057ab29: an edited Config or InitialContents file is renamed to FILE.rpmsave when its trove is erased, an update drops it or a rollback removes the trove; conary remove PATH keeps no copy. 11 tests in conary_test/updatetest.py, 7 breaks caught. conary_test + py3tests 5581 passed, 75 skipped, 2 known failures; Warren suite 1787 passed, 106 skipped. The conary on the Warren labels is not updated.
- PATTERN: testing - tests/test_tag_handler_calls.py needs devenv/run (DEVENV_ROOT=1 for all cases); under devenv/run-rmake --root it cannot resolve its scratch host, with or without a change

### Conary with the saved config files on the tools label (2026-12-26)

- User approved. commit-tools.sh wrote conary:source=2.5.9_gitd4c558e4f2ab-1 and conary=2.5.9_gitd4c558e4f2ab-1-1 to localhost@warren:tools (before: 2.5.9_git7e82fe472038). It also carries edfa8476b (download thread root). conary-policy was current and skipped. update.py and database.py in the package equal HEAD; a second run committed nothing.
- Not done: localhost@bootstrap:fc45 (image and root) still has conary 2.5.9_git94ab79f5447c; needs its own approval.

### Conary with the saved config files in the image (2026-12-26)

- User approved. localhost@bootstrap:fc45 got conary=2.5.9_gitde22e5406b82-1-1 (before: 2.5.9_git94ab79f5447c) and group-bootstrap=fc45_cac6e9ebcb76; the group recipe differs from the last one only in conary and its own version, no Fedora update. run-proof.sh --repo hosted --from root passed: root 25 s, image 21 s, QEMU 17 s, Lima 10 s.
- Distance to a full bootstrap: the image is 223 Fedora RPMs from 158 source packages plus conary. Built from source in the image: zlib-ng and conary. Built on localhost@warren:1 but not in the image: glibc, gcc (libgcc, libgomp, libstdc++), gmp, mpfr. No recipe yet: 153.
- User 2026-12-26: nobody runs this yet, breaking changes are fine.

## 2026-12-26 — 21.1 One setting for the Warren repository host and one for the capsule host; scripts, modules, recipes and tests read them; a test refuses localhost@warren in tracked files outside docs/ (US-001) — DONE

- warren 169ff78: repository.conf holds both hosts, read by the shell scripts and by repository.py; recipes spell the host out and a test compares them; hosted Conary and rMake configurations name both hosts. 6 breaks caught. Warren suite 1801 passed, 106 skipped; 45 root cases passed. The new host is not served yet (21.2).
- PATTERN: testing - a new file that a script sources must be linked in tests/script_stub.py script_copy, or every copied script stops at that line

### Repositories moved to the warrenlinux organisation (2026-12-26)

- User approved. conary, conary-policy, rmake and warren were transferred on GitHub from lhaig to warrenlinux (old URLs redirect) and moved on the laptop from /Users/stokvis/dev/lhaig to /Users/stokvis/dev/warrenlinux. Remotes and README links updated; the Quartermaster agent of the four checkouts is warrenlinux. The container and the repository VM work from the new path. Older entries name the old path.
