# PRD: Warren from scratch, milestone 4: a permanent repository and the core image from source

## 1. Introduction

The Warren image boots, but almost all of it is repackaged Fedora: 223 RPMs ("capsules") from 158 source packages, plus Conary. Of those source packages only `zlib-ng` is replaced by a source build in the image. `glibc`, `gcc`, `gmp` and `mpfr` are built from source (milestone 1) but not in the image yet.

Two problems are solved here:

1. **The repository has no permanent name.** Every package version contains the repository's host name, and ours say `localhost`. A version cannot be renamed later, so the name has to change before the many packages still to come are built. All packages also exist only on one laptop; the last backup is from 2026-12-17, on the same disk, and is older than the whole toolchain.
2. **The image is not ours.** This PRD replaces the core of it (C library, compiler runtimes, base libraries, shell, core tools, login and SSH) with packages built from upstream source.

This is milestone 4 of the roadmap in `prds/done/prd-warren-self-hosting-toolchain.md` (section 9), with the repository work added in front. Milestone 3 (Go applications) is independent and can come before or after.

### User decisions, 2026-12-26

- **Name:** `repo.warrenlinux.org`. A version reads `glibc=repo.warrenlinux.org@warren:1/2.44-1-1`.
- **Move:** rebuild everything under the new name; do not clone the old packages.
- **SELinux:** wanted in Warren, but not in this image. The image here is as small as possible and exists to show that Conary works. Recipes keep SELinux as a build option, so it can be added without rewriting them (section 3.4).
- **Sources are published too:** anyone who can read the repository can check out a package's recipe and sources, change it and build it locally (US-016).
- **Goal:** a core image from source. The kernel, systemd, Python, RPM and Rust packages may still come from Fedora; they get a later PRD.
- **Server:** on existing TydeWhatMay hardware. It fits on `nomad-prod`, with conditions; see section 3.5.
- Nobody runs Warren yet, so breaking changes are fine: no migration code and no compatibility switches.

### Words used here

| Word | Meaning |
|---|---|
| capsule | a Fedora RPM wrapped as a Conary package |
| label | a named branch in a repository, such as `repo.warrenlinux.org@warren:1` |
| build repository | the repository VM on the laptop; every build commits here |
| server | the machine behind `repo.warrenlinux.org`; it receives finished packages only |
| chroot | the clean directory tree rMake builds a package in |

## 2. Goals

- Every source-built Warren package has a `repo.warrenlinux.org` version. No source-built package is on a `localhost` label that anything still uses.
- The toolchain bootstrap is repeated from the Fedora capsules under the new name, and gives the same files as the first time, apart from recorded differences.
- A copy of every package exists off the laptop, and a restore has been rehearsed.
- `repo.warrenlinux.org` serves signed packages over HTTPS to clients that log in.
- The image contains no RPM of the 61 source packages in section 6.2: each is built from source, replaced by a Warren package, or dropped with a reason.
- The image boots in QEMU and Lima after every group of replacements.

## 3. Design

### 3.1 Two repositories, one name each

| Repository | Holds | Leaves the laptop? |
|---|---|---|
| `localhost` (exists) | Fedora capsules (`@bootstrap:fc45`, `:fc45-devel`), `group-bootstrap`, the old source builds | never |
| `repo.warrenlinux.org` (new) | only packages built from `recipes/` | yes, to the server |

Both run in the VM `conary-repo` on the laptop. Fedora RPMs never go on the new repository. That settles the question of redistributing Fedora's packages and trademarks by not doing it.

### 3.2 Build here, copy there

Builds commit to the build repository on the laptop. A separate, deliberate step copies chosen labels to the server with Conary's mirror (`scripts/mirror`). So:

- rMake never talks to the server. Its message bus has mutual TLS since phase 10, but stays off the internet.
- The packaging work does not wait for the server.
- A package that proves wrong on the laptop has not been published.

### 3.3 Labels on the new repository

