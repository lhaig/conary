# PRD: RPM capsule boot proof (aarch64)

Status: done 2026-12-05. Created 2026-12-04.

User decisions (2026-12-04):
- Mixed route: encapsulate existing RPMs first, replace them with source-built
  packages later.
- Target aarch64.
- The proof ends in a full disk image that boots.
- Minimal package closure.
- Conary itself is inside the booted system.
- systemd-boot as the bootloader.
- cloud-init and openssh-server in the image, so Lima manages it fully.
- OS build files go in a new sibling repo, `../conary-distro`.
- rMake will be ported in another sibling repo, `../rmake`, under a later PRD.
- zstd capsules require Python 3.14+.
- `devenv/run` gets a /distro mount and an opt-in root mode.
- Container packages approved: dosfstools, mtools, e2fsprogs, util-linux
  (sfdisk), dracut and dnf5-plugins. Anything beyond that set is still asked
  first.
- The installed root and the image are built on a named Docker volume
  (case-sensitive), not on the macOS bind mount.
- The user downloads the rMake source into `../rmake`.

## 1. Introduction / Overview

The Python 3 port of Conary can cook, commit, install, verify and erase a single
small package (devenv/pkg_smoke.sh). Nobody has yet shown that Conary can carry a
whole operating system. This PRD defines the first proof of that.

Conary can "encapsulate" an RPM: the RPM file is stored unchanged inside a Conary
package (a *capsule*), and installing that package installs the RPM through rpm
into the target root.

The proof works in six steps:
1. Take a minimal, dependency-complete set of Fedora 45 aarch64 RPMs.
2. Encapsulate each one and commit it to a local Conary repository.
3. Define one Conary group that contains them all.
4. Install the group into an empty root directory with `conary update`.
5. Turn that root into a bootable GPT disk image with systemd-boot.
6. Boot the image in a VM on the Apple silicon host (QEMU and Lima), where the
   booted system runs `conary query` against its own installed database.

Conary itself is the one package built from source, from this checkout. That
makes the image the first "mixed" system: RPM capsules plus one source-built
Conary package.

Terms:
- **Capsule / encapsulated RPM:** a Conary package whose payload is an unchanged
  .rpm file, cooked with a `CapsuleRecipe` and `r.addCapsule('<file>.rpm')`.
- **Trove:** Conary's name for a package, component or group.
- **Group:** a Conary trove that lists other troves; installing it installs them
  all (`GroupRecipe`).
- **Label:** a Conary repository branch name such as `localhost@bootstrap:fc45`.
- **Closure:** a set of RPMs where every requirement of every RPM is provided by
  another RPM in the set.

Repositories:
- **conary** (this repo, /Users/stokvis/dev/lhaig/conary): Conary library fixes,
  their py3tests, and the devenv changes.
- **conary-distro** (new, /Users/stokvis/dev/lhaig/conary-distro): OS build
  files. This is the roots list, the fetch script, the capsule recipe generator,
  the group recipe, the Conary recipe, and the image, boot and run-proof
  scripts. Generated artefacts go in its gitignored `work/` directory. devenv/run
  mounts it into the container at `/distro`.

## 2. Goals

- G-1: `conary-distro/run-proof.sh` runs the whole proof from an empty `work/`
  directory and prints one line per stage. It exits 0 only if the VM boots to a
  working system with Conary on it.
- G-2: Every RPM in the image reaches the root through Conary, as a capsule from
  the local repository. No RPM is installed into the root by rpm or dnf directly.
- G-3: The booted VM runs `conary query` successfully and lists every trove in the
  group, matching the count from the host-side install.
- G-4: The RPM set is pinned: a manifest records name, epoch, version, release,
  arch and SHA-256 of every RPM. A rerun with the same manifest installs the same
  bytes.
- G-5: Each Conary bug found on the way is fixed in the conary repo with a
  py3tests test, under the usual norman rules (tests first, mutation-checked).

