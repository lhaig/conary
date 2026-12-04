# PRD: RPM capsule boot proof (aarch64)

Status: research (not imported). Created 2026-12-04.

User decisions (2026-12-04): mixed route (encapsulate existing RPMs first, replace
with source-built packages later); target aarch64; the proof ends in a full disk
image that boots; minimal package closure; Conary itself is inside the booted
system.

## 1. Introduction / Overview

The Python 3 port of Conary can cook, commit, install, verify and erase a single
small package (devenv/pkg_smoke.sh). Nobody has yet shown that Conary can carry a
whole operating system. This PRD defines the first proof of that.

Conary can "encapsulate" an RPM: the RPM file is stored unchanged inside a Conary
package (a *capsule*), and installing the Conary package installs the RPM through
rpm into the target root. The proof takes a minimal, dependency-complete set of
Fedora 45 aarch64 RPMs and encapsulates each one. It then commits them to a local
Conary repository and defines one Conary group containing them all.

That group is installed into an empty root directory with `conary update`, and
the root becomes a bootable disk image. The image boots in a VM on the Apple
silicon host, and the booted system can run `conary query` against its own
installed database.

Conary itself is the one package built from source (from this checkout), which
makes the image the first "mixed" system: RPM capsules plus one source-built
Conary package.

Terms:
- **Capsule / encapsulated RPM:** a Conary package whose payload is an unchanged
  .rpm file, cooked with a `CapsuleRecipe` and `r.addCapsule('<file>.rpm')`.
- **Trove:** Conary's name for a package, component or group.
- **Group:** a Conary trove that lists other troves; installing it installs them
  all (`GroupRecipe`).
- **Label:** a Conary repository branch name such as `localhost@bootstrap:fc45`.
- **Closure:** a set of RPMs in which every requirement of every RPM is provided
  by another RPM in the set.

## 2. Goals

- G-1: One command (`bootstrap/run-proof.sh`) runs the whole proof from an empty
  work directory and prints one line per stage. It exits 0 only if the VM boots to
  a working system with Conary on it.
- G-2: Every RPM in the image reaches the root through Conary, as a capsule from
  the local repository. No RPM is installed into the root by rpm or dnf directly.
- G-3: The booted VM runs `conary query` successfully and lists every trove in the
  group, matching the count from the host-side install.
- G-4: The RPM set is pinned: a manifest records name, epoch, version, release,
  arch and SHA-256 of every RPM. A rerun with the same manifest installs the same
  bytes.
- G-5: Each Conary bug found on the way is fixed in this repo with a py3tests
  test, under the usual norman rules (tests first, mutation-checked).

## 3. User Stories

### US-001: Zstd RPM payloads
**Description:** As a packager, I want Conary to read Fedora RPMs so that they can
be encapsulated. Fedora compresses RPM payloads with zstd, and
`conary/rpmhelper.py` (`UncompressedRpmPayload`, about line 808) only handles
gzip, bzip2, lzma/xz and uncompressed. Python 3.14+ ships `compression.zstd` in
the standard library; the container has Python 3.15.

**Acceptance Criteria:**
- [ ] Given an RPM whose PAYLOADCOMPRESSOR tag is `zstd`,
  `rpmhelper.UncompressedRpmPayload(f)` returns a stream whose bytes equal
  `rpm2cpio` output for the same file.
- [ ] Given a PAYLOADCOMPRESSOR tag naming an unknown method, the call raises
  `rpmhelper.UnknownCompressionType` (unchanged behaviour).
- [ ] `cvc cook` of a CapsuleRecipe with `r.addCapsule('<a Fedora 45 aarch64
  zstd rpm>')` exits 0 and produces a changeset containing one capsule trove.
- [ ] On an interpreter without `compression.zstd`, the zstd case raises
  UnknownCompressionType naming zstd rather than crashing with ImportError.
  Conary's Python floor stays 3.12, so tests force this case by hiding the
  module.

### US-002: Pinned dependency-complete RPM set
**Description:** As a packager, I want a script that resolves a minimal Fedora 45
aarch64 RPM closure from a list of root package names and downloads it with a
manifest, so that the proof starts from a known, complete set.

**Acceptance Criteria:**
- [ ] `bootstrap/fetch-rpms.sh bootstrap/roots.txt <outdir>` writes every RPM of
  the closure into `<outdir>/rpms/`. It also writes `<outdir>/manifest.tsv` with
  one line per RPM: `name<TAB>epoch<TAB>version<TAB>release<TAB>arch<TAB>sha256`,
  sorted by name.
- [ ] Weak dependencies (Recommends/Suggests) are not included.
- [ ] The closure is checked offline: `rpm -qp --requires` of every RPM, rich
  (boolean) dependencies included, is satisfied by `--provides` or by a file of
  another RPM in the set. The script exits non-zero and lists the unsatisfied
  requirements otherwise.
