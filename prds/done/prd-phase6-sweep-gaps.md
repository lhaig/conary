# PRD: Phase 6 sweep gaps

## 1. Introduction

The Phase 6 invariants sweep (2026-12-18, prds/progress.md) broke 32 guarantees of the rMake port and the Warren source build in container-local copies. 27 were caught by a test. Five were not: each could be broken with every test still green. Reading the script headers also showed that the toolchain label pins glibc-devel 2.44-2 while the runtime label moved to glibc 2.44-3 in 6.9. User decision 2026-12-18: turn all six into tasks.

## 2. Goals

- Each of the five guarantees has a test that fails when the guarantee is broken, shown by re-applying the sweep's break.
- glibc-devel on localhost@bootstrap:fc45-devel matches the runtime glibc on localhost@bootstrap:fc45.

## 3. User stories

### US-001: Proxy upstream allow-list is wired
**Acceptance criteria:**
- [ ] A test in rmake/py3tests asserts `repos.makeProxyConfig(cfg).proxyAllowedUpstreams == cfg.getProxyUpstreams()` and that `'*'` is not in it.
- [ ] With `rmake/server/repos.py` changed to `serverCfg.proxyAllowedUpstreams = ['*']`, the test fails.

### US-002: Message bus binds loopback at every call site
**Acceptance criteria:**
- [ ] A test records the host the daemon's `_startMessageBus` passes to `messagebus.MessageBus` and asserts it is `servercfg.MESSAGE_BUS_BIND` (127.0.0.1).
- [ ] A test asserts the standalone `messagebus.py` `--bind` default is 127.0.0.1.
- [ ] Changing `daemon.py` to pass `"0.0.0.0"`, or the `--bind` default to `"0.0.0.0"`, fails a test.

### US-003: Warren password scan detects a leak
**Acceptance criteria:**
- [ ] A non-slow Warren test sources `lib/rmake.sh` with tmp paths, plants the password in an rMake log file and in a job database dump, and asserts `rmake_scan_secret` reports it (non-zero) and that the build stage would fail.
- [ ] The test prints no password and uses a generated dummy value, never `work/repo-vm/admin-password`.
- [ ] With `rmake_scan_secret` changed to always report 0, the test fails.

### US-004: commit-capsules.sh stops on hold
**Acceptance criteria:**
- [ ] A Warren test (stubbed `repo_conary`/plan output is fine) shows `commit-capsules.sh` exits non-zero with the "is built from source and the manifest wants" message on a `hold` row, before any commit call.
- [ ] With the awk gate changed to match `"nohold"`, the test fails.

### US-005: ld.so.conf acceptance is conditional
**Acceptance criteria:**
- [ ] A Warren test of `install-root.sh` check 3 (functions sourced, `repo_conary`, `source_built_names` and `shipped_ld_so_conf` stubbed) shows `--ld-so-conf` is passed only when a source-built name is installed, and that a capsule-only root with an appended `/usr/lib64` line reports an unexplained difference.
- [ ] With the condition changed to `if true`, the test fails.

### US-006: glibc-devel matches the runtime glibc
**Acceptance criteria:**
- [ ] `devel/manifest-devel.tsv` pins glibc-devel to the glibc release on localhost@bootstrap:fc45 (2.44-3.fc45 at the time of writing), Fedora-signed (`rpm -K`), sha256 pinned; committed to localhost@bootstrap:fc45-devel with `commit-devel.sh` (one new capsule; nothing else on either label).
- [ ] A Warren test fails when the manifest's glibc-devel release differs from the runtime glibc release in work/manifest.tsv (or the check runs in commit-devel.sh and is tested).
- [ ] The commit-devel.sh header states the pin rule, not a fixed release.
- [ ] The hosted rMake e2e (E2E_REPO=hosted) and `run-proof.sh --repo hosted --only source` still pass.

## 4. Functional requirements

- FR-1: Tests only, except US-006 (manifest, one fc45-devel capsule, a consistency check and a comment).
- FR-2: Each test is shown to fail under the sweep's break before the task is done (re-apply the break in a container-local copy; never in the working tree).

## 5. Non-goals

- Fixing the message bus authentication/TLS finding.
- Removing the duplication between Warren lib/rmake.sh and rMake's driver.sh.
- The epoch blind spot in capsule_state.

## 6. Technical considerations

- Mutation harness from the sweep: `devenv/run sh -c 'cp -a /rmake /tmp/m/rm && cd /tmp/m/rm && <edit> && PYTHONPATH=/src:/tmp/m/rm python3 -m pytest ...'`; Warren the same with a tar copy of /distro excluding work/.
- conary-repo writes for US-006 are limited to the glibc-devel capsule on fc45-devel.

## 7. Success metrics

- Re-running the five breaks: each fails at least one test.

## 8. Open questions

- None.
