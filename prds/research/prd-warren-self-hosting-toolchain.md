# PRD: Warren from scratch, milestone 1: a self-hosting toolchain

## 1. Introduction

Warren today is 223 Fedora capsules on `localhost@bootstrap:fc45` and 25 toolchain capsules on `localhost@bootstrap:fc45-devel`. Only `zlib-ng-compat` (and Conary itself) is built from source through rMake. The long-term goal (user, 2026-12-16) is every package built from source, bottom up, until no Fedora capsules are left.

User decisions 2026-12-19:
- **Strategy: toolchain first, then replace.** Build the toolchain from source and make it rebuild itself. Then replace capsules bottom up with that toolchain. Warren stays bootable throughout.
- **This PRD is milestone 1 only: a self-hosting toolchain.** Later milestones (bootable core from source, then the rest) get their own PRDs.
- **Recipes are written by hand from upstream tarballs**, like `recipes/zlib-ng-compat`. Fedora's specs are a reference for patches and configure flags only.
- **From-source packages go on new Warren labels**, `localhost@warren:1` (runtime) and `localhost@warren:1-devel` (build-only). fc45 stays the capsule source.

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

- The seven toolchain packages are built from upstream sources by rMake and committed to `localhost@warren:1` / `:1-devel`.
- **Stage 1:** the capsule toolchain on fc45-devel builds the from-source toolchain.
- **Stage 2:** the stage-1 toolchain rebuilds the same sources, with no gcc, binutils or glibc capsule in the build root.
- **Self-hosting proof:** stage-2 gcc and binutils produce the same output as stage 1 (gcc's own `make compare`-style check, plus compiling a test program).
- The existing proof (`run-proof.sh`, VM boot) still passes. The runtime group stays on fc45 capsules in this milestone.

## 3. User stories

### US-001: Warren labels and a source-build path to them
**Description:** As the maintainer, I want from-source packages to have their own labels, so that capsules and source builds never mix on one label.

**Acceptance criteria:**
- [ ] `build-source.sh` (or a sibling) cooks a recipe through rMake and commits it to `localhost@warren:1` or `:1-devel`, as the recipe declares. A rerun with no change commits nothing.
- [ ] `conary rq --labels --install-label localhost@warren:1-devel` lists only troves built from recipes in `recipes/`. No capsule ever lands there; a check in the script refuses a capsule trove.
- [ ] Docs list the labels and what goes on each.

### US-002: kernel-headers, gmp, mpfr, libmpc from source
**Acceptance criteria:**
- [ ] Each has a recipe in `recipes/NAME/` from the upstream tarball, pinned by sha256. Patches are listed with their origin.
- [ ] Each cooks in rMake against fc45 + fc45-devel and commits to `localhost@warren:1-devel` (headers and -devel parts) and `:1` (runtime libraries).
- [ ] For each, the installed file list (shared libraries, headers, pkg-config files) covers the Fedora capsule's runtime and -devel file list, with differences listed and explained in build-notes.

### US-003: binutils from source (stage 1)
**Acceptance criteria:**
- [ ] The binutils recipe cooks with the capsule gcc and commits to `:1-devel`.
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
- [ ] The rMake build root for stage 2 contains the stage-1 toolchain from `:1-devel` and no gcc, binutils or glibc capsule. A check lists the build root's troves and fails if any toolchain trove comes from fc45 or fc45-devel.
- [ ] All seven packages rebuild in stage 2 and commit new versions.
- [ ] Stage-1 and stage-2 gcc and binutils binaries match, up to recorded differences such as build IDs and paths. Any other difference fails the task.
- [ ] rMake's e2e C build passes with `:1-devel` as its toolchain in place of fc45-devel.

### US-007: The proof still passes
**Acceptance criteria:**
- [ ] `run-proof.sh` (stages that do not commit Fedora updates) and the VM boot pass with group-bootstrap unchanged. The runtime keeps fc45 capsules in this milestone.
- [ ] build-notes documents the bootstrap order, the stage-1 and stage-2 commands, and the recorded testsuite results.

## 4. Functional requirements

- FR-1: Every source tarball is pinned by sha256. No network access during a cook other than the pinned fetch.
- FR-2: Recipes are written for Warren. No Fedora spec or SRPM is cooked directly.
- FR-3: Build order: kernel-headers, gmp, mpfr, libmpc, binutils, glibc, gcc. Then the same order again for stage 2.
- FR-4: The walk-down rule holds. If a package cannot be built, build the one beneath it first; never fake a build.
- FR-5: Writes to conary-repo are limited to `localhost@warren:1` and `:1-devel`, approved when this PRD is imported. Nothing is written to fc45, fc45-devel or group-bootstrap.
- FR-6: Every task commits its recipes and tests to Warren, with `Assisted-by: Claude`.

## 5. Non-goals

- Moving group-bootstrap or the bootable root to from-source packages (milestone 2).
- Languages other than C and C++ in gcc.
- x86_64. This milestone is aarch64 only.
- A cross-compiling bootstrap. Stage 1 uses the capsule toolchain as the host compiler.

## 6. Technical considerations

- **Build time.** gcc bootstrap and the glibc testsuite take hours on 16 CPUs. Tasks that run them need long timeouts and background runs.
- **Build root.** rMake's chroot resolves build requirements by label. Stage 2 needs a resolution order that prefers `:1-devel` and excludes the fc45-devel toolchain. Check how rMake's `resolveTroves` / installLabelPath handles this before writing recipes.
- **Packaging.** Conary policy splits components (`:runtime`, `:devel`, `:lib`). The capsule names (`glibc-devel`, `libstdc++`) differ from Conary's component model. Map them in docs and in the e2e test's build requirements.
- **Container.** The devenv container's own Fedora toolchain is not involved; builds run in rMake chroots.

## 7. Success metrics

- `:1-devel` holds the seven packages at stage 2.
- The stage-1 and stage-2 comparison passes.
- rMake's e2e C build passes with the from-source toolchain.
- run-proof and the VM boot are unchanged.

## 8. Open questions

- Should stage 2 versions replace stage 1 on the same label (newer source count), or should stage 1 go on a separate label such as `:1-stage1`? Decide during import.
- glibc and gcc testsuite failures need an expected-fail list. Should it start from Fedora's, or from our own first run?