The layout of milestone 1 is kept: `@warren:tools`, `@warren:1-stage1`, `@warren:1`, `@warren:1-devel`, `@warren:1-test`. `:1`, `:1-devel` and `:tools` are copied to the server, each with its `:source` packages, so that others can build with them (US-016).

### 3.4 SELinux: a build option, off for now

Conary builds one recipe in several flavours, and has a `selinux` flag for this. A recipe that supports SELinux asks for it only when the flag is on:

    if Use.selinux:
        r.addBuildRequires(['libselinux:devel'])   # and --with-selinux

- This milestone builds the `!selinux` flavour only, for the smallest image.
- A later PRD builds libselinux, its tools and a policy, then the `selinux` flavour of the same recipes. Both flavours can be on the same label, and a system chooses one.
- Four Fedora packages that stay in this milestone need `libselinux` directly: cloud-init, dbus-broker, krb5 and lvm2. The SELinux libraries therefore stay in the image as capsules for those four. SELinux is switched off at boot (`selinux=0`) as soon as coreutils, PAM or shadow-utils is replaced, because files written by tools without SELinux support would get wrong labels.

### 3.5 The server on `nomad-prod`

Assessed by the Infra session on 2026-12-26; nothing has been changed there.

| Subject | Finding | Plan |
|---|---|---|
| Memory | 512 MB fits, but leaves almost nothing for another application. No burst above the limit. | 2 workers under a hard 512 MB limit; measure a large commit first |
| Disk | The shared volume (10 GB) is too small, and filling it would stop every application's database | A separate 20 GB volume, about EUR 1.15 a month |
| Backup | The existing backup deletes objects after 30 days. Package files are written once, so they would disappear from it. | A place without expiry for the files, with an incremental upload; the database uses the existing nightly dump |
| Uploads | Traefik stops a request after 60 seconds, and the setting is per port, not per host name | A separate port with long timeouts for uploads. Conary builds the upload address from the address the client used, so readers can use port 443 later. |
| Access | Uploads come only from the laptop | Private network (tailnet) only at first. The certificate then needs a DNS check with an OVH key limited to `warrenlinux.org`. |
| Database | The shared PostgreSQL is version 17 and requires TLS | Test Conary on 17 with TLS; ours is 18 over a local socket |

If memory gets tight, `nomad-prod` can be made larger for about EUR 3 a month more, with a few minutes of downtime for all sites. Prices are from third-party lists and need checking at Hetzner.

## 4. User stories

### Part A: the permanent repository

#### US-001: One place for the repository name
**Description:** As the maintainer, I want the Warren repository name in one setting, so that scripts, recipes and tests do not each carry it.

**Acceptance criteria:**
- [ ] One file defines the Warren host (`repo.warrenlinux.org`) and the capsule host (`localhost`). The shell scripts and Python modules read them from there.
- [ ] A test fails when `localhost@warren` appears in any tracked file outside `docs/`.
- [ ] Recipes name build requirements without a host where Conary allows it. Where a recipe needs a label (gcc, glibc, binutils and others name one today), it is on the new host.
- [ ] The whole Warren suite passes.

#### US-002: The build repository serves the new name
**Description:** As the maintainer, I want the laptop VM to serve `repo.warrenlinux.org` next to `localhost`, so that builds get permanent versions before a server exists.

**Acceptance criteria:**
- [ ] `repo-vm.sh up` creates a second repository (its own database and contents directory) with server name `repo.warrenlinux.org`. A second `up` changes nothing.
- [ ] The VM's certificate covers the name; clients verify it with the existing CA. Verification is never turned off.
- [ ] A client with both repositories configured lists capsules from one and an empty Warren repository from the other.
- [ ] The `localhost` repository has the same troves before and after.
- [ ] A commit to `repo.warrenlinux.org@warren:1` without a login is refused.

#### US-003: Backup and restore
**Description:** As the maintainer, I want the repositories copied off the laptop, so that a lost disk does not cost months of builds.

