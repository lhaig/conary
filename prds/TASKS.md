# Tasks

Goal: a working Python 3 Conary client. Background and the original scratch-port notes are in
[research/handoff-2026-11-22.md](research/handoff-2026-11-22.md).

Decisions (2026-11-22): Python 3.12+ minimum, Python 2 support dropped, build and test in a Fedora
container (Docker, source bind-mounted), work lands on the `main` branch (named `py3` until 2026-12-06; `garnet` keeps the upstream Python 2 history). OpenPGP crypto moves from pycrypto to pycryptodomex (2026-11-23).

## Phase 1: Import and version — 8 tasks completed 2026-11-23 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 2: conary_test on Python 3 — 7 tasks completed 2026-11-26 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 3: conary_test failures — 95 tasks completed 2026-12-04 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 4: RPM capsule boot proof (aarch64) — 12 tasks completed 2026-12-05 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 5: Hosted repository server (local VM) — 18 tasks completed 2026-12-08 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 6: rMake on Python 3, first package from source — 11 tasks completed 2026-12-18 (see [TASKS-archive.md](TASKS-archive.md))

## Later (not yet planned)

- From 6.9 review: Warren lib/rmake.sh duplicates rmake_test/e2e/driver.sh start-up (configs, rmake(), node wait, secret scan); make one source the other. The Warren source stage lacks the argv sampler and the message bus bind check driver.sh has. capsule_state cannot see an epoch-only change (rpm file names carry no epoch; fc45-devel has epoch 1/2 packages). No shell-level tests for the commit-capsules hold abort or the hosted-mode commit-group/install-root failures. root_checks classify_verify parameter ld_so_conf_ok shadows the function name. commit-group.sh `group_state.py upstream ... || continue` skips a source-built name missing from the manifest quietly (caught later by require-source-built). build-notes could give the hold recovery commands (`--only source`, then `--from repo`). The source stage depends on conary and conary-policy on localhost@rmake:support, an rMake e2e label.
- Message bus has no authentication or TLS (6.7 security finding, D2): fix before multi-host builds.
- From 7.3: the rmake_scan_secret header says it scans /tmp files below $SCRATCH; the code does not (Warren lib/rmake.sh). From 7.5: the Mod/---> verify fixture is copied in tests/test_install_root_ld_so_conf.py and tests/test_root_checks.py.