- [ ] `bootstrap/roots.txt` contains at least: kernel-core, systemd, systemd-boot
  (or grub2-efi-aa64, see Open Questions), bash, coreutils, util-linux,
  e2fsprogs, python3, rpm, plus whatever Conary's runtime needs (US-006). It does
  not contain dnf.
- [ ] Re-running with `--manifest <outdir>/manifest.tsv` downloads exactly those
  NEVRAs and fails if any SHA-256 differs.

### US-003: Capsule recipes generated and committed
**Description:** As a packager, I want one capsule recipe per RPM generated from
the manifest and committed to a local repository, so that every RPM becomes a
Conary trove.

**Acceptance Criteria:**
- [ ] `bootstrap/make-capsules.py <outdir>` writes one recipe per RPM under
  `<outdir>/recipes/<name>/<name>.recipe`. Each is a `CapsuleRecipe` with
  `name` equal to the RPM name and `version` equal to the RPM version
  (characters Conary does not allow in a version mapped by a documented rule,
  tested in py3tests). It contains exactly one `r.addCapsule('<file>.rpm')`.
- [ ] A local standalone repository server (as in devenv/pkg_smoke.sh, SQLite)
  serves label `localhost@bootstrap:fc45`. Every recipe is committed and cooked
  to it, and the script exits non-zero naming the first package that fails.
- [ ] After the stage, `conary rq --labels --install-label
  localhost@bootstrap:fc45` lists one trove per manifest line.
- [ ] Each capsule trove's RPM dependencies are carried as Conary dependencies,
  so `conary update` resolves them. Proven by installing one capsule whose
  requirement is missing from the root: the install fails with a dependency
  error naming that requirement.

### US-004: Conary built from source as a package
**Description:** As a packager, I want Conary from this checkout cooked as a
normal (non-capsule) Conary package that installs into /usr and runs on the
Fedora python3 from the capsule set, so that the booted system has Conary.

**Acceptance Criteria:**
- [ ] A new recipe `bootstrap/recipes/conary/conary.recipe` (Python 3,
  CPackageRecipe) cooks this checkout (a tarball made by `git archive HEAD`).
  It builds the C extensions and installs Conary into the Fedora python3
  site-packages path with its config under /etc/conary.
- [ ] The cooked trove's runtime requirements are satisfied by troves in the
  group. Installing the group with dependency checks on reports no unresolved
  dependency.
- [ ] In a root populated from the group (US-005), `chroot <root> conary
  --version` prints the version and exits 0. This is run in the devenv
  container; see Technical Considerations about chroot rights.
- [ ] The existing `recipes/unified/conary/conary.recipe` (Py2-era, centos/rpath
  platforms) is not changed.

### US-005: Group install into an empty root
**Description:** As a packager, I want one group listing every capsule trove
plus Conary, installed into an empty directory with `conary update`, so that the
root is produced entirely by Conary.

**Acceptance Criteria:**
- [ ] `bootstrap/recipes/group-bootstrap/group-bootstrap.recipe` (GroupRecipe)
  is generated from the manifest plus `conary`, and is committed and cooked to
  the label.
- [ ] `conary update group-bootstrap=localhost@bootstrap:fc45 --root <root>`
  into an empty `<root>` exits 0 with dependency checks enabled (no
  `--no-deps`).
- [ ] `conary query --root <root>` lists N+2 troves: N capsule troves, conary and
  the group.
- [ ] `rpm --root <root> -qa` lists exactly the manifest's NEVRAs.
- [ ] `conary verify --all --root <root>` exits 0. If it reports changes made by
  RPM scriptlets (for example generated config files), each one is either fixed
  or listed in the stage output as an accepted difference, with a reason.
- [ ] The RPM scriptlets that create users and groups have run:
  `<root>/etc/passwd` contains `root` and the `systemd-*` system users.

### US-006: Bootable GPT disk image
**Description:** As a packager, I want the populated root turned into a raw GPT
disk image with an EFI system partition, so that it boots like a real install.

**Acceptance Criteria:**
- [ ] `bootstrap/make-image.sh <root> <image.raw>` creates a raw image of a
  documented size (default 4 GiB) with two partitions:
  - partition 1: EFI system partition, vfat, about 512 MiB
  - partition 2: Linux root, ext4, the rest
  `sfdisk --dump <image.raw>` shows both, with GUID types ESP
  (C12A7328-F81F-11D2-BA4B-00A0C93EC93B) and Linux root aarch64
  (B921B045-1DF0-41C3-AF44-4C6F280D3FAE).
- [ ] The root partition is populated from `<root>` without loop mounts (for
  example `mkfs.ext4 -d <root>`), so the step runs unprivileged.
