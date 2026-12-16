# PRD: rMake on Python 3, building Warren packages from source

Status: research (2026-12-16)
Repos: lhaig/rmake (main, renamed from master), lhaig/conary (main), lhaig/warren (main)

## 1. Introduction

Warren boots from 223 Fedora RPMs wrapped as Conary capsules, plus Conary itself built from source. The working set, the goal set on 2026-12-06, is: rMake builds a package from source into the hosted Conary repository, and Conary installs it. The hosted repository exists (the `conary-repo` Lima VM, closed in prd-hosted-repository-server.md). rMake does not run yet.

rMake is Conary's build service. It takes a set of recipes, works out the build order, builds each package in a clean chroot populated from the repository, and commits the results. The checkout at `../rmake` (lhaig/rmake, a fork of the SAS code) is Python 2: about 30,000 lines in `rmake/` and `rmake_plugins/`, 104 test modules in `rmake_test/`, C code in `rmake/lib/osutil.c`, `rmake/lib/pycap.c` and the setuid `commands/chroothelper.c`. 59 modules import Conary's Python code directly.

This phase ports rMake to Python 3 and uses it to build one Warren package from source.

User decisions (2026-12-16):
- Language: Python 3 port. A Rust or Go rewrite stays a later decision, made once the working set runs (see memory "rewrite after working set").
- Scope: single-host mode (rmake-server, CLI, chroot builds) and multinode mode (dispatcher, build nodes, message bus).
- Build host: the devenv container.
- Done: rMake builds one package from an upstream tarball, commits it to `conary-repo`, `conary update` replaces the capsule in the Warren root, and the image still boots.

## 2. Goals

- G1: rMake imports, builds its C extensions and runs its test suite on Python 3 in the devenv, against the ported Conary checkout.
- G2: rmake-server and the `rmake` CLI build a recipe in a chroot in the devenv container and commit the result to `conary-repo` over HTTPS with verified TLS and authentication.
- G3: The multinode setup (dispatcher, message bus, one build node) runs the same build.
- G4: One Warren package, `zlib-ng-compat`, is built from its upstream tarball by rMake, replaces the capsule of the same name in the Warren root, and the QEMU and Lima boots pass.

## 3. User stories

### US-001: rMake source tree on Python 3
**Description:** As a developer, I want the rMake tree to compile and import on Python 3 so that the port can be tested.

**Acceptance criteria:**
- [ ] Work is on `main` in lhaig/rmake (the old `master`, c7c5df6, renamed). The one commit only on `garnet` (b627032, "Remove redundant copy of keystore module") is cherry-picked or recorded as not needed, with the reason in the phase notes.
- [ ] `python3 -m compileall -q rmake rmake_plugins rmake_test commands` exits 0 in the devenv.
- [ ] `make` in the rmake checkout, run in the devenv with the conary checkout on `PYTHONPATH`, builds `rmake/lib/osutil.so`, `rmake/lib/pycap.so` and `commands/chroothelper` without errors.
- [ ] `python3 -c "import rmake.server.server, rmake.worker.worker, rmake.multinode.server.dispatcher, rmake.cmdline.main"` exits 0.
- [ ] `python3 -c "from rmake.lib import osutil, pycap"` exits 0, and a test calls one function from each extension and checks its return value.

### US-002: rMake tests run under pytest
**Description:** As a developer, I want rMake's tests to run under Python 3 so that every later story can be checked.

**Acceptance criteria:**
- [ ] One command, documented in the rmake README and run with `devenv/run` from the conary checkout (with the rmake checkout mounted), runs the rMake suite on Python 3 and writes a summary of passed, failed and skipped counts per module.
- [ ] The run uses the ported Conary test helpers (`conary_test`, `testutils`) from the conary checkout, not copies.
- [ ] A baseline is recorded in `prds/research/rmake-test-baseline.md`: counts per module, and each failure grouped by cause.
- [ ] Tests that need root or chroot privileges skip with a message naming the missing capability when it is absent, and do not fail.

### US-003: Unit and smoke tests pass
**Description:** As a developer, I want `rmake_test/unit_test` and `rmake_test/smoke_test` to pass so that the core code (build job model, resolver, database, CLI parsing) is trusted.