- Proxy host checks (5.6c, 5.6d) are by name, so DNS rebinding of a listed name is not covered (documented).
- Done in 5.6c (was: from 5.6b): in proxy-only mode (no repositoryServer) server.py do_PUT and wsgi_hooks.putChangeset forward an unauthenticated PUT to any absolute URL the client sends (open relay / SSRF). The hosted repository is not proxy-only, so it is not exposed. do_PUT also sends no end_headers, so clients see a dropped connection after a successful forward.
- From 5.6a: conarycfg._getOpener and lib/cfg._getOpener (config and entitlement files included by https URL) do not receive trustedCerts; a private-CA include needs SSL_CERT_FILE. Wire trustedCerts through.
- User decision 2026-12-06: build the working set first (repository server on Python 3 and hosted, then rMake from lhaig/rmake [compare master and garnet], conary-policy as needed). Then rewrite client-first in Rust or Go (language open), with conary_test and run-proof.sh as the compatibility check and the Python port as reference. Publishing would mean a new name.
- From 4.10/4.11: the selftest script and commit-conary .part/root.ok wiring are partly tested by source structure only; a behaviour test of install-root leaving no root.ok after a failed check needs a root container fixture. boot-vm.sh copy_serial joins every serial*.log (fine under vz).
- From Phase 4: commit-capsules resume keys on name=version only; the repository commit stage is 515 of 618 s of the proof (one cook per capsule).
- From 4.8: conary verify reports every rpm %ghost file of a capsule as Del/Mod (ghosts are recorded as initial contents), so check 3 accepts all ghost differences; make verify treat capsule %ghost files as rpm -V does. conary verify --root resolves owners with the host's group database (files.FileFromFilesystem lookupId('/', ...)), so root-only groups show as +gid (/var/lib/dhcpcd accepted). root_checks.py tests were not mutation-checked. rpmcapsule has no fallback for rpm bindings without setKeyring.
- From 4.7a: test_provides_libexec_soname and test_capsule_etc_file_provides build binDirs/sysconfDirs by hand instead of through Provides.preProcess.
- From 3.94: a data.tar.zst deb member reaches the tar branch and fails as a tar SourceError (no zstd uncompress); _runPipeline tolerates gzip exit 2 by matching the command text 'gzip ' (a macro-ised or pigz uncompressor loses the tolerance; xz exit 2 warnings not tolerated); VCS test MARKER checks only the test cwd (argv equality is the real guard).
- From 3.86/3.93: the emulated amd64 devenv's GNU tar fails with ENOSYS (grouptest testArchFlavors, derivedtest testArchive pass with a tarfile stand-in); capsuletest testRpmFileColoring/testFileColorUsedByScript return early on non-x86_64 hosts (vacuous natively; could use archhelp.requireArch). A full amd64 baseline has never been run.
- From 3.84 (StreamCollection stale hashes: done in 3.90): _getFdCount polls every descriptor up to RLIMIT_NOFILE (could read /proc/self/fd).
- From 3.83 (softspace leftovers: done in 3.91): assertRaises clears only the top exception's traceback (chained __context__/__cause__ can still pin frames).
- From 3.82 (CHANGESET build step and cvc explain indentation: done in 3.91): mirrortest still signs with F7440D78 and could use the re-issued 7CCD34B5. The 7CCD34B5 UID still says 'expires Dec 2025'.
- From 3.81: a py3tests run from an earlier worker hung for 8 hours on a wsgi_server --workers 2 child (container from before 3.80; stopped 2026-12-04); find which py3test can hang on the server and give it a timeout.
- From 3.78: (lookaside double unquote: done in 3.89) (archive scripts and dumpcontainer: done in 3.92) urllib.parse.splituser/splitpasswd are deprecated. conarycfgtest testParsing and testIncludeUnreachableNetworkConfigFile still fail.
- From 3.76: testharness sqlharness.py:78 gives the default 'test' user canMirror (36ea7b792, not upstream); netservertest testGetNewTroveInfo now clears it locally; align with upstream or audit tests depending on it. utiltest testXMLRPCbinary no longer exercises xmlrpcDump(stream=...) (local/database.py:605 uses it): add a stream round-trip test. Harness getUrl returns 127.0.0.1 so IPCache tests (testUpdateUsesCache2) cannot see 'localhost'. base_drv.frombinary returns str(s), which turns bytes into "b'...'" on the postgresql driver. _DechunkReader.readline reads one byte at a time.
- From 3.75: Factory.openSourceFile returns bytes on Py3 (str on Py2); factory recipes reading text sources must decode (conary_test/recipes.py SimpleFactory does); decide whether the API should offer text. The recipe-strings guard also rejects PEP 758 `except A, B:` on purpose (recipes must parse on older Py3).
- From 3.77: trovetest testTroveScripts: after computeDigests(), changing compatibilityClass and recomputing makes Trove.__eq__ False although the frozen TroveInfo is equal (py3 port bug in trove.py, not arch). utiltest EBADF family now also hit testSeekableNestedFileNested (t377): likely testMassCloseFileDescriptors closing fds later tests use; fix the test's isolation. archhelp.hostArch follows os.uname, not use.Arch.
- From 3.68: utiltest testMassCloseFileDescriptors flakes with EBADF (t366 fail, t369 pass, t367 fail, t375 fail), and in t375 testPreferXZoverUNLZMA read b'' in the same run (fd-sensitive neighbours); trovestoretest testRemoval flaked in t330 and t375 (passes 3/3 on rerun); testhelp._acceptsLogLevel forwards logLevel to any **kw fn; other import-time stream defaults (recipe.py:630 logFile, formattrace and stackutil stream=sys.stderr); utiltest util.xmlrpclib uses; buildtest sourcetest out of scope: testAddArchiveMultiURL and testMultiURLMirror ('Strings must be encoded before hashing'), testAddArchivePassword, testMirrorLookaside, testRpmLookaside 1-4; checkin._printAnnotatedLine emits a trailing space on a final line without newline.
- From 3.69: no riscv64 flavor support (config/arch/riscv64, FlavorPreferences, arch detection); riscv32 ELF stays unmapped; the riscv64 ld-linux name is untested; packagepolicy.py ~2274 uses `oldname` where `oldName` is defined (NameError on the RPATH library rename path); packagepolicytest testProvides expects an x86 libdir fixture; CrossCompileTest testCrossToolProvidesRequires KeyError 'aarch64'.
- Arch (native aarch64 vs is:x86 fixtures), from 3.58: findtrovetest x3, queryreptest testRdiff2, displaytest testFileDisplayFlavor, updatecmdtest testCriticalUpdatesFlavorsWithPreScripts, sharedfiletest (one). Option: an arch-neutral fixture flavor, or an amd64 run.
- Non-arch Py3 failures found in 3.58: updatecmdtest testCriticalUpdateFails (len() of PathIdsConflictError), testCriticalUpdates and testCriticalUpdatesMultiplePreScripts ("preupdate script failed"); displaytest testFileDisplayTags (str > None), testTroveDisplayInfo* (license shown as b'GPL'); queryreptest testBuildLogDisplay, testShowFile (bytes/str writes); sharedfiletest getpwuid uid 501 x2.
- streams.MtimeStream(IntStream) defines __eq__ without __hash__; Py2 inherited the C IntStream_Hash. Probably unhashable now.
- Hash-order: sourcetest testSourceFileConflict (conflict list order), grouptest testReplaceCreatesConflict.