- [ ] The ESP is populated without loop mounts (for example `mkfs.vfat` plus
  `mcopy`). It holds the bootloader EFI binary at `/EFI/BOOT/BOOTAA64.EFI`, the
  kernel and initramfs from `<root>/boot` or `<root>/usr/lib/modules`, and a
  loader entry (or grub config) whose command line names the root partition by
  PARTUUID and sets `console=ttyAMA0` and `selinux=0`.
- [ ] An initramfs exists for the installed kernel version, built by dracut from
  the installed root (see Technical Considerations).
- [ ] `<root>/etc/fstab` mounts the root partition by UUID and the ESP at /boot/efi
  (or /efi).

### US-007: Boot check in a VM
**Description:** As a packager, I want the image booted headless in a VM with an
automatic pass/fail, so that "it boots" is a test, not a manual check.

**Acceptance Criteria:**
- [ ] The image contains a systemd oneshot unit `bootstrap-selftest.service`
  (installed by the image step, not by an RPM). After multi-user.target it runs
  `conary query` and writes exactly one line to the serial console:
  `BOOTSTRAP-SELFTEST OK troves=<count>` on success, or
  `BOOTSTRAP-SELFTEST FAIL <reason>`. It then powers the VM off.
- [ ] `bootstrap/boot-vm.sh qemu <image.raw>` runs on the macOS host. It uses
  `qemu-system-aarch64 -M virt -accel hvf -cpu host`, UEFI firmware
  `/opt/homebrew/share/qemu/edk2-aarch64-code.fd`, a virtio disk and the serial
  console on stdio. It works on a copy of the image and exits 0 only if the
  console shows `BOOTSTRAP-SELFTEST OK troves=<N+2>`, where N+2 is the US-005
  count, within a timeout (default 300 s). It also exits non-zero on the FAIL
  line or a timeout, and saves the console log.
- [ ] `bootstrap/boot-vm.sh lima <image.raw>` boots the same image with Lima
  (vmType vz, aarch64, the image as a raw disk) and checks the same selftest line
  in Lima's serial log. `limactl start` may report a timeout because the image
  has no cloud-init or ssh. The runner must not treat that alone as failure, and
  must stop and delete its instance afterwards.
- [ ] The serial console log of the last run is kept at
  `<outdir>/boot-<runner>.log`.

### US-008: One-command proof
**Description:** As the developer, I want one script that runs every stage in
order and stops at the first failure, so that the proof can be rerun after any
change.

**Acceptance Criteria:**
- [ ] `bootstrap/run-proof.sh <outdir>` runs these stages in order, printing
  `PASS <stage>` or `FAIL <stage>` plus the tail of that stage's log:
  1. fetch
  2. capsule recipes
  3. repository commit
  4. conary package
  5. group
  6. root install
  7. image
  8. boot (qemu)
- [ ] It exits 0 and prints `ALL STAGES PASSED` only if every stage passed.
- [ ] The container stages run through `devenv/run ... </dev/null`. The boot
  stage runs on the host.
- [ ] A rerun into the same `<outdir>` either resumes cleanly or starts the stage
  over. It never reuses a half-written artefact.

## 4. Functional Requirements

- FR-1: Conary must decompress zstd RPM payloads (rpmhelper) when the
  interpreter provides `compression.zstd`. Otherwise it must raise
  UnknownCompressionType naming zstd.
- FR-2: The RPM set must be dependency-complete and pinned by a manifest with
  SHA-256 per RPM, and must exclude weak dependencies.
- FR-3: Every RPM must be committed as its own capsule trove on label
  `localhost@bootstrap:fc45` in a local SQLite-backed standalone repository.
- FR-4: Conary must be cooked from this checkout by a new Python 3 recipe into a
  normal trove on the same label.
- FR-5: A single group trove must list every capsule trove and conary.
- FR-6: The root must be produced only by `conary update` of the group into an
  empty directory, with dependency checks on.
- FR-7: The image must be a raw GPT disk with an EFI system partition and an
  ext4 root, built without loop mounts or host root privileges.
- FR-8: The boot check must be automatic (selftest line on the serial console)
  and must run under QEMU with HVF. A Lima (vz) runner must also be provided.
- FR-9: Every Conary production change must follow the norman rules for this
  repo: py3tests first, mutation-checked, gates green (py3tests, compile_check,
  pyflakes vs HEAD, pkg_smoke), and no new conary_test failures against the
  latest baseline.
- FR-10: New scripts and recipes live under a new top-level `bootstrap/`
  directory, except Conary library fixes, which go where the code is. Generated
  artefacts (RPMs, repository, roots, images) live in the work directory, which
  must be gitignored or outside the repo.

## 5. Non-Goals (Out of Scope)

- x86_64 (follow-up once aarch64 works).
- Building anything from source except Conary itself. No toolchain bootstrap and
  no rMake or clean-root build tool; those are later PRDs.