## 3. User Stories

### US-001: devenv support for conary-distro
**Description:** As the developer, I want the dev container to see the
conary-distro repo and to run selected commands as root, so that the proof's
stages can run in the container. Both changes are user-approved.

**Acceptance Criteria:**
- [ ] With `/Users/stokvis/dev/lhaig/conary-distro` present, `devenv/run ls
  /distro` lists its top level. When the directory is absent, devenv/run still
  works and simply does not mount it.
- [ ] `devenv/run --root id -u` prints `0`. `devenv/run id -u` still prints the
  host uid (unchanged default).
- [ ] devenv/README.md documents both.
- [ ] A named Docker volume (for example `conary-distro-build`) is mounted at
  `/build` in the container. It is case-sensitive ext4 and holds the installed
  root and the image while they are built.
- [ ] The approved packages are added to devenv/Dockerfile: dosfstools, mtools,
  e2fsprogs, util-linux, dracut and dnf5-plugins. `devenv/run sh -c 'command
  -v mkfs.vfat mcopy mkfs.ext4 sfdisk dracut'` finds all five. Any further
  package is asked for first.

### US-002: Zstd RPM payloads
**Description:** As a packager, I want Conary to read Fedora RPMs so that they can
be encapsulated. Fedora compresses RPM payloads with zstd, but
`conary/rpmhelper.py` (`UncompressedRpmPayload`, about line 808) only handles
gzip, bzip2, lzma/xz and uncompressed. Python 3.14+ ships `compression.zstd` in
the standard library. The user decided that zstd capsules require Python 3.14+,
with no external fallback.

**Acceptance Criteria:**
- [ ] Given an RPM whose PAYLOADCOMPRESSOR tag is `zstd`, on Python 3.14+,
  `rpmhelper.UncompressedRpmPayload(f)` returns a stream whose bytes equal
  `rpm2cpio` output for the same file.
- [ ] On an interpreter without `compression.zstd` (3.12, 3.13), the same call
  raises `rpmhelper.UnknownCompressionType` whose message names zstd and Python
  3.14. Tests force this case by hiding the module.
- [ ] Given a PAYLOADCOMPRESSOR tag naming an unknown method, the call still
  raises `UnknownCompressionType` (unchanged).
- [ ] `cvc cook` of a CapsuleRecipe with `r.addCapsule('<a Fedora 45 aarch64
  zstd rpm>')` exits 0 and produces a changeset containing one capsule trove.

### US-003: Pinned, dependency-complete RPM set
**Description:** As a packager, I want a script that resolves a minimal Fedora 45
aarch64 RPM closure from a list of root package names and downloads it with a
manifest, so that the proof starts from a known, complete set.

**Acceptance Criteria:**
- [ ] `conary-distro/fetch-rpms.sh conary-distro/roots.txt work/` writes every
  RPM of the closure into `work/rpms/`. It also writes `work/manifest.tsv`
  with one line per RPM:
  `name<TAB>epoch<TAB>version<TAB>release<TAB>arch<TAB>sha256`, sorted by name.
- [ ] Weak dependencies (Recommends/Suggests) are not included.
- [ ] The closure is checked offline: every `rpm -qp --requires` entry of every
  RPM, rich (boolean) dependencies included, is satisfied by a `--provides` or a
  file of another RPM in the set. The script exits non-zero and lists the
  unsatisfied requirements otherwise.
- [ ] `roots.txt` contains at least: kernel-core, systemd, systemd-boot-unsigned,
  bash, coreutils, util-linux, e2fsprogs, python3, rpm, cloud-init,
  openssh-server, sudo, plus whatever Conary's runtime needs (US-005). It does not
  contain dnf.
- [ ] Re-running with `--manifest work/manifest.tsv` downloads exactly those
  NEVRAs and fails if any SHA-256 differs.

### US-004: Capsule recipes generated and committed
**Description:** As a packager, I want one capsule recipe per RPM generated from
the manifest and committed to a local repository, so that every RPM becomes a
Conary trove.