**Acceptance criteria:**
- [ ] One command writes a database dump first and then the package files of both repositories, encrypted, to a place outside the laptop. The order matters: files are only ever added, so files newer than the dump do no harm.
- [ ] A restore into a throwaway VM gives the same trove list, and `conary verify`-style checks of 10 packages, glibc and gcc included, find no difference.
- [ ] The command fails loudly when the target cannot be reached, and prints the age of the last good backup.
- [ ] No password or key appears in arguments, logs or the backup's file names.
- [ ] This is done **before** US-004, so the first toolchain is safe while the second is built.

#### US-004: Rebuild the toolchain under the new name
**Description:** As the maintainer, I want stages 1 and 2 repeated from the Fedora capsules, so that the bootstrap is proven repeatable and carries the new name.

**Acceptance criteria:**
- [ ] `commit-tools.sh`, `STAGE=1` and `STAGE=2` build all listed packages on `repo.warrenlinux.org`, with the same checks and testsuites as milestone 1. No new unexplained testsuite failure.
- [ ] The recipes are the final ones from milestone 1, so branch protection is on in stage 1 from the start and no package needs a second source count for it.
- [ ] `compare_stages.py` compares the new stage 2 with the one on `localhost@warren:1` and `:1-devel`. Every difference is explained in build-notes; an unexplained one fails the task.
- [ ] The chroot of a stage-2 build holds no Fedora toolchain capsule, as today.
- [ ] zlib-ng-compat, warren-tag-handlers and chrony are rebuilt on `repo.warrenlinux.org@warren:1`.
- [ ] The wall time of each stage is recorded.

#### US-005: Signed packages
**Description:** As a user of Warren, I want packages signed, so that a package changed on the server or on the way is refused.

**Acceptance criteria:**
- [ ] Packages on `:1`, `:1-devel` and `:tools` carry a signature by a Warren release key. The private key is not in the VM, on the server, in a repository or in a log.
- [ ] A client set to require the key (`trustThreshold`) installs a signed package.
- [ ] The same client refuses a package that is unsigned, signed by another key, or changed after signing. Each case has a test.
- [ ] The public key is in the image and in the Warren repository on GitHub.
- [ ] Docs say how to replace the key if it is lost or stolen.

#### US-006: The server
**Description:** As the maintainer, I want `repo.warrenlinux.org` on a real server, so that packages can be installed from anywhere and exist in a second place.

**Acceptance criteria:**
- [ ] The server runs as its own job with its own database role, a hard memory limit and its own disk space. The role cannot read another application's database.
- [ ] Before any deploy: a commit of the gcc package with 2 workers stays below a hard 512 MB limit, and the peak is recorded.
- [ ] HTTPS works with a publicly trusted certificate; a client needs no private CA. The server is reachable on the private network only.
- [ ] A read without a login is refused. The account used by clients cannot write; only the mirror account can.
- [ ] An upload the size of the gcc package succeeds through the proxy. The long timeouts apply to the upload port only; the settings of port 443 are unchanged.
- [ ] The database is in the platform's nightly backup. The package files are copied off-site to a place without expiry: a file older than 30 days is still there. One restore of both is rehearsed.
- [ ] A full package disk cannot stop another application: the files are on their own volume.
- [ ] The Conary server's tests pass on the server's architecture and PostgreSQL version before it is deployed (the build repository is aarch64 with PostgreSQL 18).
- [ ] Creating or changing anything on production is approved by the user at the time.

#### US-007: Copy packages to the server
**Description:** As the maintainer, I want one command that publishes finished packages, so that publishing is a decision and not a side effect of a build.

**Acceptance criteria:**
- [ ] The command copies `:1`, `:1-devel` and `:tools`, binaries and `:source` packages, from the build repository to the server. `:1-stage1`, `:1-test` and all of `localhost` are never copied; a test proves the refusal.
- [ ] For every binary package on the server, the `:source` package it was built from is there too, with its recipe, patches and tarballs.
- [ ] It first lists what would be copied, and copies only when told to.
- [ ] A second run copies nothing. An interrupted run can be repeated.
- [ ] It refuses an unsigned package.
- [ ] A root installed from the server equals a root installed from the build repository.