- Hash-order flips seen t356->t357: grouptest *CreatesConflict / testAddGroupConflicts (6, conflict message order), packagepolicytest testBadGroupInfoContents (ProcessGroupInfoPackage error order; fails on seeds 0-2,4-8). sourcetest testRDiffAndNewStatus extra inode(mtime) line (timing?).

- Expired fixture key 7CCD34B5 (2025-12-02): sigtest testSignTroveExpiration rejected ("has expired. Signature rejected"); testMirror lost its second signing key. Option: generate a second non-expiring fixture key, and re-date expiry tests relative to now.

- RPM capsule Conflicts:/Obsoletes: tags are not enforced (not Conary deps; rpm check skipped since 3.55). User accepted 2026-12-01 as Py2 parity. Options if needed: separate check-only TransactionSet raising on RPMPROB_CONFLICT, or map the tags to Conary deps.
- From 3.59: elf.c getDynSym returns symbol names (:639) and error text (:579) as bytes (elftest testGetDynSym); groupsettest testScripts compares b'# postInstall'; prelinktest testPrelink UnicodeDecodeError; verifytest testDisplay TypeError; sharedfiletest testBasicSharedFiles/testSharedFileDifferentContentTypes. grouptest testAddAllCreatesConflict and sourcetest testRDiffAndNewStatus flip with hash order.
- From 3.60: DECIDED 2026-12-02 keep ';' (user): netauth builds external pwcheck/entcheck URLs with ';' separators; Python 3.9.2+ parse_qs splits only on '&', so modern external checkers need separator=';' (wire format left unchanged). Stdlib wsgi stand-in does not de-chunk request bodies (netservertest testChunked). transporttest testHTTPProxy IncompleteRead; shimtest testShimClientFileContents b'hello'. test_http_request_bytes utf-8 assertion cannot catch an ascii encode (marshaller base64s non-ASCII). calllog/reposlog __iter__ leak an fd on an empty file. deslop find-similar not run for _dumpRequest move.
- From 3.61: trove scripts in empty test roots fail ENOENT (no /bin/sh in root): updatecmdtest testCriticalUpdates/MultiplePreScripts, rollbacktest testAbortOnErrorInPreScript; check how the Py2 harness ran them. conaryclienttest testCommitChangesetByDefaultExcluded closed-db cursor (sqldb._iterTroves). journaltest testHardLinks fileId assert (local/update.py:902), testUnlink. No py3test for update._mergeGroupChanges sort, InstallPathConflicts sort, worker re-raise. display sort py3test lives in test_deptable_none_order.py. compareFileContents integration guard weak (testBasic3/testBasicAsRoot pass with it forced True). sourcetest testDiffByFiles inode(mtime) timing flake.
- From 3.62: CONTAINER QUESTION for user: packagepolicytest testRequiresMissingPerlModule/testRequiresPerlNoBootstrapPerl need core perl File::Find (perl-File-Find, maybe perl-CGI next) in devenv. packagepolicytest TagLocaleTest testLocale: test recipe uses types.StringTypes. conary-policy eggrequires: init _havePackaging in __init__ (nit).
- From 3.63: DECISION for user: packagepolicy.py:2983-2985 looks for 'init' symbols; Py3 extension modules export PyInit_NAME, so Python extension submodule provides are silently not added to built packages. elf.c hasUnresolvedSymbols returns dlerror text as bytes (no callers). base85 decodestring zero-pads short groups and does not validate characters (pre-existing).
- From 3.64: PROPOSED 3.69: packagepolicy pythonInterpRE r'\.[a-z]+-\d\dm?' only handles 2-digit ABI tags: foo.cpython-312-x86_64-linux-gnu -> foo2-x86_64-linux-gnu, foo.cpython-312.pyc -> foo2 (wrong python provides for py3.10+). _pythonInitPrefixes: fallback version 'python3.12' from _getPythonVersionFromPath is not parsed (strip 'python'). py3test copies pythonInterpRE literal; stale comment in test_add_python_provides_passes_version. scripts/perlreqs.pl `$file = s///g` typo (missing =~).
- From 3.65: sourcetest mtime timing flakes (extra 'inode(mtime)' line when two commits land in different seconds): testRDiffAndNewStatus, testDiffSha1, testDiffByFiles; fold into 3.68 (pin mtime with os.utime in the tests, or check how Py2 avoided it).
- From 3.66: DECISIONS for user: (1) elf.c lacks EM_AARCH64: aarch64 binaries get no soname requires/provides (real packaging gap). (2) conary-policy lang.py:98 types.StringTypes -> str; phprequires.py:159-168 sorted(phpPkgList). (3) testharness LogFilter reconstruction: add() clears, compare() does not; original testutils likely the opposite (cooktest testPrep, ConfigTest3 adapted to current). Also: EnforceConfigLogBuildRequirements cfg.root reset (why did Py2 pass?); logger _redirectStreams runs before dup steps (leaves streams swapped if they raise); display.py:745-756 and cmds/metadata.py:230 print bytes OBSS items as b'GPL'; perlreqs.pl typo unobservable.
- capsuletest testScriptFailures: rpm scriptlet failure warning not captured (expected in output).