- Enforcing RPM Conflicts/Obsoletes, and capsule updates or rollback between two
  RPM sets.
- Networking, package updates from inside the VM, users other than root, Secure
  Boot, SELinux enforcing (booted with selinux=0), and a graphical console.
- Mirroring, signing or a public repository. The repository is local and
  throwaway.
- Changing conary-policy (mounted read-only). If the proof needs a policy change,
  stop and ask.

## 6. Technical Considerations

- **rpm 6.1 behaviour already known in this port:**
  - There is no NODEPS problem filter, so a transaction aborts on any unmet
    requirement. That is why FR-2 demands a complete closure.
  - The IGNOREARCH/VERIFY problem filter is set only for old fixtures.
  - Lua scriptlets run in-process; output is flushed since 3.93.
- **Shared files between RPMs** (for example `/usr/lib/.build-id` links and
  shared directories): Conary's capsule install must tolerate files owned by more
  than one RPM. Expect bugs here. Each one gets a py3test.
- **Chroot rights:** RPM scriptlets run chrooted into the target root. The
  devenv container's python3 has cap_sys_chroot (used by the capsule tests).
  Check whether that covers a full group install. Root-only steps such as dracut
  and `chroot <root> conary --version` may need to run as root in the container
  (`devenv/run` currently runs as the host uid). Any change to devenv/run or the
  Dockerfile needs user approval before it is made.
- **Container packages:** the image stage is expected to need packages not in
  devenv/Dockerfile: dosfstools, mtools, e2fsprogs (mkfs.ext4 -d), util-linux
  sfdisk, dracut, and possibly systemd-ukify or grub2 tools. Adding them is a
  container change and needs user approval. List the exact set in the task.
- **Initramfs:** dracut must run against the installed root (chroot or
  `--sysroot`). Fedora's kernel has virtio_blk, ext4 and vfat as modules, so an
  initramfs is required. The alternative, a kernel with those built in, is out of
  scope.
- **Host side:** the host has QEMU (Homebrew, with edk2-aarch64-code.fd) and Lima
  2.3.0 (`limactl`, vz) installed. The boot stage runs on the macOS host, not in
  the container.
- **Lima:** Lima's start waits for its guest agent over ssh, which needs
  cloud-init in the guest. The minimal image has neither, so the Lima runner
  relies on the serial log. Adding cloud-init (a Python package with many
  dependencies) would make `limactl shell` work; that is an open question.
- **zstd:** Python 3.14+ has `compression.zstd`. The port's minimum is 3.12, so
  zstd capsules need a 3.14+ cook host or a fallback (the `zstd` binary or a
  python-zstandard import). Pick one in US-001 and record the choice.
- **Disk and time:** the closure is expected to be 150-300 RPMs (roughly
  300-600 MB), with one cook per RPM. Make cook and commit batchable and
  resumable (US-008).
- **Versions:** RPM versions can contain characters Conary versions reject (for
  example `~` and `^`). The mapping rule in US-003 must be tested and documented.
- **Existing harness:** reuse the server and repository setup from
  devenv/pkg_smoke.sh rather than writing a new one.

## 7. Success Metrics

- `bootstrap/run-proof.sh` prints `ALL STAGES PASSED` on a clean work
  directory, and the QEMU console log shows
  `BOOTSTRAP-SELFTEST OK troves=<N+2>`.
- The Lima runner shows the same selftest line in its serial log.
- Zero RPMs reach the root outside Conary: `rpm -qa` in the root equals the set
  of capsule troves in `conary query`.
- Every Conary bug found has a py3tests test, and the conary_test baseline after
  the work shows no new failures against the latest baseline (t395: 2759 pass,
  2 known failures).

## 8. Open Questions

1. Bootloader: systemd-boot (simpler, loader entries, needs systemd-boot-unsigned
   in the closure) or grub2-efi-aa64 (closer to a default Fedora install)?
   Suggested: systemd-boot.
2. Should the image include cloud-init and openssh-server, so Lima can manage it
   fully (`limactl shell`), at the cost of a larger closure?
3. Work directory location: under the repo's gitignored `tmp/` (simple, but disk
   use grows on the case-insensitive bind mount) or a separate host directory
   mounted into the container (needs a devenv/run change, so user approval)?
4. zstd on a Python 3.12 or 3.13 cook host: fall back to the `zstd` binary, or
   require 3.14+ for cooking capsules?
5. Root versus capability in the container for dracut and chroot steps: run
   those stages as root through a new devenv/run option (container change), or
   find unprivileged equivalents?
6. Should rMake (archived Apache-2.0 source at github.com/sassoftware/rmake) be
   ported next as the clean-root build tool, or replaced with a small new tool?
   Out of scope here; decide before the next PRD. Note that the qm broker
   currently refuses git access to the sassoftware owner.