### Part B: the build tools

#### US-008: Find out what the 61 packages need to build
**Description:** As the maintainer, I want the build order known before writing recipes, so that a missing tool does not stop the work halfway.

**Acceptance criteria:**
- [ ] A file lists, for each package of section 6.2: version, upstream URL, licence, build tools, build libraries, and whether Fedora's patches matter.
- [ ] A script orders the packages from that file and fails on a cycle. Each cycle has a written way out (for example, build once without the optional part).
- [ ] It also lists which of the other 97 source packages the image could do without. The image is meant to be as small as possible: a package is in it only when something else in it, or a check, needs it.
- [ ] Tools with no package on any label are named. The user approves the final list before US-009 starts.

#### US-009: Build tools from source
**Description:** As the maintainer, I want the common build tools built from source, so that the core packages do not depend on Fedora's.

**Acceptance criteria:**
- [ ] make, tar, patch, perl, gettext, autoconf, automake, libtool, pkgconf, flex, gperf, ninja and meson, as corrected by US-008, are on `:1-devel`, built by the stage-2 toolchain.
- [ ] Meson runs on Fedora's Python capsule in this milestone. That is the one accepted Fedora build tool besides those US-008 names.
- [ ] A check prints the Fedora capsules in the chroot of each build and fails on one that is not on an allowed list. The list only gets shorter.

#### US-016: Others can build Warren packages
**Description:** As someone else who uses Warren, I want to fetch a package's recipe and sources and build it on my own machine, so that I can check it or change it.

**Acceptance criteria:**
- [ ] On a machine that has only a read account for the repository, `cvc checkout chrony=repo.warrenlinux.org@warren:1` gives the recipe and its patches.
- [ ] `cvc cook chrony.recipe` there builds the package, with the tarballs taken from the repository. The upstream site is not contacted.
- [ ] Changing the recipe and cooking again gives a package that installs into a scratch root. Nothing is written to the Warren repository.
- [ ] Every build requirement is on `:1`, `:1-devel` or `:tools`. For that, bison, tcl, expect and dejagnu are rebuilt on `:1-devel`; today they exist only on `:1-stage1`. A check fails when a recipe on `:1` needs something that is not published, and lists the Fedora tools US-009 has not replaced yet.
- [ ] A page in the Warren repository explains it: configuration, checkout, build, and `cvc shadow` for keeping a changed version in one's own repository.

### Part C: the core image

#### US-010: Our C library under a Fedora userland
**Description:** As the maintainer, I want glibc, libgcc, libstdc++, gmp and mpfr from source in the image first, so that the riskiest swap is proven early.

**Acceptance criteria:**
- [ ] The image group takes these packages from `repo.warrenlinux.org@warren:1` in place of the capsules.
- [ ] The group cooks with dependency checks on: every remaining capsule finds the library names and symbol versions it needs.
- [ ] No file belongs to both a capsule and a source build.
- [ ] The image boots in QEMU and Lima; `limactl shell` logs in; `ldd --version` reports our build.
- [ ] A capsule whose Fedora build is newer than ours and needs a newer symbol makes the group fail with the symbol's name.

#### US-011: Base libraries
**Acceptance criteria:**
- [ ] The 26 libraries of section 6.2 are on `:1` (development files included, by component) with their upstream tests run and results recorded.
- [ ] For each, `provides_diff.py` lists what the capsule provides and ours does not; every line has a reason.
- [ ] OpenSSL's version and library name match what the remaining capsules need, or those capsules are listed as blocked.
- [ ] The image with these libraries boots in QEMU and Lima.