- Web repository browser (user decision 2026-11-29): the old one (conary/web, 21 kid templates in conary/server/templates, webtest.py with webunit) cannot run on Python 3 (kid and webunit are Python 2 only). Do not port it; build a new one once packages can be added to a repository (smoke test passing end to end). The 13 webtest skips stay until then.
- From 3.52: pydeps moduleFinderProxy.poll `'... exit code %n' % rc` raises ValueError (pyflakes flags it); packagepolicytest testMultiRepoPHPRequires compares str with a bytes buildLog and expects a trove order.
- From 3.51: conary/lib/http/request.py _sendData sends str to http.client (4); conary proxy chaining returns 404 (transporttest testConaryProxy/testChainedConaryProxies/testConaryProxyThroughHTTPProxy); transporttest Always200Handler writes str and int headers.
- From 3.50: grouptest testReplaceCreatesConflict flips between runs (seed sweep needed); modelupdate._redirects walk unsorted (not touched); mirrortest testUnchangedConfigFileMirrorDistRepos hits gaierror after other modules in one process (cross-module state); test_hashorder_messages runs conary_test cases in subprocesses from py3tests (slow; watch for -bb noise).
- From 3.48: rpm 6.1 rejects capsule installs with unmet deps (rpmcapsule.doApply ValueError 7; bindings lack NODEPS) - needs a decision; conary/lib/elf.c has no EM_AARCH64 case (no abi: deps on ARM, elftest testGetRPATH/testGetDynSym); testhelp.captureOutput captures fd 1 only, so stderr warnings are missed (capsuletest test02/test09/testNonRootUnpackFailures); MSI/WIM capsule fields still StringStream; sourcetest.py opens src.rpm without 'rb'.
- From 3.45: newly running RPM capsule tests: rpmhelper.readSignatureHeader UnicodeDecodeError (31), cookrpmcapsuletest FileNotFoundError (9), capsules.preload KeyError (8); squid harness fails to start (10); rpmtest testRpmLibProvidesSet segfaults in rpm._rpm; changesettest gitDiff collection tests and updatetest testUpdateMirrorOutOfDate flipped pass -> fail between t346 and t345 with no code change (check for order/state dependence).
- From 3.46: an idle client can hold the single-process standalone server for up to 30 s (handshake timeout); close_request can block on a partial TLS record; the CONNECT tunnel path parses with HTTPResponse(sock) before the handshake (unchanged from Py2); the no-trustedCerts warning fires on every HTTPS connection (user to confirm).
- From 3.47: server.py serve() `except select.error: pass` swallows every OSError on Py3; entitlementtest testEntitlements gets a 500 from the harness repository (not traced); anonymous-read success not asserted directly in test_standalone_server_auth.
- From 3.44: conary/lib/formattrace.py formatTrace writes str to a bytes backend via util._writeImpl, so cvc's crash report itself crashes.
- From 3.39: checkin.py ~1198/~1240 bytes/str; changesettest testGitDiff binary fixture uses str '\x80' (needs bytes); lib/base85.py unported (Py2 str, val /= 85); sha1Uncompress C parses path/name with "s" (surrogate-escaped names raise UnicodeEncodeError); patch.reverse drops the no-newline marker (as Py2).
- From 3.37 (corrected in 3.40): Trove/TroveInfo and files.File/InodeStream had a value hash on Py2 (StreamSet_Hash) and are unhashable on Py3; call sites do hash them: 'unhashable type: Trove' as a dict key in cooktest/derivedtest, 'unhashable type: RegularFile' in sharedfiletest.
- From 3.43: isinstance(dict) else-branches in sqllib, base_drv, options, command, pydeps, proxy_map, http/request, macros, recipe not checked for dict views reaching list code; mirrortest createConfigurationFile bytes/str (16) and conaryclient/mirror.py:364 bytes/str next.
- From 3.42: logger escapeMessage discards msg.replace; directLog has no writer callable; _becomeLogSlave dups sys.stdout.fileno() (differs from fd 1 under capture); StreamLogWriter reconfigures the global sys.stdout.
- From 3.40: changeset fileQueueCmp `a[2:] == ChangedFileTypes.diff[4:]` compares a tuple slice with bytes (never true), so ChangeSetKeyConflictError is never raised for diff conflicts; getpwuid(501) KeyError in sharedfiletest (container uid has no passwd entry).
- From 3.36: local/update.py:2783 `line[-1] != '\n'` on tag-handler pipe output (may be bytes); rpmcapsule.py:378 and repository.py:583 diff branches untested on Py3.
- From 3.35: rephelp.py:1405 rpmhelper.readHeader(open(capsule)) text mode (netservertest upload aborts, 9); changesettest.py:298 text-mode read of a .ccs.
- From 3.34: infopolicy.ExcludeDirectories.updateArgs resolves to UserGroupBasePolicy under C3 (BasePolicy on Py2), pin it; action.py genExcepthook exc_message unbound when the message already has the prefix; browse.kid `from urllib import quote`; util._handle_rc RuntimeError 49 in t334 (shell commands exit 1: gcc true.c, CFLAGS builds) not yet read.
- From 3.33: local/update.py:895 _mergeFile `headChanges[0] == '\x01'` on bytes (files.ThawFile AssertionError 76 in t333); grep other bytes[0] == '\x..' compares.
- From 3.32: netauth.py:1212 listEntitlements returns bytes from frombinary (callers/wire unverified); server/migrate.py 428/445 troveInfo version and sourceName read as bytes (likely toStr), 733/736 rewrite Dirnames/Basenames with cu.binary(x[1]) on values that may be str; base_drv.frombinary returns str(s) (b'...' repr, postgres/mysql); http_error.splitSocketError indexes an exception (error[1]); 9 InternalServerError remain in t332 (cause not yet read).