**Acceptance criteria:**
- [ ] `rmake_test/unit_test` and `rmake_test/smoke_test` run with no failures. Each skip names its reason, and the list of skips is in the phase notes.
- [ ] The rMake job database (sqlite) round-trips a job with a trove whose name and version contain non-ASCII characters, and the values read back are `str`, not `bytes`.
- [ ] XML-RPC calls between the `rmake` client and rmake-server carry a `bytes` field and a `str` field each unchanged (a test sends `b'\x00\xff'` and `'Zoë'` and checks both).

### US-004: Chroot builds in the devenv container
**Description:** As a developer, I want the devenv container to allow the mounts and namespaces rMake's chroot helper needs so that builds run the way they would on a build host.

**Acceptance criteria:**
- [ ] The task lists the exact Linux capabilities and mounts `chroothelper` uses (mount of proc, dev and tmpfs; network unsharing). A separate entry point (for example `devenv/run-rmake`) adds `--cap-add SYS_ADMIN` and nothing else (user decision 2026-12-16; `--privileged` was rejected). If SYS_ADMIN turns out not to be enough, stop and ask before adding anything.
- [ ] With the approved options, `chroothelper` creates a chroot under `/build`, mounts `/proc` in it, runs `/bin/true` inside it, unmounts and removes it, and a test checks that `/proc/mounts` in the container has no leftover entries afterwards.
- [ ] Without the options, the same test skips with a message naming the missing capability.
- [ ] Plain `devenv/run` keeps its current privileges; the Conary baseline (2760 passed, 71 skipped, 2 known failures) is unchanged.

### US-005: Single-host build into a local repository
**Description:** As a packager, I want rmake-server to build a recipe in a chroot so that a source build works end to end before the hosted repository is involved.

**Acceptance criteria:**
- [ ] `rmake-server` starts in the devenv container as root and listens on a Unix socket; `rmake ping` returns success.
- [ ] `rmake build` of a test recipe (a small package with one C file, built with `gcc` from the Warren capsules) creates a chroot, installs the build requirements into it from a local repository, builds, and reports the job as built.
- [ ] `rmake commit` of that job puts the binary trove in the local repository, and `conary rq` lists it at the expected version.
- [ ] The functional tests in `rmake_test/functional_test/buildtest`, `workertest` and `servertest` pass, or each failure is listed with a reason.

### US-006: Build against and commit to conary-repo
**Description:** As a packager, I want rMake to resolve build requirements from and commit results to `conary-repo` so that Warren's packages live in the hosted repository.

**Acceptance criteria:**
- [ ] With an rmake config pointing at `https://host.docker.internal:8443/conary/` and the CA from `../warren/work/repo-vm/`, `rmake build` of the US-005 recipe resolves its build requirements (gcc, glibc-devel, make) from the capsules on `localhost@bootstrap:fc45`.
- [ ] `rmake commit` puts the result on the hosted repository, and `conary rq --full-versions` against it lists the new trove.
- [ ] TLS is verified. A test points rMake at the repository with a different CA and checks that the build fails with a certificate error. No option is added to turn verification off.
- [ ] The repository password is read from the 0600 file in `../warren/work/repo-vm/`. It does not appear in argv, in rMake's logs or in the job database (a test greps all three after a build).

### US-007: Multinode build
**Description:** As a packager, I want the dispatcher and a build node to run the same build so that builds can later spread across machines.

**Acceptance criteria:**
- [ ] The dispatcher, message bus and one build node start in the devenv (in one container or two on a private Docker network), and the node registers with the dispatcher (`rmake status` or the dispatcher log shows it).
- [ ] The US-006 build, submitted to the dispatcher, runs on the node and commits to `conary-repo` with the same result.
- [ ] Stopping the node during a build marks the job as failed with a message naming the node; the dispatcher keeps running.
- [ ] The message bus listens only on localhost or the private Docker network. The task reports whether the bus authenticates nodes and encrypts traffic. If it does neither, it is recorded as a security finding in the phase notes and left for later (user decision 2026-12-16): auth and TLS must be added before builds run on another machine.
- [ ] The tests in `rmake_test/functional_test` that cover the multinode code pass, or each failure is listed with a reason.

### US-008: zlib-ng-compat source recipe
**Description:** As the Warren maintainer, I want a source recipe for `zlib-ng-compat` so that one capsule can be replaced by a package built from upstream.

**Acceptance criteria:**
- [ ] `../warren/recipes/zlib-ng-compat/zlib-ng-compat.recipe` fetches the zlib-ng release tarball from upstream, checks its SHA-256 (pinned in the recipe), and builds with the zlib compatibility mode on.
- [ ] The built package provides the same `soname:` and file paths the capsule provides for `libz.so.1` and its symlinks, and a Warren test compares the two provides lists, listing any difference.
- [ ] The trove name is `zlib-ng-compat`, so `conary update` replaces the capsule by name.
- [ ] A Warren unit test parses the recipe and checks the pinned checksum and version.