**Acceptance Criteria:**
- [ ] `conary-distro/make-capsules.py work/` writes one recipe per RPM to
  `work/recipes/<name>/<name>.recipe`. Each is a `CapsuleRecipe` with exactly one
  `r.addCapsule('<file>.rpm')`, `name` equal to the RPM name, and `version` equal
  to the RPM version. Characters Conary rejects in a version (for example `~`,
  `^`, `-`) are mapped by a documented rule, tested in conary-distro's own tests
  with a table of inputs and outputs.
- [ ] A local standalone repository server, SQLite-backed and started as in
  devenv/pkg_smoke.sh, serves label `localhost@bootstrap:fc45`. Every recipe is
  committed and cooked to it. The script exits non-zero naming the first package
  that fails, and a rerun skips troves already in the repository.
- [ ] After the stage, a repository query on the label lists one capsule trove
  per manifest line.
- [ ] Each capsule trove's RPM dependencies are carried as Conary dependencies, so
  `conary update` resolves them. Proven by installing one capsule whose
  requirement is missing from a scratch root: the install fails with a
  dependency error naming that requirement.

### US-005: Conary built from source as a package
**Description:** As a packager, I want Conary from this checkout cooked as a
normal (non-capsule) Conary package that installs into /usr and runs on the
Fedora python3 from the capsule set, so that the booted system has Conary.

**Acceptance Criteria:**
- [ ] A new recipe `conary-distro/recipes/conary/conary.recipe` (Python 3,
  CPackageRecipe) cooks a tarball of this checkout made by `git archive HEAD`.
  It builds the C extensions, installs Conary into the Fedora python3
  site-packages path, puts the `conary` and `cvc` commands in /usr/bin and the
  config in /etc/conary.
- [ ] The cooked trove's runtime requirements are all satisfied by troves in
  the group. Installing the group with dependency checks on reports no
  unresolved dependency.
- [ ] In a root populated from the group (US-006), `devenv/run --root chroot
  <root> conary --version` prints the version and exits 0.
- [ ] The existing `recipes/unified/conary/conary.recipe` in the conary repo
  (Py2-era, centos/rpath platforms) is not changed.

### US-006: Group install into an empty root
**Description:** As a packager, I want one group listing every capsule trove plus
Conary installed into an empty directory with `conary update`, so that the root
is produced entirely by Conary.

**Acceptance Criteria:**
- [ ] `conary-distro/recipes/group-bootstrap/group-bootstrap.recipe` (a
  GroupRecipe) is generated from the manifest plus `conary`. It is committed and
  cooked to the label.
- [ ] `conary update group-bootstrap=localhost@bootstrap:fc45 --root /build/root`
  into an empty `/build/root` exits 0 with dependency checks enabled (no
  `--no-deps`).
- [ ] `conary query --root /build/root` lists N+2 troves: N capsule troves, conary
  and the group.
- [ ] `rpm --root /build/root -qa` lists exactly the manifest's NEVRAs.
- [ ] `conary verify --all --root /build/root` exits 0. If it reports changes made
  by RPM scriptlets, such as generated config files, each one is either fixed or
  listed in the stage output as an accepted difference with a reason.
- [ ] The RPM scriptlets that create users and groups have run:
  `/build/root/etc/passwd` contains `root`, `sshd` and the `systemd-*` system
  users.

### US-007: Bootable GPT disk image with systemd-boot
**Description:** As a packager, I want the populated root turned into a raw GPT
disk image with an EFI system partition and systemd-boot, so that it boots like a
real install.

**Acceptance Criteria:**
- [ ] `conary-distro/make-image.sh /build/root /build/image.raw` creates a raw image
  (default 6 GiB) with two partitions:
  - partition 1: EFI system partition, vfat, 512 MiB
  - partition 2: Linux root, ext4, the rest
  `sfdisk --dump /build/image.raw` shows them with the GPT type GUIDs for ESP
  (C12A7328-F81F-11D2-BA4B-00A0C93EC93B) and Linux root aarch64
  (B921B045-1DF0-41C3-AF44-4C6F280D3FAE).