- From 3.30: netserver getPackageBranchPathIds `newVal[2] in fileIds` vs cu.frombinary() returns str(bytes) on base_drv (postgres/mysql), so the preference check silently fails there; transport.py:141/144 `"%s" % base64.b64encode(ent)` puts b'...' in X-Conary-Entitlement and webauth.parseEntitlement uses base64.decodestring (acltest entitlement tests).
- From 3.29: packagepolicytest NonUTF8FilenamesTest.testNonUTF8Filenames and recipes.py:1179 build 'invalid' paths with '\xe9' / '\200', which are valid UTF-8 on Python 3; the recipes need os.fsdecode(b'...') or '\udce9' or assertRaises(PolicyError) fails once netclient is fixed. Do not weaken the policy.
- From 3.28: logger.py 617/621: the marker is base64 bytes formatted into str and Lexer.scan compares bytes pty output against str LINEBREAKS; needs one bytes-or-text decision for Logger/Lexer, with logger tests. util.py:241 genExcepthook: BoundedStringIO is bytes-only but is fed str traces (fails before os.write).
- From 3.26: recipes/unified/conary/conary.recipe:199 invalid escape (SyntaxWarning; read only when cooking conary itself); devenv/compile_check.sh skips config/ and extensionless macro files (now covered by py3tests/test_runtime_data_sources.py).
- From 3.27: cook.py ~2312 os.write(outpipe, csFile) passes str (parent reads bytes); py3tests test_child_sys_exit_keeps_parent_sqlite_harness does not exercise real interpreter shutdown (name overstates it); the conftest pytest_runtest_protocol backstop has no test; cooktest writes testcase.recipe into the cwd (repo root).
- From 3.24: conary_test still passes str ids (changesettest.py 144-217 addFileContents('0'*16, '0'*20), repositorytest/changesettest.py:195, cooktest.py 1803-1804, filestest.py:641 sha1.set('0'*20)).
- From 3.20: packagepolicytest.py ~1453 saves sys.path by reference (`sys.oldPath = sys.path`) then edits it in place, so policyDirs stay on sys.path; copy the list as destdirpolicytest now does.
- From 3.23: libtest sigprotect testSignalException (SignalException.__str__ scans signal.__dict__; enum SIG_UNBLOCK == SIGHUP, use signal.Signals(n).name) and testCatchableList (signal.signal OSError 22 on an uncatchable signal).
- From 3.22: pre-existing pyflakes undefined name `stmt` at sqlite_drv.py ~395 (assert message in the table-field parser; NameError if the assert fires).
- From 3.16:
  - 395 sqlite CursorError (bindings count): executemany with a list of str in sqldb.getCompleteTroveSet binds each character (updatetest 121).
  - 159 sha1ToString TypeError from state.py:183 `_write`: fix the str-producing caller.
  - streams.diff TypeError 49; conarycfg.append 16; http_error.splitSocketError 16 (cookObject `_printOnError` is now task 3.18).
  - Test-side bytes asserts: changesettest testMergedConfigOrder ('CONARYCHANGESET'), trovestoretest.
  - ManifestWriter (delete=False) leaves .cf-out files when the writer is dropped on an error path; unlink on failure.
  - ReadOnlyChangeSet.writeAllContents coerces str configCache contents with toBytes; find who stores str there and make it bytes-only.
  - No py3test for the refr/withReferences path (writeContents nameEntry, writeAllContents refr branch, proxy._readNestedFile) or transport MultipartDecoder framing.
  - Pre-existing: changeset fileQueueCmp slices the tuple (a[2:]) not the tag, so the diff-conflict check never fires (also in Py2).