### US-009: The working set
**Description:** As the Warren maintainer, I want rMake to build `zlib-ng-compat` into `conary-repo` and the image to boot with it so that the working set is proven.

**Acceptance criteria:**
- [ ] One script in Warren (a new `run-proof.sh` stage or a separate script; the task proposes which) runs `rmake build` and `rmake commit` for `zlib-ng-compat` against `conary-repo`, and a second run with nothing changed builds nothing.
- [ ] `group-bootstrap` built after the commit contains the source-built `zlib-ng-compat`, not the capsule, and `conary q zlib-ng-compat --info` in the installed root shows a non-capsule trove.
- [ ] `run-proof.sh --repo hosted` reports ALL STAGES PASSED, and both boots report the expected trove count.
- [ ] The phase notes record the times for the rMake build and for the full run.

## 4. Functional requirements

- FR-1: rMake must run on the Python 3 in the devenv image, using the Conary port from the sibling `conary` checkout.
- FR-2: Single-host mode must build in chroots populated from a Conary repository and commit to it.
- FR-3: Multinode mode must dispatch a build to a registered node and commit the result.
- FR-4: All repository traffic must use verified TLS. No option to disable verification may be added.
- FR-5: Secrets (repository password, CA key) must never appear in argv, logs, the job database or commits.
- FR-6: Extra container privileges must apply only to the rMake entry point and only after user approval.
- FR-7: Ported code keeps the upstream Apache 2.0 licence headers.

## 5. Non-goals

- A Rust or Go rewrite.
- rBuilder integration and image builds (`rmake/worker/imagecommand.py`, `rbuilderclient.py`) beyond keeping them importable.
- Source recipes for any package other than `zlib-ng-compat`.
- Replacing the toolchain (gcc, glibc, binutils) with source builds, unless D4 leads there.
- Running rMake outside the devenv (a build VM or a real host).
- Python 2 database migration for rMake's job database.
- Renaming the `localhost@bootstrap:fc45` labels.
- Upstream PRs to SAS (sassoftware/rmake returned 404 earlier).

## 6. Technical considerations

- rMake's tests use `testrunner` and Conary's `rephelp`; the Conary port moved its own tests to pytest (`py3tests/`) and kept `conary_test` running under a baseline script. US-002 should follow the same pattern.
- `pycap.c` wraps libcap. If the Python 3 C API change is large, replacing it with the `prctl`/`ctypes` calls it needs is acceptable; the task says which.
- `chroothelper` is setuid root in a normal install. In the devenv rmake-server runs as root, so the setuid bit is not needed there; the security review should still check the helper's argument handling.
- Fedora 45 ships zlib-ng in compat mode as `zlib-ng-compat`. Every package that links `libz.so.1` depends on it, so a broken build shows up in the root checks and the boot.
- rMake needs network access from the devenv container to fetch the zlib-ng tarball at commit time; build chroots themselves run with networking unshared.
- Work happens on lhaig/rmake `main`. norman state stays in the conary repo's `prds/`.

## 7. Success metrics

- The working set runs: US-009 passes end to end.
- The rMake suite has a recorded baseline and no regressions after it is set.
- The Conary baseline and the Warren tests are unchanged.

## 8. Decisions (2026-12-16)

- D1: Container privileges: `--cap-add SYS_ADMIN` on a separate rMake entry point only; plain `devenv/run` unchanged (US-004).
- D2: Message bus: restricted to localhost or a private Docker network; missing auth or TLS is recorded as a security finding and fixed before multi-machine builds (US-007).
- D3: Label: source-built packages go on `localhost@bootstrap:fc45` with the capsules, so `group-bootstrap` picks them up unchanged.
- D4: Walk down the chain. If zlib-ng-compat cannot be built from source because of something it builds on (a build requirement or a runtime library), build that package from source first, then retry. Repeat for each blocker, down to the bottom of the chain if needed: kernel headers, binutils, gcc, glibc. Each blocker becomes its own task (`norman add`), with a source recipe in `../warren/recipes/` and a test, and the image must still boot after each one. The order of the packages built, and why each was needed, is recorded in the phase notes. (Replaces the earlier gzip fallback.)

## 9. Open questions

- None.
