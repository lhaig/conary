# PRD: Warren from scratch, milestone 1: a self-hosting toolchain

## 1. Introduction

Warren today is 223 Fedora capsules on `localhost@bootstrap:fc45` and 25 toolchain capsules on `localhost@bootstrap:fc45-devel`. Only `zlib-ng-compat` (and Conary itself) is built from source through rMake. The long-term goal (user, 2026-12-16) is every package built from source, bottom up, until no Fedora capsules are left.

User decisions 2026-12-19:
- **Strategy: toolchain first, then replace.** Build the toolchain from source and make it rebuild itself. Then replace capsules bottom up with that toolchain. Warren stays bootable throughout.
- **This PRD is milestone 1 only: a self-hosting toolchain.** Later milestones (section 9) get their own PRDs.
- **Recipes are written by hand from upstream tarballs**, like `recipes/zlib-ng-compat`. Fedora's specs are a reference for patches and configure flags only.
- **From-source packages go on new Warren labels**, `localhost@warren:1` (runtime) and `localhost@warren:1-devel` (build-only). fc45 stays the capsule source.

User decisions 2026-12-20 (import):
- **Stage 1 has its own label**, `localhost@warren:1-stage1`. Stage 2 goes to `:1` and `:1-devel`. Both stages stay on the server for comparison.
- **Expected-fail lists start from our own first run.** Each recorded failure gets a reason (Fedora's known failures or an upstream bug where one matches) and the list is committed; later runs fail on any new failure.
- **Writes approved** to `localhost@warren:1`, `:1-devel` and `:1-stage1`, commits only (never remove or markremove).
- **Source troves may carry `rpm:` provisions** (decided 2026-12-20 after the 12.1 spike, warren docs/build-roots.md). Every fc45 ELF capsule requires `rpm: rtld[GNU_HASH]`, which only the glibc capsule provides, and Conary's `Provides` policy reserved every class but `file`, `soname:` and `abi:`. Conary's `Provides` policy is extended so the from-source glibc, libgcc and libstdc++ can declare the `rpm:` names capsules require, and the stage-2 chroot can be free of toolchain capsules.

The toolchain in scope, with the versions on fc45 / fc45-devel today:

| Package | Version | Role |
|---|---|---|
| kernel-headers | 7.3.3 | Linux UAPI headers |
| binutils | 2.47 | assembler, linker |
| gmp | 6.3.0 | gcc dependency |
| mpfr | 4.2.2 | gcc dependency |
| libmpc | 1.4.1 | gcc dependency |
| glibc (+ -devel, -common) | 2.44 | C library |
| gcc (+ cpp, libgcc, libstdc++, libatomic, libasan, libubsan) | 16.2.1 | compiler |

The host is aarch64 with 16 CPUs. rMake builds in a chroot inside the devenv container.

## 2. Goals

- The seven toolchain packages are built from upstream sources by rMake and committed to `localhost@warren:1-stage1` (stage 1) and `localhost@warren:1` / `:1-devel` (stage 2).
- **Stage 1:** the capsule toolchain on fc45-devel builds the from-source toolchain.
- **Stage 2:** the stage-1 toolchain rebuilds the same sources, with no gcc, binutils or glibc capsule in the build root.
- **Self-hosting proof:** stage-2 gcc and binutils produce the same output as stage 1 (gcc's own `make compare`-style check, plus compiling a test program).
- The existing proof (`run-proof.sh`, VM boot) still passes. The runtime group stays on fc45 capsules in this milestone.

## 3. User stories

### US-001: Warren labels and a source-build path to them
**Description:** As the maintainer, I want from-source packages to have their own labels, so that capsules and source builds never mix on one label.

**Acceptance criteria:**
- [ ] `build-source.sh` (or a sibling) cooks a recipe through rMake and commits it to `localhost@warren:1-stage1`, `:1` or `:1-devel`, as the stage and recipe declare. A rerun with no change commits nothing.
- [ ] `conary rq --labels --install-label` for each Warren label lists only troves built from recipes in `recipes/`. No capsule ever lands there; a check in the script refuses a capsule trove.
- [ ] Docs list the labels and what goes on each.

### US-002: kernel-headers, gmp, mpfr, libmpc from source
**Acceptance criteria:**
- [ ] Each has a recipe in `recipes/NAME/` from the upstream tarball, pinned by sha256. Patches are listed with their origin.
- [ ] Each cooks in rMake against fc45 + fc45-devel and commits to `localhost@warren:1-stage1`.
- [ ] For each, the installed file list (shared libraries, headers, pkg-config files) covers the Fedora capsule's runtime and -devel file list, with differences listed and explained in build-notes.

### US-003: binutils from source (stage 1)
**Acceptance criteria:**
- [ ] The binutils recipe cooks with the capsule gcc and commits to `:1-stage1`.
- [ ] Its testsuite (`make check` for ld, gas and binutils) runs in the build. Failures are recorded and compared with Fedora's known list; no new unexplained failure.
- [ ] `as` and `ld` from the stage-1 trove assemble and link a hello-world that runs.

### US-004: glibc from source (stage 1)
**Acceptance criteria:**
- [ ] The glibc recipe builds against the from-source kernel-headers and binutils (stage 1) and commits glibc, glibc-devel and glibc-common.
- [ ] The glibc testsuite runs. Unexpected failures (not in an explained expected-fail list) fail the task.
- [ ] A program linked against the from-source glibc in a chroot (not the system glibc) runs and reports glibc 2.44.

### US-005: gcc from source (stage 1)
**Acceptance criteria:**
- [ ] The gcc recipe builds C and C++ (no other languages) with gmp, mpfr and libmpc from US-002, against the from-source glibc and binutils, and commits gcc, cpp, libgcc, libstdc++ and the sanitizer and atomic runtimes.
- [ ] gcc's own bootstrap (`make bootstrap` with its stage-2/stage-3 compare) passes.
- [ ] The from-source gcc compiles and runs a C and a C++ test program in a chroot with no capsule toolchain installed.

### US-006: Stage 2: the toolchain rebuilds itself
**Acceptance criteria:**
- [ ] The rMake build root for stage 2 contains the stage-1 toolchain from `:1-stage1` and no gcc, binutils or glibc capsule. A check lists the build root's troves and fails if any toolchain trove comes from fc45 or fc45-devel.
- [ ] All seven packages rebuild in stage 2 and commit to `:1` and `:1-devel`.
- [ ] Stage-1 and stage-2 gcc binaries match, and binutils rebuilt with the finished stage-2 toolchain matches the committed stage-2 binutils, up to recorded differences such as build IDs and paths. Any other difference fails the task. (Clarified 2026-12-23: stage-1 binutils was compiled by Fedora's gcc, so it cannot equal stage 2.)
- [ ] rMake's e2e C build passes with `:1` and `:1-devel` as its toolchain in place of fc45-devel.

### US-007: The proof still passes
**Acceptance criteria:**
- [x] `run-proof.sh` (stages that do not commit Fedora updates) and the VM boot pass with group-bootstrap unchanged. The runtime keeps fc45 capsules in this milestone.
- [x] build-notes documents the bootstrap order, the stage-1 and stage-2 commands, and the recorded testsuite results.

## 4. Functional requirements

- FR-1: Every source tarball is pinned by sha256. No network access during a cook other than the pinned fetch.
- FR-2: Recipes are written for Warren. No Fedora spec or SRPM is cooked directly.
- FR-3: Build order: kernel-headers, gmp, mpfr, libmpc, binutils, glibc, gcc. Then the same order again for stage 2.
- FR-4: The walk-down rule holds. If a package cannot be built, build the one beneath it first; never fake a build.
- FR-5: Writes to conary-repo are limited to `localhost@warren:1`, `:1-devel` and `:1-stage1`, approved when this PRD was imported (2026-12-20). Nothing is written to fc45, fc45-devel or group-bootstrap.
- FR-6: Every task commits its recipes and tests to Warren, with `Assisted-by: Claude`.
- FR-8 (2026-12-20, task 12.4): m4 is built from source on `:1-stage1` before gmp (gmp's configure needs it and no capsule label has it), so the toolchain is eight packages: kernel-headers, m4, gmp, mpfr, libmpc, binutils, glibc, gcc. m4 is rebuilt in stage 2 like the others. The conary on `localhost@warren:tools` is refreshed (commit-tools.sh, approved 2026-12-20) so chroot cooks can use `rpm:` provisions.
- FR-9 (2026-12-21, task 13.1): tcl, expect and dejagnu are built from source on `:1-stage1` before binutils (the binutils and gcc testsuites run under DejaGnu's runtest and no capsule label has any of the three), so the stage-1 list is eleven packages: kernel-headers, m4, gmp, mpfr, libmpc, tcl, expect, dejagnu, binutils, glibc, gcc. Decided by the user under the walk-down rule (FR-4).
- FR-10 (2026-12-22, task 13.2): bison is built from source on `:1-stage1` between binutils and glibc (glibc's configure needs it and no capsule label has it), using m4 from `:1-stage1`. Decided by the user under the walk-down rule (FR-4).
- FR-11 (2026-12-22, task 13.3): the Fedora capsules gcc-c++ and libstdc++-devel 16.2.1-3.fc45 (same build as the gcc capsule, Fedora-signed, pinned by sha256) are added to `localhost@bootstrap:fc45-devel`, because gcc needs a C++14 compiler to build and no label has one. This is a one-time exception to FR-5, approved by the user: these two packages only. They build the stage-1 gcc; stage 2 uses the stage-1 g++ and its build root must hold neither.
- FR-12 (2026-12-22, task 14.1): stage 2 rebuilds eight packages (FR-3 plus m4, FR-8). Labels, decided by the user: glibc, gcc, gmp and mpfr go to `localhost@warren:1` (runtime), kernel-headers, m4, libmpc and binutils to `localhost@warren:1-devel` (build-only); builds search both (packages built after stage 2; the stage-2 builds themselves search neither, so that no build root holds two versions of a library). tcl, expect, dejagnu and bison stay on `:1-stage1` as build tools. The Fedora `libxcrypt` runtime capsule is allowed in the stage-2 build root (Fedora's python3 and coreutils need libcrypt.so.2; it is not a toolchain package); `libxcrypt-devel` is not.
- FR-13 (2026-12-22, decided by the user after task 14.1): the toolchain has AArch64 branch protection. gcc is configured with `--enable-standard-branch-protection`; it gets a second source count on `:1-stage1` (the one exception to the stage-1 freeze), and the seven compiled stage-2 packages (all but kernel-headers) are rebuilt with it, one new source count each. Their recipes check the BTI/PAC/GCS marking of what they install. Nothing is removed from a label.
- FR-14 (2026-12-23, decided by the user): rMake's hosted e2e test may commit to `localhost@rmake:e2e` (one hello per run) and `localhost@rmake:support` (conary and conary-policy when out of date) for US-006. No other label may change.
- FR-15 (2026-12-23, decided by the user): the conary defect found in task 16.1 (installing several packages into a separate root fails while the download thread runs) is fixed before US-007's proof.
- FR-7: Conary's `r.Provides` accepts `rpm:` provisions (for example `r.Provides('rpm: rtld[GNU_HASH]', '%(essentiallibdir)s/ld-linux-aarch64.so.1')`), with unit tests; existing provision classes behave as before.

## 5. Non-goals

- Config files, systemd units and install-time actions for source-built packages (milestone 2, section 9).
- Go applications (milestone 3, section 9).
- Moving group-bootstrap or the bootable root to from-source packages (milestone 4).
- Languages other than C and C++ in gcc.
- x86_64. This milestone is aarch64 only.
- A cross-compiling bootstrap. Stage 1 uses the capsule toolchain as the host compiler.

## 6. Technical considerations

- **Build time.** gcc bootstrap and the glibc testsuite take hours on 16 CPUs. Tasks that run them need long timeouts and background runs.
- **Build root.** rMake's chroot resolves build requirements by label. Stage 1 builds after the first need from-source packages from `:1-stage1` ahead of fc45-devel, and stage 2 needs a resolution order that takes the toolchain from `:1-stage1` and excludes the fc45-devel toolchain. Check how rMake's `resolveTroves` / installLabelPath handles this before writing recipes.
- **Packaging.** Conary policy splits components (`:runtime`, `:devel`, `:lib`). The capsule names (`glibc-devel`, `libstdc++`) differ from Conary's component model. Map them in docs and in the e2e test's build requirements.
- **Container.** The devenv container's own Fedora toolchain is not involved; builds run in rMake chroots.

## 7. Success metrics

- `:1` and `:1-devel` together hold the toolchain packages at stage 2, split as in FR-12.
- The stage-1 and stage-2 comparison passes.
- rMake's e2e C build passes with the from-source toolchain.
- run-proof and the VM boot are unchanged.

## 8. Open questions

Resolved at import (2026-12-20), see section 1: stage 1 on `:1-stage1`; expected-fail lists from our own first run, each failure explained.

## 9. Roadmap: later milestones

Each milestone below gets its own PRD before it is planned. This section records scope and order only.

### Milestone 2: service integration (config files, systemd units, install-time actions)

Added 2026-12-19 (user). Must land before any package with a daemon, a system user or a unit file is built from source (systemd, dbus, openssh, util-linux, shadow-utils), so it comes before milestones 3 and 4.

Today the capsules carry their unit files and `/etc` configs, and their RPM scriptlets run in the target root at install. A from-source package has no scriptlets: Conary uses tag handlers instead, and conary-policy has none for systemd (it predates it).

Scope:
- **Files that come with a Fedora SRPM** (unit files, sysconfig, `tmpfiles.d`, `sysusers.d`, `pam.d`, logrotate): kept next to the recipe in `recipes/NAME/` and added with `r.addSource(..., dest=...)`, each with its origin and licence noted like patches. Where upstream ships its own (systemd, many daemons), use upstream's.
- **Config marking:** rely on Conary's `Config` policy for `/etc` (local edits merged on update) and `InitialContents` for files written once. Document the mapping from RPM `%config(noreplace)` / `%ghost`.
- **Install-time actions as tag handlers** (tag description plus handler script, owned by the package that owns the tool): at least `sysusers` (create users and groups), `tmpfiles` (create directories), systemd units (`daemon-reload`, enable per presets), `ld.so.conf.d` / ldconfig; review info pages, `/etc/shells` and alternatives.
- **Idempotence with capsules:** while capsules and source builds are mixed, both RPM scriptlets and tag handlers can run for the same users and units, so every handler must be safe to run twice and on a root a capsule already set up.

Proof (to be refined in its PRD):
- A from-source package with a unit file, a sysusers entry and a tmpfiles entry installs into an empty root: the user exists, the directory exists with the right owner, the unit is enabled per preset, and an update that changes the shipped config keeps a local edit.
- Removing the package runs the matching handler actions (or documents what is left behind, as RPM does).
- The VM boots with the package's service running.

### Milestone 3: Go applications

Added 2026-12-20 (user decisions). First proof: Bongo (bongo-project), a Go mail service using chi and templ. Comes after milestone 2 because a long-running service needs its units, users and config handling.

Decisions:
- **Toolchain:** golang as a Fedora capsule on `localhost@bootstrap:fc45-devel`, pinned to one Fedora release the way glibc-devel is pinned, so a Fedora update cannot change the compiler unnoticed. Building Go from source (it bootstraps from an older Go) moves to milestone 5 with the other toolchain capsules.
- **Dependencies:** the rMake chroot has no network, so `go mod download` cannot run in a build. Each app has two sources pinned by sha256: the upstream tarball and a `vendor` tarball made by `go mod vendor` at the tagged commit, produced by a Warren script, not by hand. The build runs `go build -mod=vendor`.
- **templ (Bongo):** the generated `_templ.go` files go in the source tarball at first; templ becomes a packaged build tool later.
- **No prebuilt-binary shortcut:** it skips the offline build and dependency discovery this milestone is meant to prove, and conflicts with the from-source goal.
- **Static where possible:** build with `CGO_ENABLED=0` when the app allows it, so the binary has almost no runtime dependencies.

Order (to be refined in its PRD):
- Spike first: cook a trivial Go hello-world through rMake against the golang capsule. Check that Conary's strip and debuginfo policies handle a Go binary and what ELF dependencies Conary records for it (untested in this port).
- Then the vendor-tarball script and a Go recipe pattern (Warren docs).
- Then Bongo: recipe, systemd unit, sysusers and config through the milestone 2 handlers; it installs into a root and its service runs in the VM.

### Milestone 4: bootable core from source

Move group-bootstrap's members from fc45 capsules to `localhost@warren:1`, bottom up, keeping the VM boot passing at every step.

### Milestone 5: the rest

The remaining capsules, until no Fedora capsule is left.