- [ ] The root partition is populated from `/build/root` without loop mounts, using
  `mkfs.ext4 -d`. The finished image is then copied to
  `conary-distro/work/image.raw` on the host, for the boot stages.
- [ ] The ESP is populated without loop mounts, using `mkfs.vfat` plus `mcopy`.
  It holds:
  - systemd-boot's `systemd-bootaa64.efi`, taken from the installed root, at
    `/EFI/BOOT/BOOTAA64.EFI`
  - the kernel and initramfs
  - `/loader/loader.conf`
  - one entry, `/loader/entries/conary-bootstrap.conf`. Its command line names
    the root partition by PARTUUID and sets `console=ttyAMA0` and `selinux=0`.
- [ ] An initramfs exists for the installed kernel version, built by dracut
  against the installed root through `devenv/run --root`.
- [ ] `/build/root/etc/fstab` mounts the root partition by UUID, and the ESP at
  /boot.
- [ ] The image contains `/etc/cloud/cloud.cfg.d/90-datasource.cfg` with
  `datasource_list: [ NoCloud, None ]`. Under QEMU, where there is no data
  source, cloud-init must not delay boot past the US-008 timeout.

### US-008: Boot check in QEMU and Lima
**Description:** As a packager, I want the image booted headless in a VM with an
automatic pass/fail, so that "it boots" is a test, not a manual check.

**Acceptance Criteria:**
- [ ] The image contains a systemd oneshot unit, `bootstrap-selftest.service`,
  added by the image step rather than by an RPM. It runs after
  multi-user.target, runs `conary query`, and writes exactly one line to the
  serial console:
  - `BOOTSTRAP-SELFTEST OK troves=<count>` on success
  - `BOOTSTRAP-SELFTEST FAIL <reason>` on failure
  Under the QEMU runner it then powers the VM off; under Lima it stays up.
- [ ] `conary-distro/boot-vm.sh qemu work/image.raw` runs on the macOS host. It
  starts `qemu-system-aarch64` with these settings:
  - `-M virt -accel hvf -cpu host`
  - firmware `/opt/homebrew/share/qemu/edk2-aarch64-code.fd`
  - a virtio disk holding a copy of the image
  - the serial console on stdio
  It exits 0 only if the console shows `BOOTSTRAP-SELFTEST OK troves=<N+2>`,
  matching the US-006 count, within 300 s. It exits non-zero on the FAIL line or
  on timeout.
- [ ] `conary-distro/boot-vm.sh lima work/image.raw` boots a copy of the image
  with Lima 2.3 (vmType vz, aarch64, the image as the boot disk).
  `limactl start` must succeed, which needs cloud-init and sshd in the guest. It
  exits 0 only if both of these hold:
  - `limactl shell <instance> sudo conary query | wc -l` equals N+2
  - the selftest OK line is in Lima's serial log
  It stops and deletes its instance afterwards, pass or fail.
- [ ] The console or serial log of the last run of each runner is kept at
  `work/boot-qemu.log` and `work/boot-lima.log`.

### US-009: One-command proof
**Description:** As the developer, I want one script that runs every stage in
order and stops at the first failure, so that the proof can be rerun after any
change.

**Acceptance Criteria:**
- [ ] `conary-distro/run-proof.sh` runs these stages in order, printing
  `PASS <stage>` or `FAIL <stage>` plus the tail of that stage's log:
  1. fetch
  2. capsule recipes
  3. repository commit
  4. conary package
  5. group
  6. root install
  7. image
  8. boot (qemu)
  9. boot (lima)
- [ ] It exits 0 and prints `ALL STAGES PASSED` only if every stage passed.
- [ ] Container stages run through `devenv/run ... </dev/null` from the conary
  checkout. The boot stages run on the host.
