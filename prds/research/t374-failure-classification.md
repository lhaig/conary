# Task 3.74 classification of the t371 unknown failures and other skips

Baseline: tmp/baseline-20261203-t371 (2598 pass / 165 fail / 69 skip). Rerun of the 96 unknown ids at HEAD f1c39d1a2 (includes 3.73): tmp/t374/*.xml, 94 still fail, 2 pass (ISO, resolved by 3.73).
Membership is recomputed with devenv/triage.py report() (cls["unknown"], 96 ids; skips: status skipped and skip_group()==other, 61 ids). The task text says "157 = unknown 96 + other 61"; the "other" 61 are skips, not failures.

## 1. Failures: cause groups (96 tests)

Owner key: 3.75/3.76/3.77 = planned tasks; N1..N6 = proposed new tasks (section 5). Side says whether the fix is in test code or production. Confidence is stated per group; "unexplained" groups are listed with traceback tails in section 6.

| Group | Cause group | Cause category | Fix site (file:line) | Side | Count | Owner | Confidence |
|---|---|---|---|---|---|---|---|
| A1 | Test hard-codes x86/x86_64 and raises NotImplementedError on other arches | arch fixture | conary_test/updatetest.py:972,1022,1043; acltest.py:401; deptest.py:40; cooktest.py:259,303,787; grouptest.py:863,914,951; packagepolicytest.py:5221; rollbacktest.py:109 | test | 13 | 3.77 | confirmed (the test source raises unconditionally; message names the arch) |
| A2 | Repository fixture built with is:x86, lookup on native aarch64 finds nothing | arch fixture | break: conary/repository/findtrove.py:366,369; fix: fixtures in conary_test/repositorytest/findtrovetest.py:98,749, loadrecipetest.py:636-637, queryreptest testRdiff2, displaytest testFileDisplayFlavor, updatecmdtest testCriticalUpdatesFlavorsWithPreScripts | test | 6 | 3.77 | confirmed (every message ends 'Closest alternate flavors found: [is: x86]'; loadrecipetest builds group-super with flavor='is:x86') |
| A3 | x86 expectations in build/policy tests; policy correctly drops ELF32/x86 deps on aarch64 | arch fixture | production is right: conary/build/packagepolicy.py:3641 (allowableIsnSets filter), 2289-2300; fix in tests: packagepolicytest.py:4067,4711,6070, capsulepolicytest.py:519,602, cooktest.py:1118 | test | 6 | 3.77 | inferred from code plus probe (elf.inspect reads the ELF32 x86 fixtures fine; policy then filters them by host isnset) |
| R1 | ISO archive extraction: no isoinfo in the image | resolved-at-HEAD (missing tool, fixed by 3.73) | conary/build/source.py:_extractFilesFromISO (devenv/Dockerfile genisoimage) | env | 2 | 3.73 (done) | confirmed (rerun at f1c39d1a2: both pass) |
| E1 | cvs, hg and svn are not in the devenv image; vcInit/vcCheckout use os.system and ignore the failure | missing tool/env | devenv/Dockerfile; conary_test/cvctest/vercontroltest.py:44 (breaks), 172-262 (os.system helpers) | env | 3 | new (N1) | confirmed (which cvs hg svn svnadmin: none present; checkout dir never created) |
| E2 | perl CGI module missing (File::Find is now present) | missing tool/env | devenv/Dockerfile (perl-CGI); conary_test/cvctest/buildtest/packagepolicytest.py:3790,3852 | env | 2 | new (N1) | confirmed (perl -MCGI: Can't locate CGI.pm; perl -MFile::Find loads) |
| E3 | conary/constants.py is checked in with changeset = '' | missing tool/env (build stamp) | conary/constants.py:19 (from constants.py.in:19); conary_test/cmdlinetest.py:87 | env | 1 | new (N6) | confirmed |
| E4 | CONARY state file written into cwd=/src; macOS bind mount is case-insensitive so it collides with the conary/ directory | harness gap (host fs) | conary_test/cmdlinetest.py:1372 (test writes CONARY into cwd, should chdir to self.workDir) | test | 1 | new (N6) | confirmed (probe: cwd stays /src, no chdir; ls CONARY lists conary/) |
| S1 | sqlite read-only probe: BEGIN IMMEDIATE succeeds on a 0400 db, so OldDatabaseSchema/ReadOnlyDatabase is never raised where expected | real Py3 semantics (sqlite3 module) | conary/dbstore/sqlite_drv.py:115,141 (needs os.access or mode=ro); conary/local/schema.py:978 shows the downstream KeyError 'MigrateTo_2' | production | 2 | new (N2) | confirmed against TASKS Later 'From 3.7/3.8' (read-only probe) and the traceback |
| S2 | Legacy conarydb fixtures hold binary fileId in TEXT-affinity columns; sqlite3 raises 'Could not decode to UTF-8 column fileId' | bytes/str at conary/local/schema.py:550-553 (migration read of DBTroveFiles) | conary/local/schema.py:550,553 (read the column as BLOB: CAST or cursor text_factory=bytes); also dbstore/base_drv.py:202 where it surfaces | production | 3 | new (N2) | confirmed (full traceback: schema.py:553 -> base_drv.fetchone) |
| S3 | Generator holds a cursor after the database is closed | real Py3 semantics (generator/cursor lifetime) | conary/local/sqldb.py:1336 (_iterTroves loop over cu); base_drv.py:202 | production | 1 | new (N2) | confirmed (traceback) and matches TASKS Later 'From 3.61' |
| S4 | _mergeFile: fileId of the twm-merged hardlinked file differs from the recorded one | real Py3 semantics / bytes-str in file streams (unexplained beyond the assert) | conary/local/update.py:911 | production | 1 | new (N2) | site confirmed, root cause not found (Later 'From 3.61' says the same) |
| B1 | Test-side str/bytes: HTTP handlers and helpers written for Py2 | bytes/str at test sites | conary_test/cvctest/buildtest/sourcetest.py:1398 (open(archpath) text mode in do_GET); lookasidetest.py:692 (wfile.write(str)) and 713 (same in authRequester); cookmsicapsuletest.py:115 and cookwimcapsuletest.py:106 (isinstance(filename, bytes) should be str, then each character is iterated as a file name) | test | 4 | 3.75 | confirmed (stderr of testMirrorLookaside shows UnicodeDecodeError in do_GET; FileNotFoundError '/src/conary_test/archive/S' and '/t' are single characters) |
| B2 | digestlib.sha1().update(str) for multi-URL mirror names | bytes/str at conary/build/source.py:236 | conary/build/source.py:236 (s.update(src): encode, as elsewhere) | production | 2 | 3.75 | confirmed (traceback source.py:659 -> 236) |
| B3 | http.server (3.12+) collapses a leading '//' in self.path; test expects '//archive-1.*' | real Py3 semantics (stdlib http.server) | conary_test/cvctest/buildtest/lookasidetest.py:485,498 (expected lists); note at :655 already describes the behaviour | test | 1 | 3.75 | confirmed (actual list has single slashes) |
| B4 | scripts/ccs2tar hands sys.stdout (text) to tarfile | bytes/str at scripts/ccs2tar:65,130 | scripts/ccs2tar:65 (use sys.stdout.buffer), 130 (write bytes) | production | 1 | new (N3) | confirmed (script run: TypeError write() argument must be str, not bytes at tarfile close) |
| B5 | Entitlement generator child: traceback.print_exc(sys.stderr) is print_exc(limit=sys.stderr) on Py3, and output is joined as str | removed/changed API (traceback.print_exc signature) plus bytes/str | conary/conarycfg.py:1001 (file=sys.stderr; failure raises TypeError inside the except, child writes nothing), 1032-1044 (''.join of os.read bytes) | production | 1 | new (N3) | confirmed by code read plus message 'no output on stderr' |
| B6 | util.urlSplit only unquotes user/password on Python 2.7 | real Py3 semantics (urllib.parse.splituser/splitpasswd stopped unquoting) | conary/lib/util.py:1595-1602 (drop the version_info == (2, 7) gate) | production | 1 | new (N3) | confirmed (probe: urlSplit('http://u:p%20a%20s%20s@...') returns 'p%20a%20s%20s') |
| B7 | XML-RPC receive side and a removed alias | bytes/str at util.XMLRPCUnmarshaller; test-side util.xmlrpclib | conary/lib/util.py end_base64 (utiltest.py:698 expects the Py2 latin-1 wire form); conary_test/libtest/utiltest.py:934 (util.xmlrpclib no longer exists) | production + test | 2 | 3.76 | confirmed against TASKS Later 'From 3.11/3.13' and 'From 3.68' |
| B8 | MSI components stored in a StringStream-typed field | bytes/str in streams (unexplained beyond TASKS note) | conary_test/cvctest/buildtest/windowsactiontest.py:243 (breaks); conary/trove.py capsule.msi components (Later 'From 3.48') | production | 1 | new (N5) | inferred from TASKS Later; not traced |
| T1 | Tag handler output lost or reformatted | harness gap / bytes-str (partly unexplained) | conary/local/update.py:2761 (forked child writes the exec error with sys.stderr.write, which under pytest is not fd 2); testTagExecution leading space on lines 2+ (conary_test/tagtest.py:420) not traced | production | 2 | new (N5) | testTagHandlerDoesNotExist confirmed by code read; testTagExecution unexplained |
| N1 | Server stand-ins and HTTP client behaviour | server stand-in / real Py3 semantics | netservertest.py:446 (wsgi stand-in does not de-chunk: body starts '1201\n'); transporttest.py:358 -> conary/lib/http/opener.py:363 IncompleteRead; netclienttest.py:1106 (IPCache empty, unexplained); proxytest.py:104 (ProxyUnitTest has no .mock: not a testhelp.TestCase); entitlementtest 500 from the harness repository (not traced, Later 'From 3.47'); openertest.py:117 -> conary/lib/http/opener.py:297 (RequestError args[0] is an OSError instance on Py3) | mixed | 6 | 3.76 | testChunked, testHTTPProxy and proxytest confirmed against Later; the other three unexplained |
| P1 | Trove/RPM scripts run in an empty test root with no /bin/sh | missing tool/env (harness root layout) | conary/local/database.py:2312 (PreScriptError), conary/conaryclient/update.py:3479; conary_test/capsuletest.py:630 (rpm prints 'failed to exec scriptlet interpreter /bin/sh') | test/harness | 4 | new (N4) | confirmed for capsuletest (message names /bin/sh); the preupdate ones match Later 'From 3.61' (ENOENT), not re-traced |
| P2 | Py2 syntax inside test recipe strings | py2 code in tests | conary_test/cvctest/buildtest/buildtest.py:1203-1218 ('except TypeError, err' parses on 3.14+ as a tuple, so 'err' is a NameError); derivedtest.py (mode = 07555 in recipe) | test | 2 | 3.75 | confirmed (NameError name 'err'; SyntaxError leading zeros) |
| P3 | Python 3.13+ tracebacks (caret lines, '...<4 lines>...') inside recipe load errors | real Py3 semantics (traceback format) | conary/build/loadrecipe.py:319,346 (error text embeds traceback.format_exc); tests loadrecipetest.py:405,464 | test (or strip carets in production) | 2 | 3.75 | confirmed (full diff shows '^^' and '...<4 lines>...') |
| P4 | Python stdlib text/behaviour drift, test expectations only | real Py3 semantics | conary_test/optionstest.py:65 (optparse 3.13+: 'requires 1 argument'); expansiontest.py:77 (re.escape no longer escapes '/'); conary_test/conarycfgtest.py:818 (w[-1].message is a Warning, wrap in str()); libtest/magictest.py:73 vs conary/lib/magic.py:167-190 (zipfile now opens Transmitter.car); cvctest/buildtest/explaintest.py:73 vs conary/build/explain.py:225 (3.13 strips docstring indent at compile time) | test (explain and magic could be production) | 5 | new (N6) | confirmed from assertion text |
| P5 | Expected order is Py2 dict/set order; Py3 order is deterministic and different | real Py3 semantics (order expectation), deterministic | tests: capsuletest.py:70 (idMap order, trove.py:2004), capsulepolicytest.py:241,318, grouppolicytest.py:70, usergrouptest.py:519,537; fix by sorting expected or compare as sets | test | 6 | new (N6) | confirmed (identical failure message at PYTHONHASHSEED 0,1,2,3,4: tmp/t374/seed*.xml) |
| P6 | Group path-conflict report differs from the Py2 expectation | order or algorithm (deterministic; hash-order notes in Later cover other tests) | conary/build/grouppolicy.py:114 (GroupPathConflicts); conary_test/cvctest/buildtest/grouptest.py:1991,2119 | unknown (test or production) | 2 | 3.75 | deterministic at seeds 0-4; testPathHashConflicts reports '2 troves share 21 paths', expected '3 troves share 1', so it is a selection difference, not only ordering |
| P7 | Set iteration order seeds the buildRequires list | hash order (seed-dependent) | conary/build/packagerecipe.py:575-588 (keepBuildReqs set); test crosscompiletest.py:64 | test (or sort in production) | 1 | new (N6) | confirmed (failure message differs between PYTHONHASHSEED 0, 1 and 3) |
| H1 | Policy progress 'Running policy: X\r' lands in the captured stream and glues to the next log line | harness gap / import-time stream default | conary/build/recipe.py:630 (logFile = sys.stdout bound at import), 641 (write with \r, no newline); tests cooktest.py:2158,2319 | production or harness | 2 | 3.75 | partly confirmed (captured line list shows '...reportMissingBuildRequires\r+ looking up pathids'); why Py2 did not see it is not established |
| H2 | stdout and stderr interleave differently in captureOutput | harness gap | testharness/testrunner/testhelp.py:187 (captureOutput); expectation at conary_test/deptest.py:922 | harness | 1 | new (N6) | confirmed by diff (same lines, warning first) |
| M1 | reportMissingBuildRequires.updateArgs mock is never reached | harness gap (suspected: policy class loaded twice) - unexplained | conary_test/cvctest/buildtest/buildtest.py:1436,1874 (assert on reportedBuildReqs); mock at buildtest.py:~1425; policy at conary/build/packagepolicy.py:4815 | unknown | 2 | 3.75 | unexplained: reportedBuildReqs stays empty. Traceback tail: AssertionError: Items in the second set but not the first: 'desktop-file-utils:runtime' |
| M2 | XMLCatalogEntry with catalogDir='/ue': b.xml missing after install while a.xml in /etc/xml is fine | unexplained | conary_test/cvctest/buildtest/buildtest.py:107; conary/build/build.py:3496-3510 | unknown | 1 | 3.75 | unexplained. Tail: FileNotFoundError: .../work/ue/b.xml. xmlcatalog exists; build.py makes the directory. |
| M3 | Expired fixture key 7CCD34B5 (2025-12-02) | flake-class (time-dependent fixture) | test fixture key (conary_test/archive keyring) and conary_test/cvctest/sigtest.py testSignTroveExpiration | test | 1 | new (N6) | confirmed against Later 'Expired fixture key'; error text 'has expired. Signature rejected' |
| M4 | Info (user/group) packages: contents not found after install | unexplained | conary_test/cvctest/usergrouptest.py:67,367 (open of etc/conary/userinfo/foo, groupinfo/foo) | unknown | 2 | new (N5) | unexplained. Tail: FileNotFoundError: .../work/etc/conary/userinfo/foo. Related to P5 (built[0] order) but separate. |
| M5 | RPM capsule/binding behaviour on rpm 6 | unexplained / real Py3-or-rpm semantics | cookrpmcapsuletest.py:943 (/etc missing after ghost install, Later 'From 3.45'); scripttest/rpmtest.py:216 (ts.run did not install; Later 'From 3.48' rpm 6 dep checks); rpmhelpertest.py:346 (2 fds still open: test leaves open(...) objects alive in a traceback frame cycle, test-side) | mixed | 3 | new (N5) | unexplained for the first two; fd leak inferred |

Test ids per group:

- **A1** (13, 3.77): acltest.AclTest::testBasicAcls, cvctest.buildtest.cooktest.CookTest::testFlavors, cvctest.buildtest.cooktest.CookTest::testLibDirsFlavored, cvctest.buildtest.cooktest.CookTest::testOverrides, deptest.DepTest::testDependencies, cvctest.buildtest.grouptest.GroupTest::testArchFlavors, cvctest.buildtest.grouptest.GroupTest::testFlavors, cvctest.buildtest.grouptest.GroupTest::testIdenticalFlavors, cvctest.buildtest.packagepolicytest.FlavoredLibdirsTest::testFlavoredLibdirsTest1, rollbacktest.RollbackTest::testConflictOnRollback, updatetest.UpdateTest::testLdconfig, updatetest.UpdateTest::testLdconfigConfD, updatetest.UpdateTest::testLdconfigSubRoot
  - Triage 'unknown' because the exception is NotImplementedError, not an arch class. 3.77 scope text lists neither acltest, deptest, rollbacktest, cooktest nor grouptest, and 3.75 counts cooktest 6 / grouptest 7 although 4 of those 13 here belong to 3.77.
- **A2** (6, 3.77): repositorytest.findtrovetest.FindTroveTest::testFindTroves, repositorytest.findtrovetest.FindTroveTest::testFindTrovesWithAffinityAndMultipleLabels, displaytest.DisplayTest::testFileDisplayFlavor, queryreptest.RepQueryTest::testRdiff2, updatecmdtest.UpdateCmdTest::testCriticalUpdatesFlavorsWithPreScripts, cvctest.buildtest.loadrecipetest.RecipeTest::testLoadFromGroup
  - Not proven on amd64 (no emulated rerun). testLoadFromGroup surfaces as RecipeFileError (loadrecipe.py:378) because nvfDict is empty; loadrecipetest is in 3.75's list, so move it to 3.77.
- **A3** (6, 3.77): cvctest.buildtest.cooktest.MultipleMainPackageTest::testMultipleMainPackagesDifferentFlavors, cvctest.buildtest.packagepolicytest.RequiresTest::testInternalRpathWithMultipleFlags, cvctest.buildtest.packagepolicytest.ProvidesTest::testProvides, cvctest.buildtest.packagepolicytest.EnforceStaticLibBuildRequirementsTest::testEnforceStaticLibBuildRequirements, cvctest.buildtest.capsulepolicytest.RpmCapsuleTest::testRPMCapsuleDeps, cvctest.buildtest.capsulepolicytest.RpmCapsuleTest::testRPMCapsuleSharedDeps
  - capsulepolicytest expects 'abi: ELF32(SysV x86)' and soname deps, gets 'rpm:' deps. testProvides is the 3.69 Later note ('expects an x86 libdir fixture'). testEnforceStaticLibBuildRequirements expects /usr/lib on a host whose libdir is /usr/lib64.
- **R1** (2, 3.73 (done)): cvctest.buildtest.sourcetest.SourceTest::testISOArchiveJoliet, cvctest.buildtest.sourcetest.SourceTest::testISOArchiveRockRidge
  - Both pass in tmp/t374/conary_test_cvctest_buildtest_sourcetest.xml.
- **E1** (3, new (N1)): cvctest.vercontroltest.CvsTest::testVersions, cvctest.vercontroltest.MercurialTest::testVersions, cvctest.vercontroltest.SvnTest::testVersions
  - Option: install the tools, or make the three classes skip via requireBinary like ccs2tartest does.
- **E2** (2, new (N1)): cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresMissingPerlModule, cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPerlNoBootstrapPerl
  - Updates the 3.62 Later container question: File::Find is installed now, CGI is what is missing. Resolves the two TASKS Later perl tests.
- **E3** (1, new (N6)): cmdlinetest.CmdLineTest::testVersion
  - Needs a stamp step in devenv or the assertion relaxed.
- **E4** (1, new (N6)): cmdlinetest.CmdLineTest::testBadContext
  - Would pass on a case-sensitive checkout. The same cwd-relative writes exist elsewhere (the untracked testcase.recipe at the repo root).
- **S1** (2, new (N2)): localtest.sqldbtest.SqlDB::testMigrationReadOnly, localtest.errorstest.ErrorOutputTest::testDatabaseSchemaErrors
  - testDatabaseSchemaErrors fails at schema.py:978 because version 1 + chmod 0400 should raise OldDatabaseSchema before the migration loop.
- **S2** (3, new (N2)): localtest.sqldbtest.SqlDB::testVersion2Migration, localtest.sqldbtest.SqlDB::testVersion3Migration, localtest.sqldbtest.SqlDB::testVersion11Migration
  - testVersion11Migration hits it via schema.py:679 -> 553 (M10 forced run). Re-check after the fix: removing this signature may expose the next one.
- **S3** (1, new (N2)): clienttest.conaryclienttest.ConaryClientTest::testCommitChangesetByDefaultExcluded
- **S4** (1, new (N2)): journaltest.JournalTest::testHardLinks
  - Follow-on of 3.36 (fileStreamIsDiff). testUnlink in the same class was listed in Later too.
- **B1** (4, 3.75): cvctest.buildtest.sourcetest.TestBadaddSource::testMirrorLookaside, cvctest.buildtest.lookasidetest.LookAsideTest::testCookies, cvctest.buildtest.cookmsicapsuletest.CookTestWithMSICapsules::testCookWithMSICapsule, cvctest.buildtest.cookwimcapsuletest.CookTestWithWIMCapsules::testCookWithWIMCapsule
  - 3.75 scope names sourcetest/lookaside but not the cook msi/wim capsule tests: amend.
- **B2** (2, 3.75): cvctest.buildtest.sourcetest.TestBadaddSource::testAddArchiveMultiURL, cvctest.buildtest.sourcetest.TestBadaddSource::testMultiURLMirror
  - Listed in TASKS Later 'From 3.68' (testAddArchiveMultiURL, testMultiURLMirror).
- **B3** (1, 3.75): cvctest.buildtest.lookasidetest.LookAsideTest::testRepoCooksDoNotReDownload
- **B4** (1, new (N3)): scripttest.ccs2tartest.Ccs2TarTest::testCcs2Tar
- **B5** (1, new (N3)): conarycfgtest.EntitlementTest::testFailedEntitlements
  - Grep for other print_exc(sys.stderr) / print_exception callers in conary/ in the same task.
- **B6** (1, new (N3)): libtest.utiltest.UrlTests::testUrlSplitUnsplit
  - A real credential bug, not only a test: passwords with %XX escapes are sent quoted. Could equally join 3.76.
- **B7** (2, 3.76): libtest.utiltest.UtilTest::testXMLRPCbinary, libtest.utiltest.UtilTest::testBadXmlrpcData
  - 3.76 names 10 triage network failures; these two are in utiltest, so amend its scope.
- **B8** (1, new (N5)): cvctest.buildtest.windowsactiontest.WindowsActionTest::testPersistingComponentInformation
  - windowsactiontest has 3 more bytes/str failures in the non-unknown class.
- **T1** (2, new (N5)): tagtest.TagTest::testTagHandlerDoesNotExist, tagtest.TagTest::testTagExecution
  - Related Later notes: update.py:2795 line[-1] != '\n' on pipe lines.
- **N1** (6, 3.76): repositorytest.netrepostest.netservertest.NetServerTest::testChunked, repositorytest.transporttest.TransportTest::testHTTPProxy, repositorytest.netclienttest.ServerProxyTest::testUpdateUsesCache2, repositorytest.netrepostest.proxytest.ProxyUnitTest::testGetChangeSet, entitlementtest.EntitlementTest::testEntitlements, libtest.httptest.openertest.OpenerTest::testFatalErrors
  - netclienttest and netservertest unknown tests are already inside 3.76's counts (6 and 5), no double count. transporttest, entitlementtest and openertest are not in 3.76's text: amend.
- **P1** (4, new (N4)): capsuletest.CapsuleTest::testScriptFailures, updatecmdtest.UpdateCmdTest::testCriticalUpdates, updatecmdtest.UpdateCmdTest::testCriticalUpdatesMultiplePreScripts, rollbacktest.RollbackScriptsTest::testAbortOnErrorInPreScript
  - Also: PreScriptError message prints the script as "b'#!/bin/sh...'" (database.py:2312 formats bytes with %s).
- **P2** (2, 3.75): cvctest.buildtest.buildtest.ReplaceTest::testFailReplaceInit, cvctest.buildtest.derivedtest.DerivedPackageTest::testSetUGid
  - derivedtest is not in 3.75's list: amend. Triage's py2 class misses both (the exception is CookError/LoadRecipeError).
- **P3** (2, 3.75): cvctest.buildtest.loadrecipetest.RecipeTest::testLoadRecipeFails, cvctest.buildtest.loadrecipetest.RecipeTest::testLoadRecipeInRecipeFails
  - triage.py glitch: testLoadRecipeInRecipeFails gets exception type '-         ^' because FRAME/EXC parse takes a caret line as the final exception line; not fixed here (read-only).
- **P4** (5, new (N6)): optionstest.ConaryCfgTest::testBadParams, cvctest.buildtest.expansiontest.PackageRecipeTest::testGlobBasics, conarycfgtest.EntitlementTest::testParsing, libtest.magictest.MagicTest::testCarArchive, cvctest.buildtest.explaintest.ExplainTest::testFormatDoc
  - explain.py:225 changes user-visible help text, so it is the one candidate for a production fix.
- **P5** (6, new (N6)): capsuletest.CapsuleTest::test01_Trove, cvctest.buildtest.capsulepolicytest.RpmCapsuleTest::testRPMCapsuleDepCulling, cvctest.buildtest.capsulepolicytest.RpmCapsuleTest::testRPMCapsuleKernelModMerging, cvctest.buildtest.grouppolicytest.GroupPolicyTest::testTroveVersionsOnBranch, cvctest.usergrouptest.UserGroupInfoRecipeTest::testUserPolicyInvocation, cvctest.usergrouptest.UserGroupInfoRecipeTest::testUserPolicyInvocation2
  - KernelModMerging has the same six deps in both lists, only the order differs. usergrouptest asserts built[0] is info-foo:group.
- **P6** (2, 3.75): cvctest.buildtest.grouptest.GroupTest::testPathConflictExceptions, cvctest.buildtest.grouptest.GroupTest::testPathHashConflicts
  - grouptest is in 3.75 (counted 7: these 2, 3 arch tests that move to 3.77, 2 non-unknown).
- **P7** (1, new (N6)): cvctest.buildtest.crosscompiletest.CrossCompileReqTest::testDefineCrossRequirements
- **H1** (2, 3.75): cvctest.buildtest.cooktest.MultipleMainPackageTest::testCookPromotesMetadata, cvctest.buildtest.cooktest.MultipleMainPackageTest::testCookPromotesMetadataNoRepos
  - Same family as TASKS Later 'From 3.68' import-time stream defaults. NoRepos message is expected in the same glued line.
- **H2** (1, new (N6)): deptest.DepTest::testKeepRequiredWithOverlappingFiles
  - TASKS Later 'From 3.48' says captureOutput merges poorly.
- **M1** (2, 3.75): cvctest.buildtest.buildtest.DesktopfileTest::testDesktopfileTest1, cvctest.buildtest.buildtest.TestReportMissingBuildReqs::testActionSuggestsBuildReqs
  - Needs a probe of which class object the recipe's policy instance uses (the mock patches packagepolicy.reportMissingBuildRequires).
- **M2** (1, 3.75): cvctest.buildtest.buildtest.XMLCatalogTest::testXMLCatalogTest1
- **M3** (1, new (N6)): cvctest.sigtest.SigTest::testSignTroveExpiration
  - Raised from conary/repository/netclient.py:174.
- **M4** (2, new (N5)): cvctest.usergrouptest.UserGroupInfoRecipeTest::testUserInfoRecipe, cvctest.usergrouptest.UserGroupInfoRecipeTest::testSupplementalGroupInfoRecipe
- **M5** (3, new (N5)): cvctest.buildtest.cookrpmcapsuletest.CookTestWithRPMCapsules::testRpmGhostSharing, scripttest.rpmtest.RpmTest::testTestSuiteRpmLockOverride, rpmhelpertest.RPMHelperTest::testExtractRpmPayloadFdLeak
  - Tails: FileNotFoundError .../root/etc/fake; AssertionError False is not true (root2/normal); AssertionError 2 != 0.

### Totals by owner

- 3.73 (done): 2
- 3.75: 18
- 3.76: 8
- 3.77: 25
- new (N1): 5
- new (N2): 7
- new (N3): 3
- new (N4): 4
- new (N5): 8
- new (N6): 16

## 2. Scope amendments for the planned tasks

- **3.77** (arch): add the 13 NotImplementedError tests (acltest testBasicAcls, deptest testDependencies via getFlavor, rollbacktest testConflictOnRollback, cooktest testFlavors/testLibDirsFlavored/testOverrides, grouptest testArchFlavors/testFlavors/testIdenticalFlavors, packagepolicytest testFlavoredLibdirsTest1, updatetest testLdconfig x3 is already named), the 6 TroveNotFound/no-match tests (incl. loadrecipetest testLoadFromGroup), and 6 x86-expectation tests (cooktest testMultipleMainPackagesDifferentFlavors, packagepolicytest testInternalRpathWithMultipleFlags/testProvides/testEnforceStaticLibBuildRequirements, capsulepolicytest testRPMCapsuleDeps/testRPMCapsuleSharedDeps). From the non-unknown arch class also trovetest testTroveScripts, sharedfiletest testBasicSharedFiles and packagepolicytest UserGroupInfoTest x2 (not named in the 3.77 text). 25 unknown plus 9 non-unknown = 34 tests, up from the roughly 12 the text names.
- **3.75** (build leftovers): counts shrink. cooktest 6 -> 2 (testCookPromotesMetadata, NoRepos; 4 are arch and move to 3.77), grouptest 7 -> 4 (testPathConflictExceptions, testPathHashConflicts, plus the 2 non-unknown; 3 are arch), loadrecipetest 4 -> 3 (testLoadFromGroup moves to 3.77), sourcetest 8 stays (2 ISO now pass; the 8 = testMirrorLookaside, testAddArchiveMultiURL, testMultiURLMirror, 4 non-unknown, 1 network). Add: cookmsicapsuletest and cookwimcapsuletest (test-side isinstance(bytes)), lookasidetest testCookies and testRepoCooksDoNotReDownload, derivedtest testSetUGid (octal in recipe), buildtest testXMLCatalogTest1 and the two reportMissingBuildRequires mock tests (unexplained). Production fixes there (source.py:236) need py3tests; the rest are test-side.
- **3.76** (network): netclienttest (6) and netservertest (5) already include their 1 unknown each (testUpdateUsesCache2, testChunked); no double count. Add transporttest testHTTPProxy, proxytest testGetChangeSet (test-side, no .mock), entitlementtest testEntitlements (500, untraced), openertest testFatalErrors, utiltest testXMLRPCbinary and testBadXmlrpcData. Move util.urlSplit (B6) here or to N3.

## 3. Skips in the "other" bucket (61, not failures)

| Reason group | Count | Ids | Action |
|---|---|---|---|
| Upstream known-broken or disabled in the original suite (CNY/CNP tracker ids, 'Should leave old glib around', 'Broken in hg rev', openpgp trust/CNY-2047, flaky SSL test, 'Devise a more realistic test') | 25 | clienttest.updatetest.ClientUpdateTest::testEraseWeakRef; clienttest.updatetest.ClientUpdateTest::testLocalUpdates5; clienttest.updatetest.ClientUpdateTest::testPathHashDiffPackagesRemain; clienttest.updatetest.ClientUpdateTest::testPathHashDiffPackagesRemain2; clienttest.updatetest.ClientUpdateTest::testSubGroupsHaveDifferingDefaults; clienttest.updatetest.ClientUpdateTest::testUpdateAllTrovePinnedAndUnpinned; cvctest.buildtest.destdirpolicytest.FixupMultilibPathsTest::testFixupMultilibPathsPythonScript; cvctest.buildtest.destdirpolicytest.FixupMultilibPathsTest::testPackageSpecMultilibPaths; cvctest.buildtest.grouptest.GroupTest::testAddRedirectFailsBecauseOfSearchPath; cvctest.buildtest.grouptest.GroupTest::testReplaceFromAddAll; cvctest.shadowtest.ShadowTest::testMissingFiles; libtest.openpgptest.OpenPGPMessageTest::testSecretKeySelfSig; libtest.openpgptest.OpenPGPTest::testTrustLevels; localcstest.LocalCsTest::testIncomplete; localtest.updatetest.LocalUpdateTest::testPathUnderSymlinkUpdated; localtest.updatetest.LocalUpdateTest::testTroveScriptExecutionOrder; localtest.updatetest.LocalUpdateTest::testUpdateFileToDirectoryReplaceFiles; queryreptest.RepQueryTest::testRdiff8; repositorytest.findtrovetest.FindTroveTest::testFindTrovesNeverDropAnArchAffinity; repositorytest.findtrovetest.FindTroveTest::testFindTrovesNeverDropAnArchAffinityMultiples; repositorytest.findtrovetest.FindTroveTest::testFindTrovesNeverDropAnArchAffinityMultiples2; repositorytest.netrepostest.netservertest.NetServerTest::testDatabaseLocked; servertest.ServerTest::testSlowActionWithStandaloneSSL; updatetest.UpdateTest::testDirectoryReplacesFile; updatetest.UpdateTest::testGroupByDefault | none; do not unskip (they failed on Py2 too) |
| Out of scope: webunit (and kid) are Python 2 only; the 2026-11-29 decision keeps the 13 skips until a new repository browser exists | 13 | webtest.WebFrontEndTest::test404; webtest.WebFrontEndTest::testAddAcl; webtest.WebFrontEndTest::testAddRole; webtest.WebFrontEndTest::testAddUser; webtest.WebFrontEndTest::testBadAuth; webtest.WebFrontEndTest::testBrowseDistributedShadow; webtest.WebFrontEndTest::testBrowsePackageFiles; webtest.WebFrontEndTest::testFrontPage; webtest.WebFrontEndTest::testManageEntitlements; webtest.WebFrontEndTest::testTroveBrowser; webtest.WebFrontEndTest::testTroveInfo; webtest.WebFrontEndTest::testUserStrangePass; webtest.WebFrontEndTest::testUserlist | none (stay skipped) |
| Env-dependent, runnable if the env is provided: need /var/lib/conarydb/conarydb (9), or /etc/conary/tags/x-font, pygtk.pth, libgcj.pc (3). conary_test/__init__.py:98-107 installed_conarydb decorator; devenv has neither /var/lib/conarydb nor /etc/conary | 12 | cmdlinetest.CmdLineTest::testInstallLabel; conarycfgtest.ContextTest::testNonExistantContext; cvctest.buildtest.destdirpolicytest.NormalizePythonInterpreterVersionTest::testNormalizePythonInterpreterVersionTest1; cvctest.buildtest.packagepolicytest.ProvidesTest::testPythonProvides; cvctest.buildtest.packagepolicytest.RequiresTest::testPythonNoarchDeps; cvctest.buildtest.packagepolicytest.RequiresTest::testPythonSOdeps; cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPkgConfig; cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPython; cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPythonWithExternalPth; cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPythonWithPth; cvctest.buildtest.packagepolicytest.TagsTest::testTagsTest1; servertest.ServerTest::testSlowActionWithStandalone | N7: provide a system conary db and the three files in the devenv image, or fake them in rephelp; the python-provides/requires policy tests (testRequiresPython*, testPythonSOdeps, testPythonNoarchDeps, testPythonProvides, NormalizePythonInterpreterVersion) would then run and probably expose Py3 policy bugs |
| Stale: the skip probes www.rpath.com (resolvetest.py:302, buildtest.py:1762), a defunct host, so they skip on any network. testLookAsideTest1 'tests shouldn't talk to the internet' is intentional | 3 | clienttest.resolvetest.ClientResolveTest::testResolveAgainstDownRepository; cvctest.buildtest.buildtest.TestIncludeLicense::testIncludeLicenseBuildAction; cvctest.buildtest.lookasidetest.LookAsideTest::testLookAsideTest1 | N7 (optional): rewrite the two probes to use a local HTTPServerController; leave testLookAsideTest1 |
| Arch-conditional (skip unless buildFlavor has x86_64; the message 'Skip test on x86 arch' is inverted): testChangingSharedUpdateRPM, testLoadedTrovesWithAutoLoad, testLinuxAbiProvides, testRpmDocSharing. They never run on aarch64 | 4 | capsuletest.CapsuleTest::testChangingSharedUpdateRPM; cvctest.buildtest.cookrpmcapsuletest.CookTestWithRPMCapsules::testRpmDocSharing; cvctest.buildtest.loadrecipetest.RecipeTest::testLoadedTrovesWithAutoLoad; cvctest.buildtest.packagepolicytest.RequiresTest::testLinuxAbiProvides | fold into 3.77 (arch-neutral flavors) or an amd64 run |
| Unfinished upstream tests: 'need to mock out the windows build service' (windowsactiontest testBasics, testWebApp) | 2 | cvctest.buildtest.windowsactiontest.WindowsActionTest::testBasics; cvctest.buildtest.windowsactiontest.WindowsActionTest::testWebApp | none; consider N5 only if the WindowsHelper mock exists (windowsactiontest has live mocks) |
| Perf/benchmark skips: testMassiveGetFileVersions ('massively slow'), testLookupPathIdLotsOfFiles (CNY-1203 timing) | 2 | cvctest.buildtest.cooktest.MultipleMainPackageTest::testLookupPathIdLotsOfFiles; repositorytest.netrepostest.netservertest.NetServerTest::testMassiveGetFileVersions | none; optional opt-in marker |

No skip reason is stale in the sense of "now fixed on Py3"; the only stale ones are the two www.rpath.com probes. Only S-sys, S-net and S-arch warrant a task (N7, small to medium, low priority).

Skips appendix (id, reason, group):

- capsuletest.CapsuleTest::testChangingSharedUpdateRPM | Skip test on x86 arch | S-arch
- clienttest.resolvetest.ClientResolveTest::testResolveAgainstDownRepository | Test requires networking | S-net
- clienttest.updatetest.ClientUpdateTest::testEraseWeakRef | CNY-5 (closed) erasing weak ref troves is a bad idea | S-up
- clienttest.updatetest.ClientUpdateTest::testLocalUpdates5 | CNY-752 - local update determination gets it wrong here - missing foo:lib=--3 at least | S-up
- clienttest.updatetest.ClientUpdateTest::testPathHashDiffPackagesRemain | Should leave old glib around | S-up
- clienttest.updatetest.ClientUpdateTest::testPathHashDiffPackagesRemain2 | Should leave old glib around | S-up
- clienttest.updatetest.ClientUpdateTest::testSubGroupsHaveDifferingDefaults | CNY-494 - need for no by-default setting for weak troves | S-up
- clienttest.updatetest.ClientUpdateTest::testUpdateAllTrovePinnedAndUnpinned | CNY-661 - Test Fails due to double update | S-up
- cmdlinetest.CmdLineTest::testInstallLabel | Test requires system conary database | S-sys
- conarycfgtest.ContextTest::testNonExistantContext | Test requires system conary database | S-sys
- cvctest.buildtest.buildtest.TestIncludeLicense::testIncludeLicenseBuildAction | Test requires networking | S-net
- cvctest.buildtest.cookrpmcapsuletest.CookTestWithRPMCapsules::testRpmDocSharing | this test only works on x86_64 platforms | S-arch
- cvctest.buildtest.cooktest.MultipleMainPackageTest::testLookupPathIdLotsOfFiles | CNY-1203: use this test to do timing of code | S-perf
- cvctest.buildtest.destdirpolicytest.FixupMultilibPathsTest::testFixupMultilibPathsPythonScript | CNP-121 waiting for CNP-136 | S-up
- cvctest.buildtest.destdirpolicytest.FixupMultilibPathsTest::testPackageSpecMultilibPaths | CNP-121 waiting for CNP-136 | S-up
- cvctest.buildtest.destdirpolicytest.NormalizePythonInterpreterVersionTest::testNormalizePythonInterpreterVersionTest1 | Test requires system conary database | S-sys
- cvctest.buildtest.grouptest.GroupTest::testAddRedirectFailsBecauseOfSearchPath | Test is no longer valid after CNY-1993 - but maybe we will change this behavior? | S-up
- cvctest.buildtest.grouptest.GroupTest::testReplaceFromAddAll | CNY-2162 - replace + addAll interaction | S-up
- cvctest.buildtest.loadrecipetest.RecipeTest::testLoadedTrovesWithAutoLoad | Skip test on x86 arch | S-arch
- cvctest.buildtest.lookasidetest.LookAsideTest::testLookAsideTest1 | tests shouldn't talk to the internet | S-net
- cvctest.buildtest.packagepolicytest.ProvidesTest::testPythonProvides | Test requires system conary database | S-sys
- cvctest.buildtest.packagepolicytest.RequiresTest::testLinuxAbiProvides | Skip test on x86 arch | S-arch
- cvctest.buildtest.packagepolicytest.RequiresTest::testPythonNoarchDeps | Test requires system conary database | S-sys
- cvctest.buildtest.packagepolicytest.RequiresTest::testPythonSOdeps | Test requires system conary database | S-sys
- cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPkgConfig | libgcj.pc must be on system for this test | S-sys
- cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPython | Test requires system conary database | S-sys
- cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPythonWithExternalPth | pygtk.pth must be on system for this test | S-sys
- cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPythonWithPth | Test requires system conary database | S-sys
- cvctest.buildtest.packagepolicytest.TagsTest::testTagsTest1 | /etc/conary/tags/x-font must be on system for this test | S-sys
- cvctest.buildtest.windowsactiontest.WindowsActionTest::testBasics | need to mock out the windows build service | S-win
- cvctest.buildtest.windowsactiontest.WindowsActionTest::testWebApp | need to mock out the windows build service | S-win
- cvctest.shadowtest.ShadowTest::testMissingFiles | CNY-462 Temporarily disabling until we figure out how to pass the OpenError exception | S-up
- libtest.openpgptest.OpenPGPMessageTest::testSecretKeySelfSig | Need to fix CNY-2047 | S-up
- libtest.openpgptest.OpenPGPTest::testTrustLevels | Need to fix the trust | S-up
- localcstest.LocalCsTest::testIncomplete | Broken in hg rev 0efa49c1bcab | S-up
- localtest.updatetest.LocalUpdateTest::testPathUnderSymlinkUpdated | CNY-298 (closed, would require major changes - path switched to be under symlink dir fails | S-up
- localtest.updatetest.LocalUpdateTest::testTroveScriptExecutionOrder | Erasure script ordering not working yet | S-up
- localtest.updatetest.LocalUpdateTest::testUpdateFileToDirectoryReplaceFiles | CNY-1976 - unowned directory replacing unowned file tracebacks | S-up
- queryreptest.RepQueryTest::testRdiff8 | Unable to reproduce CNY-1753 in a test case | S-up
- repositorytest.findtrovetest.FindTroveTest::testFindTrovesNeverDropAnArchAffinity | Waiting on CNY-525 | S-up
- repositorytest.findtrovetest.FindTroveTest::testFindTrovesNeverDropAnArchAffinityMultiples | Waiting on CNY-525 | S-up
- repositorytest.findtrovetest.FindTroveTest::testFindTrovesNeverDropAnArchAffinityMultiples2 | Waiting on CNY-525 | S-up
- repositorytest.netrepostest.netservertest.NetServerTest::testDatabaseLocked | Devise a more realistic test that doesn't fail in early setup | S-up
- repositorytest.netrepostest.netservertest.NetServerTest::testMassiveGetFileVersions | testMassiveGetFileVersions is massively slow | S-perf
- servertest.ServerTest::testSlowActionWithStandalone | Test requires system conary database | S-sys
- servertest.ServerTest::testSlowActionWithStandaloneSSL | Fails periodically in automated tests | S-up
- updatetest.UpdateTest::testDirectoryReplacesFile | CNY-2434 | S-up
- updatetest.UpdateTest::testGroupByDefault | CNY-1476 has to be fixed | S-up
- webtest.WebFrontEndTest::test404 | this test requires webunit | S-web
- webtest.WebFrontEndTest::testAddAcl | this test requires webunit | S-web
- webtest.WebFrontEndTest::testAddRole | this test requires webunit | S-web
- webtest.WebFrontEndTest::testAddUser | this test requires webunit | S-web
- webtest.WebFrontEndTest::testBadAuth | this test requires webunit | S-web
- webtest.WebFrontEndTest::testBrowseDistributedShadow | this test requires webunit | S-web
- webtest.WebFrontEndTest::testBrowsePackageFiles | this test requires webunit | S-web
- webtest.WebFrontEndTest::testFrontPage | this test requires webunit | S-web
- webtest.WebFrontEndTest::testManageEntitlements | this test requires webunit | S-web
- webtest.WebFrontEndTest::testTroveBrowser | this test requires webunit | S-web
- webtest.WebFrontEndTest::testTroveInfo | this test requires webunit | S-web
- webtest.WebFrontEndTest::testUserStrangePass | this test requires webunit | S-web
- webtest.WebFrontEndTest::testUserlist | this test requires webunit | S-web

## 4. Remaining failure classes (69 in t371, not unknown)

| Class | Count | Modules | Owner |
|---|---|---|---|
| bytes/str: other | 38 | cmdlinetest 3, conarycfgtest 2, cvctest.buildtest.buildtest 1, cvctest.buildtest.derivedtest 1, cvctest.buildtest.factorytest 2, cvctest.buildtest.grouptest 2, cvctest.buildtest.loadrecipetest 1, cvctest.buildtest.macrostest 2, cvctest.buildtest.manifesttest 4, cvctest.buildtest.sourcetest 4, cvctest.buildtest.windowsactiontest 3, cvctest.clonetest 2, displaytest 2, integritytest 1, libtest.utiltest 3, localtest.sqldbtest 1, queryreptest 2, repositorytest.netrepostest.netauthtest 1, shimtest 1 | 3.75 covers 20 (buildtest, derivedtest, factorytest, grouptest, loadrecipetest, macrostest, manifesttest, sourcetest, windowsactiontest); 18 are covered by no planned task: cmdlinetest 3, conarycfgtest 2, clonetest 2, displaytest 2, utiltest 3, queryreptest 2, integritytest 1, sqldbtest 1, netauthtest 1, shimtest 1 -> N8 (bytes/str, misc modules). windowsactiontest is not in 3.75's text. |
| arch-specific expectation | 9 | cvctest.buildtest.derivedcapsuletest 1, cvctest.buildtest.derivedtest 1, cvctest.buildtest.packagepolicytest 3, repositorytest.findtrovetest 1, sharedfiletest 1, showchangesettest 1, trovetest 1 | 3.77 (derivedcapsuletest, derivedtest, findtrovetest, showchangesettest, CrossCompileTest named; sharedfiletest, trovetest, UserGroupInfoTest x2 are not named) |
| sort/compare | 3 | cvctest.buildtest.derivedcapsuletest 1, repositorytest.netrepostest.netservertest 1, versionstest 1 | derivedcapsuletest testCapsuleDerivationSharedDirs (Trove < Trove), versionstest testCompareVersionSequence (Label ordering): no planned task -> N8; netservertest testGetNewTroveInfo is inside 3.76's 5 |
| py2 code in tests | 2 | cvctest.buildtest.grouppolicytest 2 | grouppolicytest ManagedPolicyTest x2 (SyntaxError): no planned task -> N6 (test-side Py2 syntax) |
| bytes/str: network/xmlrpc | 10 | cvctest.buildtest.lookasidetest 1, cvctest.buildtest.sourcetest 1, repositorytest.netclienttest 5, repositorytest.netrepostest.netservertest 2, repositorytest.netrepostest.proxytest 1 | 3.76 (netclienttest 5, netservertest 2, proxytest 1, sourcetest 1, lookasidetest 1; the last two sit in 3.75 files) |
| bytes/str: streams/trove | 3 | cvctest.newtrovetest 2, localtest.troveinfotest 1 | newtrovetest x2, troveinfotest testUnknownTroveInfo: no planned task -> N8 |
| bytes/str: file I/O | 1 | cvctest.newtrovetest 1 | newtrovetest testNewFileRegularFile: -> N8 |
| timeout | 1 | libtest.utiltest 1 | utiltest testLazyFileCache (120 s): no planned task -> N8 (diagnose) |
| iterator/dict-view | 1 | repositorytest.netrepostest.netservertest 1 | netservertest testReadOnlyRepositoryServerSide: inside 3.76's netservertest 5 |
| harness gap | 1 | scripttest.changemailtest 1 | scripttest changemailtest testMaxsize: no planned task -> N6 |

Total 38+10+9+3+2+3+1+1+1+1 = 69; with the 96 unknown that is the 165 failures.

## 5. Proposed new tasks

| Id | Title | Scope | Size |
|---|---|---|---|
| N1 | devenv: VCS tools and perl-CGI | Install cvs, mercurial, subversion and perl-CGI in devenv/Dockerfile (or requireBinary-skip the three vercontroltest classes). Clears E1+E2: 5 tests, perhaps exposes follow-on failures in vercontroltest. Update the 3.62 Later perl note (File::Find is present, CGI is the gap) | S |
| N2 | Local DB/sqlite Py3 fixes | S1 read-only probe (sqlite_drv.py:115,141), S2 legacy TEXT fileId migrations (schema.py:550-553), S3 closed cursor in sqldb._iterTroves (1336), S4 journaltest testHardLinks (update.py:911). 7 tests, production, py3tests required, expect a second signature behind S2 | M |
| N3 | Small production Py3 API fixes | conarycfg.py:1001 print_exc(file=) and bytes join, util.urlSplit unquote (util.py:1595), scripts/ccs2tar stdout buffer; audit other print_exc(sys.stderr) calls and scripts/ for the same bytes/str. 3 tests, py3tests each | S |
| N4 | Scripts in empty test roots | Trove preupdate/rollback scripts and RPM scriptlets need /bin/sh in the root (P1, 4 tests). Decide: seed the harness root with a static sh, or skip. Include the b'...' in the PreScriptError message (database.py:2312) | M |
| N5 | Diagnose the unexplained | M4 usergrouptest info files (2), M5 cookrpm ghost sharing and rpmtest lock override (2), T1 tag handler output (2, update.py:2761 child stderr), B8 MSI components StringStream (1). 7 tests; start with probes, split afterwards | M |
| N6 | Test-side Py3 drift and order expectations | P4 (5), P5 (6), P7 (1), H2 (1), M3 expired key (1), E3 build stamp (1), E4 CONARY case collision (1), plus grouppolicytest ManagedPolicyTest x2 and changemailtest testMaxsize from the non-unknown classes. About 19 tests, test-side except possibly explain.py:225 and magic.py | M |
| N7 | Skips that could run | S-sys (system conary db and files, 12) and the two rpath.com probes; optional. Low priority; expected to expose policy bugs once run | M |
| N8 | bytes/str and sort leftovers outside the planned tasks | The 18 bytes/str other tests in cmdlinetest, conarycfgtest, clonetest, displaytest, utiltest, queryreptest, integritytest, sqldbtest, netauthtest, shimtest; sort/compare (derivedcapsuletest, versionstest); newtrovetest x3, troveinfotest, utiltest testLazyFileCache | M-L (about 27 tests) |

## 6. Unexplained groups: traceback tails (rerun at HEAD)

### M1: reportMissingBuildRequires.updateArgs mock is never reached
- cvctest.buildtest.buildtest.DesktopfileTest::testDesktopfileTest1
    >           self.assertEqual(reportedBuildReqs, set(('desktop-file-utils:runtime',)))
    E           AssertionError: Items in the second set but not the first:
    E           'desktop-file-utils:runtime'
    conary_test/cvctest/buildtest/buildtest.py:1436: AssertionError
- cvctest.buildtest.buildtest.TestReportMissingBuildReqs::testActionSuggestsBuildReqs
    E                                                     AssertionError: Items in the second set but not the first:
    E                                                     'fakemake:runtime'
    E                                                     'true:runtime'
    conary_test/cvctest/buildtest/buildtest.py:1874: AssertionError

### M2: XMLCatalogEntry with catalogDir='/ue': b.xml missing after install while a.xml in /etc/xml is fine
- cvctest.buildtest.buildtest.XMLCatalogTest::testXMLCatalogTest1
    >           assert(os.lstat(util.joinPaths(self.workDir, 'ue/b.xml')))
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    E           FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-de09dmac/work/ue/b.xml'
    conary_test/cvctest/buildtest/buildtest.py:107: FileNotFoundError

### M4: Info (user/group) packages: contents not found after install
- cvctest.usergrouptest.UserGroupInfoRecipeTest::testUserInfoRecipe
    >           f = open(self.workDir + '/etc/conary/userinfo/foo')
                    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    E           FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-so7pf70d/work/etc/conary/userinfo/foo'
    conary_test/cvctest/usergrouptest.py:67: FileNotFoundError
- cvctest.usergrouptest.UserGroupInfoRecipeTest::testSupplementalGroupInfoRecipe
    >           f = open(self.workDir + '/etc/conary/groupinfo/foo')
                    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    E           FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-yssqt823/work/etc/conary/groupinfo/foo'
    conary_test/cvctest/usergrouptest.py:367: FileNotFoundError

### M5: RPM capsule/binding behaviour on rpm 6
- cvctest.buildtest.cookrpmcapsuletest.CookTestWithRPMCapsules::testRpmGhostSharing
                self._installPkgs(['ghost-conflict=1.0'], output = '^$')
    >           open(self.rootDir+'/etc/fake', 'w')
    E           FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-vxiz_u4p/root/etc/fake'
    conary_test/cvctest/buildtest/cookrpmcapsuletest.py:943: FileNotFoundError
- scripttest.rpmtest.RpmTest::testTestSuiteRpmLockOverride
                go(d + '/root2')
    >           self.assertTrue(os.path.exists(d+'/root2/normal'))
    E           AssertionError: False is not true
    conary_test/scripttest/rpmtest.py:216: AssertionError
- rpmhelpertest.RPMHelperTest::testExtractRpmPayloadFdLeak
            fdCount1 = util.countOpenFileDescriptors()
    >       self.assertEqual(fdCount1 - fdCount0, 0)
    E       AssertionError: 2 != 0
    conary_test/rpmhelpertest.py:346: AssertionError

### S4: _mergeFile: fileId of the twm-merged hardlinked file differs from the recorded one
- journaltest.JournalTest::testHardLinks
    >           assert(headFile.fileId() == headFileId)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    E           AssertionError
    conary/local/update.py:911: AssertionError

### T1: Tag handler output lost or reformatted
- tagtest.TagTest::testTagHandlerDoesNotExist
    E       AssertionError: 'error: /usr/libexec/conary/tags/foo failed\n' != '[foo] [Errno 2] No such file or directory[42 chars]ed\n'
    E       + [foo] [Errno 2] No such file or directory
    E         error: /usr/libexec/conary/tags/foo failed
    conary_test/tagtest.py:462: AssertionError
- tagtest.TagTest::testTagExecution
    E               + [testtag] error
    E               -  
    E               +
    conary_test/tagtest.py:420: AssertionError

### N1: Server stand-ins and HTTP client behaviour
- repositorytest.netrepostest.netservertest.NetServerTest::testChunked
    >           self.assertEqual(buf1, buf2)
    E           AssertionError: '1201\n\x00\x00\x00\x00\x00\x00\x00\x00\x0[18373 chars]\x00' != '\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\[18388 chars]x001'
    E           Diff is 13838 characters long. Set self.maxDiff to None to see it.
    conary_test/repositorytest/netrepostest/netservertest.py:446: AssertionError
- repositorytest.transporttest.TransportTest::testHTTPProxy
            if len(data) < cursize:
    >           raise IncompleteRead(data, amt - len(data))
    E           http.client.IncompleteRead: IncompleteRead(0 bytes read, 13 more expected)
    /usr/lib64/python3.15/http/client.py:682: IncompleteRead
- repositorytest.netclienttest.ServerProxyTest::testUpdateUsesCache2
    E           
    E           - []
    E           + ['localhost']
    conary_test/repositorytest/netclienttest.py:1106: AssertionError
- repositorytest.netrepostest.proxytest.ProxyUnitTest::testGetChangeSet
    >       self.mock(netreposproxy, 'ChangesetCache', MockChangesetCache)
            ^^^^^^^^^
    E       AttributeError: 'ProxyUnitTest' object has no attribute 'mock'
    conary_test/repositorytest/netrepostest/proxytest.py:104: AttributeError
- entitlementtest.EntitlementTest::testEntitlements
    E                   There was an error contacting the repository.   Either the server is
    E                   configured incorrectly or the request you sent to the server was invalid.
    E                   Error opening http://owner:<PASSWD>@127.0.0.1:33473/conary/: 500 Internal Server Error
    conary/repository/transport.py:196: InternalServerError
- libtest.httptest.openertest.OpenerTest::testFatalErrors
            err = self.assertRaises(socket.error, opener.open, 'http://nowhere./')
    >       self.assertEqual(err.args[0], errno.ECONNRESET)
    E       AssertionError: ConnectionResetError(104, 'Connection reset by peer') != 104
    conary_test/libtest/httptest/openertest.py:117: AssertionError

### H1: Policy progress 'Running policy: X\r' lands in the captured stream and glues to the next log line
- cvctest.buildtest.cooktest.MultipleMainPackageTest::testCookPromotesMetadata
            lines = str.split('\n')
    >       assert('+ Copying forward metadata to newly built items...' in lines)
    E       AssertionError: assert '+ Copying forward metadata to newly built items...' in ['+ Methods called:', '  SimpleRecipe.setup', '+ Building simple=localhost@rpl:linux[]', '+ Processing simple', '
    conary_test/cvctest/buildtest/cooktest.py:2158: AssertionError
- cvctest.buildtest.cooktest.MultipleMainPackageTest::testCookPromotesMetadataNoRepos
            lines = str.split('\n')
    >       self.assertTrue('+ No repository available, not copying forward metadata.' in lines)
    E       AssertionError: False is not true
    conary_test/cvctest/buildtest/cooktest.py:2319: AssertionError

## 7. Per-test appendix (all 96)

| Test id | t371 signature | HEAD rerun | Last error line | Group | Owner |
|---|---|---|---|---|---|
| acltest.AclTest::testBasicAcls | NotImplementedError @ conary_test/acltest.py:testBasicAcls | FAIL | NotImplementedError: edit test for this arch | A1 | 3.77 |
| capsuletest.CapsuleTest::test01_Trove | AssertionError @ conary_test/capsuletest.py:test01_Trove | FAIL | AssertionError: assert ['/1', '/2', 'foo.rpm'] == ['/1', 'foo.rpm', '/2'] | P5 | new (N6) |
| capsuletest.CapsuleTest::testScriptFailures | AssertionError @ conary_test/capsuletest.py:testScriptFailures | FAIL | AssertionError: 'error: failed to exec scriptlet interpret[108 chars]27\n' != 'warning: %post(failpost-1.0-1.n | P1 | new (N4) |
| clienttest.conaryclienttest.ConaryClientTest::testCommitChangesetByDefaultExcluded | ProgrammingError @ conary/dbstore/base_drv.py:fetchone | FAIL | sqlite3.ProgrammingError: Cannot operate on a closed database. | S3 | new (N2) |
| cmdlinetest.CmdLineTest::testBadContext | FileNotFoundError @ conary_test/cmdlinetest.py:testBadContext | FAIL | FileNotFoundError: [Errno 2] No such file or directory: 'CONARY' | E4 | new (N6) |
| cmdlinetest.CmdLineTest::testVersion | AssertionError @ conary_test/cmdlinetest.py:testVersion | FAIL | AssertionError: assert '' | E3 | new (N6) |
| conarycfgtest.EntitlementTest::testFailedEntitlements | AssertionError @ conary_test/conarycfgtest.py:testFailedEntitlements | FAIL | AssertionError: 'Enti[36 chars]jt/localhost" died with exit status 1 - no output on stderr' != 'Enti[36 chars] | B5 | new (N3) |
| conarycfgtest.EntitlementTest::testParsing | TypeError @ conary_test/conarycfgtest.py:testParsing | FAIL | TypeError: argument of type 'DeprecationWarning' is not a container or iterable | P4 | new (N6) |
| cvctest.buildtest.buildtest.DesktopfileTest::testDesktopfileTest1 | AssertionError @ conary_test/cvctest/buildtest/buildtest.py:testDesktopfileTest1 | FAIL | AssertionError: Items in the second set but not the first: | M1 | 3.75 |
| cvctest.buildtest.buildtest.ReplaceTest::testFailReplaceInit | CookError @ conary/build/cook.py:_callSetup | FAIL | TypeError: /test.recipe:9: TypeError: not enough arguments | P2 | 3.75 |
| cvctest.buildtest.buildtest.TestReportMissingBuildReqs::testActionSuggestsBuildReqs | AssertionError @ conary_test/cvctest/buildtest/buildtest.py:testActionSuggestsBuildReqs | FAIL | AssertionError: Items in the second set but not the first: | M1 | 3.75 |
| cvctest.buildtest.buildtest.XMLCatalogTest::testXMLCatalogTest1 | FileNotFoundError @ conary_test/cvctest/buildtest/buildtest.py:testXMLCatalogTest1 | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-de09dmac/work/ue/b.xml' | M2 | 3.75 |
| cvctest.buildtest.capsulepolicytest.RpmCapsuleTest::testRPMCapsuleDepCulling | AssertionError @ conary_test/cvctest/buildtest/capsulepolicytest.py:testRPMCapsuleDepCulli | FAIL | AssertionError: "[Dependency('coreutils'), Dependency('dbus-1-glib'), D[180 chars]s')]" != "[Dependency('hal') | P5 | new (N6) |
| cvctest.buildtest.capsulepolicytest.RpmCapsuleTest::testRPMCapsuleDeps | AssertionError @ conary_test/cvctest/buildtest/capsulepolicytest.py:testRPMCapsuleDeps | FAIL | AssertionError: 'file: /bin/sh\nrpm: ld-linux.so.2(GLIBC_P[103 chars]efix' != 'abi: ELF32(SysV x86)\nfile: /bi | A3 | 3.77 |
| cvctest.buildtest.capsulepolicytest.RpmCapsuleTest::testRPMCapsuleKernelModMerging | AssertionError @ conary_test/cvctest/buildtest/capsulepolicytest.py:checkDeps | FAIL | AssertionError: "[Dep[95 chars]elish'), Dependency('kernelish-0:1.0'), Depend[82 chars]1')]" != "[Dep[95 chars | P5 | new (N6) |
| cvctest.buildtest.capsulepolicytest.RpmCapsuleTest::testRPMCapsuleSharedDeps | AssertionError @ conary_test/cvctest/buildtest/capsulepolicytest.py:testRPMCapsuleSharedDe | FAIL | AssertionError: 'file: /bin/sh\ntrove: foo:bar\nrpm: libc.[95 chars]efix' != 'abi: ELF32(SysV x86)\nfile: /bin | A3 | 3.77 |
| cvctest.buildtest.cookmsicapsuletest.CookTestWithMSICapsules::testCookWithMSICapsule | FileNotFoundError @ conary_test/cvctest/buildtest/cookmsicapsuletest.py:_cookPkgs | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/src/conary_test/archive/S' | B1 | 3.75 |
| cvctest.buildtest.cookrpmcapsuletest.CookTestWithRPMCapsules::testRpmGhostSharing | FileNotFoundError @ conary_test/cvctest/buildtest/cookrpmcapsuletest.py:testRpmGhostSharin | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-vxiz_u4p/root/etc/fake' | M5 | new (N5) |
| cvctest.buildtest.cooktest.CookTest::testFlavors | NotImplementedError @ conary_test/cvctest/buildtest/cooktest.py:testFlavors | FAIL | NotImplementedError: modify test for this arch | A1 | 3.77 |
| cvctest.buildtest.cooktest.CookTest::testLibDirsFlavored | NotImplementedError @ conary_test/cvctest/buildtest/cooktest.py:testLibDirsFlavored | FAIL | NotImplementedError: modify test for this arch | A1 | 3.77 |
| cvctest.buildtest.cooktest.CookTest::testOverrides | NotImplementedError @ conary_test/cvctest/buildtest/cooktest.py:testOverrides | FAIL | NotImplementedError: modify test for this arch | A1 | 3.77 |
| cvctest.buildtest.cooktest.MultipleMainPackageTest::testCookPromotesMetadata | AssertionError @ conary_test/cvctest/buildtest/cooktest.py:testCookPromotesMetadata | FAIL | AssertionError: assert '+ Copying forward metadata to newly built items...' in ['+ Methods called:', '  Simple | H1 | 3.75 |
| cvctest.buildtest.cooktest.MultipleMainPackageTest::testCookPromotesMetadataNoRepos | AssertionError @ conary_test/cvctest/buildtest/cooktest.py:testCookPromotesMetadataNoRepos | FAIL | AssertionError: False is not true | H1 | 3.75 |
| cvctest.buildtest.cooktest.MultipleMainPackageTest::testMultipleMainPackagesDifferentFlavors | AssertionError @ conary_test/cvctest/buildtest/cooktest.py:testMultipleMainPackagesDiffere | FAIL | AssertionError: assert -1 != -1 | A3 | 3.77 |
| cvctest.buildtest.cookwimcapsuletest.CookTestWithWIMCapsules::testCookWithWIMCapsule | FileNotFoundError @ conary_test/cvctest/buildtest/cookwimcapsuletest.py:_cookPkgs | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/src/conary_test/archive/t' | B1 | 3.75 |
| cvctest.buildtest.crosscompiletest.CrossCompileReqTest::testDefineCrossRequirements | AssertionError @ conary_test/cvctest/buildtest/crosscompiletest.py:testDefineCrossRequirem | FAIL | AssertionError: assert ['foo:develli... 'bar:python'] == ['foo:develli..., 'foo:devel'] | P7 | new (N6) |
| cvctest.buildtest.derivedtest.DerivedPackageTest::testSetUGid | LoadRecipeError @ conary/build/loadrecipe.py:execString | FAIL | File "/test.recipe", line 10 | P2 | 3.75 |
| cvctest.buildtest.expansiontest.PackageRecipeTest::testGlobBasics | AssertionError @ conary_test/cvctest/buildtest/expansiontest.py:testGlobBasics | FAIL | AssertionError: '^/usr/share/foo$' != '^\\/usr\\/share\\/foo$' | P4 | new (N6) |
| cvctest.buildtest.explaintest.ExplainTest::testFormatDoc | AssertionError @ conary/build/explain.py:_pageDoc | FAIL | AssertionError: 'Cona[74 chars]21m\n\x1b[1mDummy\x1b[21m {doc} \x1b[7mstring\[37 chars]1m\n' != 'Cona[74 chars | P4 | new (N6) |
| cvctest.buildtest.grouppolicytest.GroupPolicyTest::testTroveVersionsOnBranch | AssertionError @ conary_test/cvctest/buildtest/grouppolicytest.py:testTroveVersionsOnBranc | FAIL | conary.build.policy.PolicyError: Group Policy errors found: | P5 | new (N6) |
| cvctest.buildtest.grouptest.GroupTest::testArchFlavors | NotImplementedError @ conary_test/cvctest/buildtest/grouptest.py:testArchFlavors | FAIL | NotImplementedError: modify test for this arch | A1 | 3.77 |
| cvctest.buildtest.grouptest.GroupTest::testFlavors | NotImplementedError @ conary_test/cvctest/buildtest/grouptest.py:testFlavors | FAIL | NotImplementedError: modify test for this arch | A1 | 3.77 |
| cvctest.buildtest.grouptest.GroupTest::testIdenticalFlavors | NotImplementedError @ conary_test/cvctest/buildtest/grouptest.py:testIdenticalFlavors | FAIL | NotImplementedError: modify test for this arch | A1 | 3.77 |
| cvctest.buildtest.grouptest.GroupTest::testPathConflictExceptions | AssertionError @ conary_test/cvctest/buildtest/grouptest.py:testPathConflictExceptions | FAIL | conary.build.errors.GroupPathConflicts: | P6 | 3.75 |
| cvctest.buildtest.grouptest.GroupTest::testPathHashConflicts | AssertionError @ conary_test/cvctest/buildtest/grouptest.py:testPathHashConflicts | FAIL | conary.build.errors.GroupPathConflicts: | P6 | 3.75 |
| cvctest.buildtest.loadrecipetest.RecipeTest::testLoadFromGroup | RecipeFileError @ conary/build/loadrecipe.py:_loadTroves | FAIL | conary.build.errors.RecipeFileError: no match for autoLoadRecipe entry group-super=1.0 | A2 | 3.77 |
| cvctest.buildtest.loadrecipetest.RecipeTest::testLoadRecipeFails | AssertionError @ conary_test/cvctest/buildtest/loadrecipetest.py:testLoadRecipeFails | FAIL | NameError: name 'bb' is not defined | P3 | 3.75 |
| cvctest.buildtest.loadrecipetest.RecipeTest::testLoadRecipeInRecipeFails | -         ^ @ conary_test/cvctest/buildtest/loadrecipetest.py:testLoadRecipeInRecipeFails | FAIL | NameError: name 'b' is not defined | P3 | 3.75 |
| cvctest.buildtest.lookasidetest.LookAsideTest::testCookies | AssertionError @ conary_test/cvctest/buildtest/lookasidetest.py:testCookies | FAIL | AssertionError: '' != 'Hello, world!\n' | B1 | 3.75 |
| cvctest.buildtest.lookasidetest.LookAsideTest::testRepoCooksDoNotReDownload | AssertionError @ conary_test/cvctest/buildtest/lookasidetest.py:testRepoCooksDoNotReDownlo | FAIL | AssertionError: Lists differ: ['/archive-1.tar.bz2', '/archive-1.tar.gz'] != ['//archive-1.tar.bz2', '//archiv | B3 | 3.75 |
| cvctest.buildtest.packagepolicytest.EnforceStaticLibBuildRequirementsTest::testEnforceStaticLibBuildRequirements | AssertionError @ conary_test/cvctest/buildtest/packagepolicytest.py:testEnforceStaticLibBu | FAIL | assert ("+ EnforceStaticLibBuildRequirements: Add 'asdf:devel' to buildRequires for -lasdf (%s/libasdf.a)" % ' | A3 | 3.77 |
| cvctest.buildtest.packagepolicytest.FlavoredLibdirsTest::testFlavoredLibdirsTest1 | NotImplementedError @ conary_test/cvctest/buildtest/packagepolicytest.py:testFlavoredLibdi | FAIL | NotImplementedError: edit test for this arch | A1 | 3.77 |
| cvctest.buildtest.packagepolicytest.ProvidesTest::testProvides | AssertionError @ conary_test/cvctest/buildtest/packagepolicytest.py:testProvides | FAIL | AssertionError: 8 != 14 | A3 | 3.77 |
| cvctest.buildtest.packagepolicytest.RequiresTest::testInternalRpathWithMultipleFlags | AssertionError @ conary_test/cvctest/buildtest/packagepolicytest.py:testInternalRpathWithM | FAIL | AssertionError: 'soname: ELF32/usr/lib/jvm/sun-java-1.5.0_07/jre/lib/i386/libverify.so(SUNWprivate_1.1 SysV x8 | A3 | 3.77 |
| cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresMissingPerlModule | AssertionError @ conary_test/cvctest/buildtest/packagepolicytest.py:testRequiresMissingPer | FAIL | AssertionError: 'perl: CGI::Util' not found in 'file: /usr/bin/perl' | E2 | new (N1) |
| cvctest.buildtest.packagepolicytest.RequiresTest::testRequiresPerlNoBootstrapPerl | AssertionError @ conary_test/cvctest/buildtest/packagepolicytest.py:testRequiresPerlNoBoot | FAIL | AssertionError: assert 'perl: CGI::Util' in 'file: /usr/bin/perl' | E2 | new (N1) |
| cvctest.buildtest.sourcetest.SourceTest::testISOArchiveJoliet | OSError @ conary/build/source.py:_extractFilesFromISO | pass |  | R1 | 3.73 (done) |
| cvctest.buildtest.sourcetest.SourceTest::testISOArchiveRockRidge | OSError @ conary/build/source.py:_extractFilesFromISO | pass |  | R1 | 3.73 (done) |
| cvctest.buildtest.sourcetest.TestBadaddSource::testAddArchiveMultiURL | CookError @ conary/build/cook.py:_callSetup | FAIL | TypeError: Strings must be encoded before hashing | B2 | 3.75 |
| cvctest.buildtest.sourcetest.TestBadaddSource::testMirrorLookaside | IndexError @ conary_test/rephelp.py:build | FAIL | IndexError: list index out of range | B1 | 3.75 |
| cvctest.buildtest.sourcetest.TestBadaddSource::testMultiURLMirror | CookError @ conary/build/cook.py:_callSetup | FAIL | TypeError: Strings must be encoded before hashing | B2 | 3.75 |
| cvctest.buildtest.windowsactiontest.WindowsActionTest::testPersistingComponentInformation | AssertionError @ conary_test/cvctest/buildtest/windowsactiontest.py:testPersistingComponen | FAIL | AssertionError: False is not true | B8 | new (N5) |
| cvctest.sigtest.SigTest::testSignTroveExpiration | IncompatibleKey @ conary/repository/netclient.py:_marshalCall | FAIL | conary.lib.openpgpfile.IncompatibleKey: Incompatible Key: Incompatible Key: Key 7CCD34B5C5D9CD1F637F6743D4F8F1 | M3 | new (N6) |
| cvctest.usergrouptest.UserGroupInfoRecipeTest::testSupplementalGroupInfoRecipe | FileNotFoundError @ conary_test/cvctest/usergrouptest.py:testSupplementalGroupInfoRecipe | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-yssqt823/work/etc/conary/groupinfo/fo | M4 | new (N5) |
| cvctest.usergrouptest.UserGroupInfoRecipeTest::testUserInfoRecipe | FileNotFoundError @ conary_test/cvctest/usergrouptest.py:testUserInfoRecipe | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-so7pf70d/work/etc/conary/userinfo/foo | M4 | new (N5) |
| cvctest.usergrouptest.UserGroupInfoRecipeTest::testUserPolicyInvocation | AssertionError @ conary_test/cvctest/usergrouptest.py:testUserPolicyInvocation | FAIL | AssertionError: 'info-foo:user' != 'info-foo:group' | P5 | new (N6) |
| cvctest.usergrouptest.UserGroupInfoRecipeTest::testUserPolicyInvocation2 | AssertionError @ conary_test/cvctest/usergrouptest.py:testUserPolicyInvocation2 | FAIL | AssertionError: 'info-foo:user' != 'info-foo:group' | P5 | new (N6) |
| cvctest.vercontroltest.CvsTest::testVersions | FileNotFoundError @ conary_test/cvctest/vercontroltest.py:testVersions | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-2pm_ptx8/work/srcwork' | E1 | new (N1) |
| cvctest.vercontroltest.MercurialTest::testVersions | FileNotFoundError @ conary_test/cvctest/vercontroltest.py:testVersions | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-5s1oci_x/work/srcwork' | E1 | new (N1) |
| cvctest.vercontroltest.SvnTest::testVersions | FileNotFoundError @ conary_test/cvctest/vercontroltest.py:testVersions | FAIL | FileNotFoundError: [Errno 2] No such file or directory: '/tmp/conarytest-2c7y_lac/work/srcwork' | E1 | new (N1) |
| deptest.DepTest::testDependencies | NotImplementedError @ conary_test/deptest.py:getFlavor | FAIL | NotImplementedError: edit test for this arch | A1 | 3.77 |
| deptest.DepTest::testKeepRequiredWithOverlappingFiles | AssertionError @ conary_test/deptest.py:testKeepRequiredWithOverlappingFiles | FAIL | AssertionError: assert 'warning: kee...lib=2.0-1-1\n' == 'Including ex...bar:runtime\n' | H2 | new (N6) |
| displaytest.DisplayTest::testFileDisplayFlavor | TroveNotFound @ conary/repository/findtrove.py:findTroves | FAIL | conary.errors.TroveNotFound: foo:runtime was not found on path localhost@rpl:linux (Closest alternate flavors  | A2 | 3.77 |
| entitlementtest.EntitlementTest::testEntitlements | InternalServerError @ conary/repository/transport.py:request | FAIL | conary.lib.http.http_error.ResponseError: Error opening http://owner:<PASSWD>@127.0.0.1:33473/conary/: 500 Int | N1 | 3.76 |
| journaltest.JournalTest::testHardLinks | AssertionError @ conary/local/update.py:_mergeFile | FAIL | AssertionError | S4 | new (N2) |
| libtest.httptest.openertest.OpenerTest::testFatalErrors | AssertionError @ conary_test/libtest/httptest/openertest.py:testFatalErrors | FAIL | AssertionError: ConnectionResetError(104, 'Connection reset by peer') != 104 | N1 | 3.76 |
| libtest.magictest.MagicTest::testCarArchive | AssertionError @ conary_test/libtest/magictest.py:testCarArchive | FAIL | AssertionError: <conary.lib.magic.ZIP object at 0xffffab3ac780> != None | P4 | new (N6) |
| libtest.utiltest.UrlTests::testUrlSplitUnsplit | AssertionError @ conary_test/libtest/utiltest.py:testUrlSplitUnsplit | FAIL | AssertionError: Tuples differ: ('http', 'u', <Protected Value>, 'localhost', 103, '/path', None, None) != ('ht | B6 | new (N3) |
| libtest.utiltest.UtilTest::testBadXmlrpcData | AttributeError @ conary_test/libtest/utiltest.py:testBadXmlrpcData | FAIL | AttributeError: module 'conary.lib.util' has no attribute 'xmlrpclib'. Did you mean '.xmlrpc' instead of '.xml | B7 | 3.76 |
| libtest.utiltest.UtilTest::testXMLRPCbinary | AssertionError @ conary_test/libtest/utiltest.py:testXMLRPCbinary | FAIL | AssertionError: '<par[20 chars]e><base64>\nYWJjwoA=\n</base64></value>\n</param>\n</params>\n' != '<par[20 cha | B7 | 3.76 |
| localtest.errorstest.ErrorOutputTest::testDatabaseSchemaErrors | KeyError @ conary/local/schema.py:checkVersion | FAIL | KeyError: 'MigrateTo_2' | S1 | new (N2) |
| localtest.sqldbtest.SqlDB::testMigrationReadOnly | ReadOnlyDatabase @ conary/dbstore/sqlite_drv.py:_tryExecute | FAIL | sqlite3.OperationalError: attempt to write a readonly database | S1 | new (N2) |
| localtest.sqldbtest.SqlDB::testVersion11Migration | OperationalError @ conary/dbstore/base_drv.py:fetchone | FAIL | sqlite3.OperationalError: Could not decode to UTF-8 column 'fileId' with text '/�B����K�o"v�L:�7 �p' | S2 | new (N2) |
| localtest.sqldbtest.SqlDB::testVersion2Migration | OperationalError @ conary/dbstore/base_drv.py:fetchone | FAIL | sqlite3.OperationalError: Could not decode to UTF-8 column 'fileId' with text '�5�#x02Zn��PM�#x14�3{���#x08#x1 | S2 | new (N2) |
| localtest.sqldbtest.SqlDB::testVersion3Migration | OperationalError @ conary/dbstore/base_drv.py:fetchone | FAIL | sqlite3.OperationalError: Could not decode to UTF-8 column 'fileId' with text '�5�#x02Zn��PM�#x14�3{���#x08#x1 | S2 | new (N2) |
| optionstest.ConaryCfgTest::testBadParams | AssertionError @ conary_test/optionstest.py:testBadParams | FAIL | conary.lib.options.OptionError: --one option requires 1 argument | P4 | new (N6) |
| queryreptest.RepQueryTest::testRdiff2 | TroveNotFound @ conary/repository/findtrove.py:findTroves | FAIL | conary.errors.TroveNotFound: 2 troves not found: | A2 | 3.77 |
| repositorytest.findtrovetest.FindTroveTest::testFindTroves | TroveNotFound @ conary/repository/findtrove.py:findTroves | FAIL | conary.errors.TroveNotFound: 16 troves not found: | A2 | 3.77 |
| repositorytest.findtrovetest.FindTroveTest::testFindTrovesWithAffinityAndMultipleLabels | TroveNotFound @ conary/repository/findtrove.py:findTroves | FAIL | conary.errors.TroveNotFound: foo:runtime was not found on path localhost@rpl:linux, localhost@foo:linux (Close | A2 | 3.77 |
| repositorytest.netclienttest.ServerProxyTest::testUpdateUsesCache2 | AssertionError @ conary_test/repositorytest/netclienttest.py:testUpdateUsesCache2 | FAIL | AssertionError: Lists differ: [] != ['localhost'] | N1 | 3.76 |
| repositorytest.netrepostest.netservertest.NetServerTest::testChunked | AssertionError @ conary_test/repositorytest/netrepostest/netservertest.py:testChunked | FAIL | AssertionError: '1201\n\x00\x00\x00\x00\x00\x00\x00\x00\x0[18373 chars]\x00' != '\x00\x00\x00\x00\x00\x00\x00\ | N1 | 3.76 |
| repositorytest.netrepostest.proxytest.ProxyUnitTest::testGetChangeSet | AttributeError @ conary_test/repositorytest/netrepostest/proxytest.py:testGetChangeSet | FAIL | AttributeError: 'ProxyUnitTest' object has no attribute 'mock' | N1 | 3.76 |
| repositorytest.transporttest.TransportTest::testHTTPProxy | IncompleteRead @ conary/lib/http/opener.py:read | FAIL | http.client.IncompleteRead: IncompleteRead(0 bytes read, 13 more expected) | N1 | 3.76 |
| rollbacktest.RollbackScriptsTest::testAbortOnErrorInPreScript | PreScriptError @ conary/local/database.py:runPreScripts | FAIL | conary.local.database.PreScriptError: Pre-Script | P1 | new (N4) |
| rollbacktest.RollbackTest::testConflictOnRollback | NotImplementedError @ conary_test/rollbacktest.py:testConflictOnRollback | FAIL | NotImplementedError: edit test for this arch | A1 | 3.77 |
| rpmhelpertest.RPMHelperTest::testExtractRpmPayloadFdLeak | AssertionError @ conary_test/rpmhelpertest.py:testExtractRpmPayloadFdLeak | FAIL | AssertionError: 2 != 0 | M5 | new (N5) |
| scripttest.ccs2tartest.Ccs2TarTest::testCcs2Tar | AssertionError @ conary_test/scripttest/ccs2tartest.py:testCcs2Tar | FAIL | AssertionError: Lists differ: [] != ['dummy/'] | B4 | new (N3) |
| scripttest.rpmtest.RpmTest::testTestSuiteRpmLockOverride | AssertionError @ conary_test/scripttest/rpmtest.py:testTestSuiteRpmLockOverride | FAIL | AssertionError: False is not true | M5 | new (N5) |
| tagtest.TagTest::testTagExecution | AssertionError @ conary_test/tagtest.py:testTagExecution | FAIL | AssertionError: '[testtag] first\n [testtag] second\n [testtag] partial\n [testtag] error\n ' != '[testtag] fi | T1 | new (N5) |
| tagtest.TagTest::testTagHandlerDoesNotExist | AssertionError @ conary_test/tagtest.py:testTagHandlerDoesNotExist | FAIL | AssertionError: 'error: /usr/libexec/conary/tags/foo failed\n' != '[foo] [Errno 2] No such file or directory[4 | T1 | new (N5) |
| updatecmdtest.UpdateCmdTest::testCriticalUpdates | UpdateError @ conary/conaryclient/update.py:_applyCs | FAIL | conary.conaryclient.update.UpdateError: error: preupdate script failed | P1 | new (N4) |
| updatecmdtest.UpdateCmdTest::testCriticalUpdatesFlavorsWithPreScripts | TroveNotFound @ conary/repository/findtrove.py:findTroves | FAIL | conary.errors.TroveNotFound: revision 1 of group-dist was not found on label(s) localhost@rpl:linux (Closest a | A2 | 3.77 |
| updatecmdtest.UpdateCmdTest::testCriticalUpdatesMultiplePreScripts | UpdateError @ conary/conaryclient/update.py:_applyCs | FAIL | conary.conaryclient.update.UpdateError: error: preupdate script failed | P1 | new (N4) |
| updatetest.UpdateTest::testLdconfig | NotImplementedError @ conary_test/updatetest.py:testLdconfig | FAIL | NotImplementedError: edit test for this arch | A1 | 3.77 |
| updatetest.UpdateTest::testLdconfigConfD | NotImplementedError @ conary_test/updatetest.py:testLdconfigConfD | FAIL | NotImplementedError: edit test for this arch | A1 | 3.77 |
| updatetest.UpdateTest::testLdconfigSubRoot | NotImplementedError @ conary_test/updatetest.py:testLdconfigSubRoot | FAIL | NotImplementedError: edit test for this arch | A1 | 3.77 |

## 8. Notes

- 96 at t371; at HEAD 94 still fail (2 ISO tests pass after 3.73). The set is not silently shrunk.
- Hash-order sweep (PYTHONHASHSEED 0-4, plus a repeat at seed 0): of 9 order-suspect tests only testDefineCrossRequirements changes message with the seed; the other 8 fail identically at every seed, so they are deterministic Py2-vs-Py3 order or algorithm differences (P5, P6, H2). Repeat at one seed gave the same result (seed0 vs seed0b).
- Arch groups (A1 to A3) are inferred from the code and messages; no amd64 rerun was done.
- triage.py bug (not fixed, read-only): a SyntaxError-style caret line "^" at the end of a traceback is taken as the exception type, so loadrecipetest testLoadRecipeInRecipeFails is signed "-         ^". Also several signatures are only the first line of a multi-line message (CookError /test.recipe:N hides the real NameError/TypeError underneath: 7 tests).
- Probe scripts and scratch output live in tmp/t374/ (probe_cwd.py, probe_elf.py, probe_rpm.py, seed.sh, run.sh).