#### US-012: Shell and core tools
**Acceptance criteria:**
- [ ] bash, coreutils, sed, grep, gawk, findutils, diffutils, gzip, cpio, procps-ng, psmisc, hostname, iproute and kmod are on `:1` and in the image.
- [ ] The `!selinux` builds link against neither `libselinux` nor `libaudit`; a check over the installed files fails if one does.
- [ ] coreutils, sed and findutils carry the SELinux option in their recipes.
- [ ] A remaining capsule's install script that calls these tools still works in an empty root.
- [ ] The image boots in QEMU and Lima.

#### US-013: Disks, users, login
**Acceptance criteria:**
- [ ] util-linux, e2fsprogs, shadow-utils, PAM, sudo and openssh are on `:1` and in the image, using the service handlers of milestone 2 for users, directories and units.
- [ ] PAM's configuration is a plain set of files owned by Warren packages; authselect is gone.
- [ ] Logging in over SSH with a key works, `sudo` works for the cloud-init user, a wrong password is refused, and root cannot log in with a password. Each is a test in the VM.
- [ ] setuid programs are exactly those on a written list, with owner and mode.
- [ ] util-linux, shadow-utils, PAM, sudo and openssh carry the SELinux option in their recipes.
- [ ] An update of openssh keeps the host keys and an edited `sshd_config`.

#### US-014: Warren's own base files
**Description:** As a user, I want the system to say that it is Warren, so that it does not present itself as Fedora.

**Acceptance criteria:**
- [ ] `/etc/os-release` has `ID=warren`, `NAME="Warren Linux"` and Warren's URL. No Fedora name or logo is shown at boot or login.
- [ ] Packages replace setup, filesystem, fedora-release, fedora-repos, the systemd presets, crypto-policies, ca-certificates and tzdata. No Fedora signing key or repository file is in the image.
- [ ] cloud-init and dracut still work with the new `ID`; if either needs a setting to accept it, the setting is in a Warren package.
- [ ] The image boots in QEMU and Lima, and Lima's user is created.

#### US-015: Final proof
**Acceptance criteria:**
- [ ] From an empty root, the image group installs with the core packages from `repo.warrenlinux.org` and boots in QEMU and Lima.
- [ ] A check names every Fedora RPM in the image and fails if one belongs to a source package of section 6.2.
- [ ] Rebuilding bash, util-linux and openssh inside chroots without the replaced capsules works.
- [ ] build-notes has the count of packages from source and from Fedora, and the list for the next PRD.

## 5. Functional requirements

- FR-1: Source tarballs are pinned by SHA-256 and checked against the upstream signature where one exists. A build has no network access beyond the pinned fetch.
- FR-2: Recipes are written for Warren. Fedora's spec files are a reference for flags and patches; none is built directly.
- FR-3: If a package cannot be built, the one beneath it is built first. No build is faked and no failing test is skipped without a recorded reason.
- FR-4: No Fedora capsule is ever committed to `repo.warrenlinux.org`; the existing capsule check covers the new host.
- FR-5: SELinux support is behind `Use.selinux` in every recipe that has it, never removed. This milestone builds with the flag off, and those builds link against none of `libselinux`, `libsemanage`, `libsepol` and `libaudit`. The flag being on is not tested here.
- FR-6: Compiled packages keep AArch64 branch protection; the marking check of milestone 1 runs on each.
- FR-7: Each replacement is committed only after the image with it boots. The previous image group stays installable.
- FR-8: Nothing is removed from any label.
- FR-9: Write approvals are given at import, per label. Copying to the server and any change on production are approved each time.
- FR-10: Every task commits its recipes, tests and notes to Warren with `Assisted-by: Claude`.

## 6. Scope

### 6.1 Not in this milestone

- SELinux: its libraries, tools and policy, and the `selinux` builds. Later PRD.
- The kernel, systemd, dbus, Python and its modules, RPM, Rust, cloud-init, dracut, curl, krb5 and gnupg2: next PRD.
- Public or anonymous access to the repository, and a public launch.
- Building Fedora capsules under the new name.
- x86_64 packages. (The server may run on x86_64; the packages are aarch64.)
- An installer, a desktop, and an update policy for security fixes.
- Conary's rewrite in another language.