- From 3.14/3.15:
  - sha1helper.sha1ToString given str (31); state.py CONARYFileMissing (19); conarycfg.py:74 append unpack (16); versionops.py:73 int asString (12); trovestore callers passing str to sqlite binary() (4); http_error.splitSocketError on gaierror; transport.setEntitlements with ProtectedString; request._sendData str.
  - Workarounds to remove: netclient._dumpRequest (util.ServerProxy._request sends a str body), reposlog.reopen (calllog 'a+' should be 'ab+'; ClientCallLogger still broken), netauth._thawFlavor (deps.ThawFlavor(None) should give the empty flavor).
  - wsgi_hooks multipart bytes and Basic-auth decode have no direct py3test.
  - testChainedConaryProxies cannot open a conary proxy.
  - Recipe scan gaps: `except X, e:` parses under Python 3.14; fragments with no class line (derivedtest buildDerivation args, buildtest emptyRecipe + ..., shadowtest .replace targets) need a grep guard.
  - Some py3test still leaks testcase/ and testcase.recipe into the repo root.

- From 3.11/3.13:
  - XML-RPC receive side: XMLRPCUnmarshaller.end_base64 passes str to Binary.decode. Decide whether base64 values decode to str (toStr, the inverse of dump_string) or bytes. utiltest testXMLRPCbinary expects the Py2 latin-1 wire form.
  - transporttest testAbort and testHostnameDoesNotResolve: the XML-RPC request body reaches http.client as str.
  - repository/transport.py:141/144 b64encode(entitlement) on str.
  - rephelp.Component builds str pathIds. makeKey accepts str via toBytes, but a non-ASCII str gives a key longer than 16 bytes; fix the helper and assert len == 16.
  - manifesttest and packagepolicytest: about 38 'missing required policy SharedLibrary' (policy ordering).
  - The 28 assertRaises files were not measured individually.

- From 3.6/3.9:
  - Harness: 88 `x = self.assertRaises(...)` uses in 28 files need testhelp.TestCase.assertRaises to return the exception (fold into 3.11).
  - streamstest has 8 py2 str literals left in the test.
  - trovetest testTroveScripts: Trove != Trove(tcs) after computeDigests runs twice (sigs equality; unconfirmed).
  - rephelp.Component passes a str pathId and fileId to changeset.makeKey (3 trovetest failures).
  - Stream fields not yet audited and still bytes: capsule, MSI, RPM-obsolete, scripts, pkgCreatorData.
  - Untested behaviour: files.fieldsChanged now returns ['type'] for a full freeze.
  - conary/local/update.py os.write(fd, str) in tag scripts.
  - networking.py header join bytes/str.
  - reposlog and ClientCallLogger write bytes to text-mode logs.
  - coveragewrapper imports imp.