- [ ] A rerun either resumes a stage cleanly or starts it over. It never reuses a
  half-written artefact: each stage writes to a temporary name and renames it on
  success.

## 4. Functional Requirements

- FR-1: devenv/run must mount ../conary-distro at /distro when the directory
  exists. It must offer an opt-in `--root` mode; the default stays the host
  uid. (User-approved devenv change.)
- FR-2: Conary must decompress zstd RPM payloads with `compression.zstd` on
  Python 3.14+. On older interpreters it must raise UnknownCompressionType
  naming zstd and the 3.14 requirement.
- FR-3: The RPM set must be dependency-complete, exclude weak dependencies, and
  be pinned by a manifest with a SHA-256 per RPM.
- FR-4: Every RPM must be committed as its own capsule trove on label
  `localhost@bootstrap:fc45` in a local SQLite-backed standalone repository.
- FR-5: Conary must be cooked from this checkout, by a new Python 3 recipe, into
  a normal trove on the same label.
- FR-6: A single group trove must list every capsule trove and conary.
- FR-7: The root must be produced only by `conary update` of the group into an
  empty directory, with dependency checks on.
- FR-8: The image must be a raw GPT disk with an EFI system partition booted by
  systemd-boot and an ext4 root. Its partitions must be built without loop
  mounts.
- FR-9: The boot check must be automatic and must pass under QEMU with HVF.
  Under Lima (vz) it must pass with a working `limactl shell`.
- FR-10: OS build files live in the conary-distro repo, and generated artefacts
  in its gitignored `work/`. Conary library fixes live in the conary repo.
- FR-11: Every Conary production change must follow the norman rules for the
  conary repo:
  - py3tests first, mutation-checked
  - gates green: py3tests, compile_check, pyflakes against HEAD, pkg_smoke
  - no new conary_test failures against the latest baseline (t395)
  conary-distro scripts get their own tests (pytest or shell checks) for any
  logic, such as the version mapping and the manifest check.

## 5. Non-Goals (Out of Scope)

- x86_64 (a follow-up once aarch64 works).
- Building anything from source except Conary itself, and any toolchain
  bootstrap.
- rMake. It will be ported from the archived SAS Apache-2.0 source into
  /Users/stokvis/dev/lhaig/rmake under a separate PRD (user decision). The user
  downloads the source.
- Enforcing RPM Conflicts/Obsoletes, and updates or rollback between two RPM
  sets.
- Package updates from inside the VM, users other than root and Lima's default
  user, Secure Boot, SELinux enforcing (the image boots with selinux=0), and a
  graphical console.
- Mirroring, signing or a public repository. The repository is local and
  throwaway.
- Changing conary-policy (mounted read-only). If the proof needs a policy change,
  stop and ask.

## 6. Technical Considerations

- **rpm 6.1 behaviour already known in this port:**
  - There is no NODEPS problem filter, so a transaction aborts on any unmet
    requirement. That is why FR-3 demands a complete closure.
  - Lua scriptlets run in-process; their output has been flushed since 3.93.
- **Shared files between RPMs** (for example `/usr/lib/.build-id` links and
  shared directories): Conary's capsule install must accept files owned by more
  than one RPM. Expect bugs here; each one gets a py3test.
- **Chroot and root:** RPM scriptlets run chrooted into the target root. The
  devenv python3 has cap_sys_chroot, which the capsule tests use. Check whether
  that covers a full group install. If it does not, use `devenv/run --root` for
  the install stage too. dracut and the `chroot ... conary --version` check use
  `--root`.
- **Container packages (approved):** dosfstools, mtools, e2fsprogs (for
  `mkfs.ext4 -d`), util-linux (sfdisk), dracut and dnf5-plugins (`dnf download`
  with `--forcearch`/`--resolve`). Anything else is asked for first.