### 6.2 The 61 source packages (91 of the 223 RPMs)

| Group | Count | Packages |
|---|---|---|
| Built already, to be rebuilt under the new name | 5 | glibc, gcc, gmp, mpfr, zlib-ng |
| Base libraries (US-011) | 26 | xz, bzip2, zstd, lz4, ncurses, readline, libxcrypt, attr, acl, libcap, libcap-ng, pcre2, expat, popt, file, elfutils, openssl, libeconf, libseccomp, libmnl, gdbm, sqlite, json-c, keyutils, libedit, libffi |
| Tools and login (US-012, US-013) | 20 | bash, coreutils, sed, grep, gawk, findutils, diffutils, gzip, cpio, util-linux, e2fsprogs, shadow-utils, pam, sudo, openssh, procps-ng, psmisc, iproute, kmod, hostname |
| Warren's own, or dropped (US-014) | 10 | setup, filesystem, fedora-release, fedora-repos, chkconfig, tzdata, ca-certificates, redhat-systemd-presets, crypto-policies, authselect |

The other 97 source packages (132 RPMs) stay from Fedora. US-008 may move a package between the two lists; the user approves such a change.

## 7. Technical considerations

- **Order.** US-003 comes before anything else is built. US-001, US-002 and US-004 follow in that order. US-005 to US-007 and US-016 can run beside part B, because nothing in parts B and C needs the server.
- **Versions.** The remaining capsules are Fedora 45. A source build needs the same library names and at least the same symbol versions as Fedora's, or a capsule stops working. That ties our versions to Fedora 45's until the next milestone.
- **RPM's view.** A replaced capsule is no longer in the RPM database, so the remaining capsules' needs must be met by Conary's `rpm:` provisions, as for glibc in milestone 1. File dependencies such as `/bin/sh` have not been tried this way; US-010 or US-012 must check them first.
- **Old names inside packages.** A package records what it was built with. Stage-1 packages will name `localhost` capsules there; stage-2 toolchain packages name `localhost` only for Fedora tools not yet replaced, such as make and tar.
- **Build time.** The glibc and gcc testsuites are long; US-004 runs in the background.
- **Meson and some packages' build scripts** need Python, which stays a Fedora capsule until it is built from source.

## 8. Risks

| Risk | What we do |
|---|---|
| The domain is lost, for example by a missed renewal | Automatic renewal is on before US-004. Everything before that can be renamed freely; nothing after it can. |
| Hidden need for SELinux in a remaining capsule | Its library stays until the last such capsule is gone (section 3.4) |
| Login broken by our PAM or shadow-utils | The last working image is kept; console access through QEMU is tested first |
| `nomad-prod` turns out too small | The laptop repository plus the off-site backup is enough for all of parts B and C |
| Lost signing key | Replacement procedure written and tried in US-005 |

## 9. Success metrics

- 61 of 158 source packages no longer come from Fedora.
- 0 Fedora packages on `repo.warrenlinux.org`.
- The toolchain rebuild has 0 unexplained differences.
- A full restore from the off-site copy has been done once.
- The core image boots in QEMU and Lima, with SSH and sudo working.

## 10. Open questions

1. **Server.** Approval of the separate volume, the upload port, the DNS key and the off-site store, when US-006 starts. Nothing else waits for it.
2. **Domain.** Settled: `warrenlinux.org` is registered (2026-12-26, OVH). `repo.warrenlinux.org` has no DNS entry yet, and needs none before US-006.
3. **Backup target** for US-003, if the server is not ready first.
4. **Signing key.** Where the private key is kept, and who can use it.
5. **"Linux" in the name.** The Linux Foundation's trademark rules need reading before a public launch. Not needed for a private server.