- From 3.7/3.8: sqldb read-only probe: BEGIN IMMEDIATE succeeds on a mode-0444 db under stdlib sqlite3, so testMigrationReadOnly fails (needs os.access or mode=ro; decide). ChangeSetFileDict.freeze still fails: "".join of bytes, and sorted() over mixed (None, x)/(bytes, bytes) keys. FileContainer names/tags and BoundedStringIO are bytes-only now: changeset.py callers passing str names (e.g. 'CONARYCHANGESET') and server.py xmlrpcDump(stream=sio) will raise TypeError when exercised (3.9/3.13). Harness: unittest assertRaises returns None in py3, so `e = self.assertRaises(...)` fails (magictest testEARErrors, rpmhelpertest x3); captureOutput stdin pseudofile has no fileno() (loggertest). util.Marshaller.dump_string removed (databasetest UpdateJobFreezeThawTests x4, 3.11). A conary_test test writes testcase.recipe into the repo root (cwd), find and fix.

- From 3.4/3.5: netauth has its own _toBytes/_text (switch to sha1helper.toBytes); netauth cache-key and md5 password changes are untested. files.UserGroupIdCache.lookupName: a '+name' that is not an int logs a warning, then raises UnboundLocalError (pre-existing).

- From 3.3: build outputs (conary/lib/elf.so, filename_wrapper.so, conary/lib/ext/*.so, conary_test/*.so) are arch specific in the shared checkout. Switching DEVENV_PLATFORM silently reuses the other arch's .so files. Add a build-arch stamp or a check in devenv/run or the baseline script. The baseline script also overwrites its outdir, so use dated outdirs. test_use_arch's x86_64 flavor assertion is loose.

- C cleanups (from 1.3 review): LongLongStream_Hash leaks a PyLong; deprecated OpenSSL SHA1_* in digest_uncompress.c; stream rich compare across different types now returns NotImplemented (Py2 raised TypeError).
- sqlite (from 1.5 review): a SELECT that starts with a comment, or WITH/PRAGMA/EXPLAIN, takes BEGIN IMMEDIATE (same as the fork); PATHTYPE is TEXT so non-UTF-8 paths fail on bind; callers passing str to binary() now raise TypeError.
- OpenPGP (from 1.6): untested paths: AES/CAST5/Blowfish secret-key decryption, RIPEMD160/MD5 S2K, v3 signature creation, user attributes, trust graph, merging keys with differing UIDs/subkeys, partial body lengths. UIDs decode with errors='replace', so two non-UTF-8 UIDs can compare equal. parseAsciiArmor now reads the whole stream. sk1-sk7.gpg raise BadSelfSignature (expected per CNY-2047, not asserted). util.py still has pyflakes leftovers (`file`, `cmp`, `xmlrpclib` at ~1350, 1459, 1492, 1784).
- From 1.8: bare `conary --help` / `cvc --help` exit 1 (mainhandler.usage rc=1, upstream). Kept; change only by decision. streams.py compares `diff == '\0'` (str) while diffs may be bytes: always False, same as before.
- From 1.7: epdb client/server bytes bugs (epdb_client.py:64,73; epdb_server.py:70,75-77).
- From 1.7: commitaction now loads only dir/name.py (imp.find_module also found packages and .so). Recipe/policy loading via SourceFileLoader writes __pycache__; build/recipe.py's path+'c' cleanup is a no-op. Non-UTF-8 file dependencies raise UnicodeDecodeError. lib/importer.py is ported but unused and untested.

- Then: install/query/rollback against a local repository, RPM encapsulation proof, build side (rMake replacement), distro decision.

## Phase 7: Phase 6 sweep gaps — 6 tasks completed 2026-12-18 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 8: rMake e2e mode isolation — 1 task completed 2026-12-18 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 9: glibc-devel pin guard tests — 2 tasks completed 2026-12-18 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 10: rMake message bus mutual TLS — 4 tasks completed 2026-12-19 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 11: Warren and rMake housekeeping — 5 tasks completed 2026-12-19 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 12: Warren labels and stage 1 support libraries — 4 tasks completed 2026-12-20 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 13: Stage 1 toolchain — 3 tasks completed 2026-12-22 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 14: Stage 2 and the self-hosting proof — 3 tasks completed 2026-12-23 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 15: Conary rpm: provisions for source troves — 1 task completed 2026-12-20 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 16: Toolchain branch protection — 1 task completed 2026-12-22 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 17: Conary chroot race — 1 task completed 2026-12-23 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 18: Tag handlers — 5 tasks completed 2026-12-24 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 19: Service integration live proof — 5 tasks completed 2026-12-25 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 20: Conary keeps edited config files on removal — 1 task completed 2026-12-26 (see [TASKS-archive.md](TASKS-archive.md))

## Phase 21: Permanent repository name and toolchain rebuild

| # | Task | PRD | Status | Notes |
|---|------|-----|--------|-------|
| 21.1 | One setting for the Warren repository host and one for the capsule host; scripts, modules, recipes and tests read them; a test refuses localhost@warren in tracked files outside docs/ (US-001) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | DONE (2026-12-26) | warren 169ff78: repository.conf holds both hosts, read by the shell scripts and by repository.py; recipes spell the host out and a test compares them; hosted Conary and rMake configurations name both hosts. 6 breaks caught. Warren suite 1801 passed, 106 skipped; 45 root cases passed. The new host is not served yet (21.2). |
| 21.2 | repo-vm.sh serves repo.warrenlinux.org as a second repository next to localhost, own database and contents, certificate covers the name; localhost unchanged (US-002) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.1 |
| 21.3 | Backup of both repositories to a place outside the laptop, database first, encrypted; restore rehearsed in a throwaway VM (US-003) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.2; target to be named by the user |
| 21.4 | Rebuild tools and stage 1 on repo.warrenlinux.org from the Fedora capsules, with the final recipes and all test suites (US-004) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.3; user approves the label writes |
| 21.5 | Rebuild stage 2 there; compare with localhost@warren:1 and :1-devel, every difference explained (US-004) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.4 |
| 21.6 | Rebuild zlib-ng-compat, warren-tag-handlers and chrony on repo.warrenlinux.org@warren:1 (US-004) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.5 |

## Phase 22: Build tools from source

| # | Task | PRD | Status | Notes |
|---|------|-----|--------|-------|
| 22.1 | Survey of the 61 source packages: version, URL, licence, build tools and libraries, patches; script orders them and fails on a cycle; user approves the tool list (US-008) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO |  |
| 22.2 | make, tar, patch, perl, gettext, autoconf, automake, libtool, pkgconf, flex, gperf and others from the survey on :1-devel, built by the stage-2 toolchain (US-009) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.5, 22.1; may be split after the survey |
| 22.3 | ninja and meson on :1-devel; check of the Fedora capsules in every chroot against an allowed list that only gets shorter (US-009) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 22.2 |
| 22.4 | bison, tcl, expect and dejagnu rebuilt on :1-devel (US-016) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.5 |

## Phase 23: Core image from source

| # | Task | PRD | Status | Notes |
|---|------|-----|--------|-------|
| 23.1 | glibc, gcc runtimes, gmp and mpfr from source in the image under the Fedora userland; dependency checks on, file dependencies such as /bin/sh checked first; boots in QEMU and Lima (US-010) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.5 |
| 23.2 | 26 base libraries on :1 with test results and provides comparison; image boots (US-011) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 22.3, 23.1; to be split after the survey |
| 23.3 | Shell and core tools from source, SELinux as a build option that is off; image boots (US-012) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 23.2 |
| 23.4 | util-linux, e2fsprogs, shadow-utils, PAM, sudo and openssh from source; login, sudo and setuid checks in the VM (US-013) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 23.3 |
| 23.5 | Warren base files in place of the Fedora identity, presets, setup and filesystem packages (US-014) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 23.3 |
| 23.6 | Final proof: install from an empty root, boot, list of remaining Fedora RPMs, rebuilds without the replaced capsules (US-015) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 23.4, 23.5 |

## Phase 24: Publishing

| # | Task | PRD | Status | Notes |
|---|------|-----|--------|-------|
| 24.1 | Signed packages with a Warren release key; clients refuse unsigned, wrongly signed and changed packages (US-005) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.6; user decides where the key is kept |
| 24.2 | Server on nomad-prod: tests on x86_64 and PostgreSQL 17 with TLS, memory measured, own volume, upload port, backup without expiry (US-006) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 21.6; user approves every production change |
| 24.3 | Command that copies :1, :1-devel and :tools with their sources to the server; lists first, refuses other labels and unsigned packages (US-007) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 24.1, 24.2 |
| 24.4 | Others can build: checkout and cook with a read account, published build requirements check, documentation page (US-016) | [prd-warren-core-from-source.md](active/prd-warren-core-from-source.md) | TODO | needs: 22.4, 24.3 |