- **Host side:** the host has QEMU (Homebrew, with edk2-aarch64-code.fd) and Lima
  2.3.0 (`limactl`, vz). The boot stages run on the macOS host, not in the
  container.
- **Lima:** `limactl start` waits for its guest agent over ssh. That needs
  cloud-init in the guest, which reads Lima's NoCloud cidata disk, plus sshd.
  cloud-init is Python and pulls in many Python RPMs, so expect a larger closure
  (perhaps 250-400 RPMs) and more scriptlets. Lima creates its own user through
  cloud-init, so `sudo` is in the roots list.
- **zstd:** cooking or installing zstd capsules requires Python 3.14+. The
  devenv has 3.15, and Fedora 45's python3 inside the image is 3.14 or newer.
- **Disk and time:** expect 400-800 MB of RPMs and one cook per RPM. The commit
  and cook stage must be resumable (US-004, US-009).
- **Case-insensitive host filesystem:** the macOS bind mount ignores case, so
  the installed root and the image are built on a named Docker volume at
  `/build` (user decision). Only the RPMs, manifest, generated recipes,
  repository and logs live in `conary-distro/work/`. RPMs stay whole inside
  capsules, so case never matters there. The finished image is copied to
  `work/` for the host-side boot stages.
- **rMake source:** the user downloads it into `../rmake`, because the qm broker
  refuses git access to the sassoftware owner.
- **Existing harness:** reuse the server and repository setup from
  devenv/pkg_smoke.sh rather than writing a new one.

## 7. Success Metrics

- `conary-distro/run-proof.sh` prints `ALL STAGES PASSED` on an empty `work/`.
- The QEMU console log shows `BOOTSTRAP-SELFTEST OK troves=<N+2>`.
- `limactl shell` inside the Lima instance lists N+2 troves with `conary query`.
- Zero RPMs reach the root outside Conary: `rpm -qa` in the root matches the set
  of capsule troves in `conary query`.
- Every Conary bug found has a py3tests test, and the conary_test baseline after
  the work shows no new failures against t395 (2759 pass, 2 known failures).

## 8. Open Questions

None. All were resolved with the user on 2026-12-04:
- bootloader: systemd-boot
- Lima: cloud-init, openssh-server and sudo are included
- OS build files: `../conary-distro`, mounted at /distro
- installed root and image: a named Docker volume at /build
- zstd: requires Python 3.14+, with no fallback
- root steps: `devenv/run --root`
- container packages: the six listed in US-001 are approved
- rMake: port the SAS code under a separate PRD; the user downloads the source
  into `../rmake`

## 9. Outcome (2026-12-05)

`conary-distro/run-proof.sh` passes all nine stages from an empty work/ in
618 s: 223 Fedora 45 aarch64 RPMs as capsules, conary built from this
checkout, group-bootstrap (225 troves) installed into an empty root, a GPT
image with systemd-boot, and the selftest OK under QEMU (hvf) and Lima (vz).
The conary_test baseline is unchanged against t395.

Deviations and decisions:
- Trust change (Conary 2971c7a4d): rpm 6 verifies signatures against the
  target root's keyring, so `--root` installs of signed capsules use the host
  rpm keyring. Verification stays on; the signing key must be on the host.
- Capsule transactions set `_install_langs=all` and `_excludedocs=0`, so host
  rpm macros do not drop files from the root.
- Bare-soname provides for capsule libraries in private directories
  (user-approved); rich rpm dependencies are left to rpm.
- rpm2cpio removed from the conary package (path conflict with rpm).
- fstab, the cloud-init config, an empty machine-id, the selftest unit and
  networkd setup go into a staging copy of /build/root, not /build/root
  itself (US-007 named /build/root/etc/fstab).
- Roots added beyond the PRD list: dbus-broker and systemd-pam (systemd only
  Recommends them; logind and user sessions need them).
- conary verify reports every rpm %ghost file; check 3 accepts them (Later).
