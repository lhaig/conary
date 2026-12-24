# PRD: Warren from scratch, milestone 2: service integration

## 1. Introduction

Packages that Warren builds from source cannot yet set up a service. Fedora capsules carry RPM scriptlets that create users, make directories, enable units and restart services. Conary has no scriptlets for its own packages. It uses **tag handlers**: programs that Conary runs when files with a certain tag are installed, changed or removed. No package or policy in Warren provides a handler for systemd, users or temporary directories.

This milestone adds those handlers, documents how a recipe ships service files, and proves both with a small test service and with chrony built from source. It comes before Go applications (milestone 3) and the bootable core from source (milestone 4), which both need it.

User decisions 2026-12-23:
- **Users come from `sysusers.d`**, with directories from `tmpfiles.d`. A check refuses a build whose packaged files belong to a user or group other than root.
- **Proof: a test package, then chrony.**
- **On update of a running system: restart services that are running**, once, after the update. Packages can opt out. Nothing is restarted in an offline root.
- **Boot proof with a separate test group** on its own label. group-bootstrap is not changed.

Terms used below:
- **Offline root:** a directory installed with `conary update --root DIR`, or an image that is not booted. The test for it is that `/run/systemd/system` does not exist.
- **Running system:** `/run/systemd/system` exists.

### What Conary does today (checked in the code 2026-12-23)

| Fact | Where | Consequence |
|---|---|---|
| Files are written before handlers run. A file with an unknown owner goes to root, with a warning. | `conary/files.py:1000`, `conary/local/update.py:639` | A packaged file must be owned by root (FR-3) |
| A packaged file with a non-root owner gets a `userinfo:` or `groupinfo:` requirement. | `packagepolicy.py`, `Ownership` | The check reads these; conary-policy does not change |
| `files update` is the same call for a first install and for an update. | `update.py`, `runPostTagScripts` | Applying presets on every call would undo an administrator's `systemctl disable` (FR-5) |
| Only files that changed are passed to a handler. | `update.py:149` | A new daemon binary with an unchanged unit file triggers no unit handler (FR-6) |
| Within one step, handlers run in order of their file path. `handler update` runs before `files update`. | `TagCommand.commandOrder`, `run` | Users must come before directories, and directories before units (FR-2) |
| A failing handler is reported as an error. The update continues. | `TagCommand.run` | Tests must check the output as well as the exit code |
| A newly installed handler runs for every tagged file already in the database. | `runPostTagScripts` | Install order inside a group does not matter, except for the handler's own requirements |
| Files inside capsules are never tagged. | `TagSpec.runInfo` | Handlers act on source-built packages only |
| Tags are assigned at build time, from tag descriptions present in the build chroot. | `TagSpec.doProcess` | The handler package must be a build requirement |
| The `shlib` tag, `ld.so.conf` and `ldconfig` are handled by Conary itself. | `shlibAction` | No new ldconfig handler |

## 2. Goals

- A source-built package can ship a unit, a system user, a state directory and a config file, using only its recipe and standard file formats.
- Installing it into an empty root gives the same result as an equivalent Fedora capsule: user, directory with the right owner, and unit enabled per preset.
- Updates keep local config edits and keep an administrator's choice to enable or disable a unit.
- Handlers are safe to run twice, and on a root where a capsule's scriptlets have already run.
- chrony, built from source, runs as a service in a booted VM.
- group-bootstrap and its boot proof are unchanged.

## 3. User stories

### US-001: Spike: how the handlers learn what they need
**Description:** As the maintainer, I want the two gaps in Conary's handler calls settled by experiment, so that the handler design rests on tested behaviour.

**Acceptance criteria:**
- [ ] A test in a scratch root logs every handler call (arguments and file list) for: first install, update with a changed unit, update with only a changed binary, removal, rollback of each, and removal of the handler package itself.
- [ ] The build notes state the chosen way to tell a first install from an update, with the log lines that support it. Candidates: `files preupdate`, or a list of known units kept by the handler.
- [ ] The build notes state the chosen way to restart a service when only its binary changed. Candidates: a tag on the daemon's binary, or a Conary trove script.
- [ ] If neither works without changing Conary itself, the task stops and asks the user.
- [ ] No repository label is written.

### US-002: The handler package
**Description:** As a packager, I want one package that holds the handlers, so that recipes get service integration by requiring it.

**Acceptance criteria:**
- [ ] A Warren recipe builds a package (working name `warren-tag-handlers`) with tag descriptions in `/etc/conary/tags/` and handlers in `/usr/libexec/conary/tags/`.
- [ ] Given a package with files in `/usr/lib/sysusers.d/`, `/usr/lib/tmpfiles.d/` and `/usr/lib/systemd/system/`, when it is cooked with the handler package as a build requirement, then each file in the built package carries exactly the matching tag.
- [ ] Installing a package that uses all three tags calls the handlers in the order sysusers, tmpfiles, units. A test fails if the order changes.
- [ ] The package requires the capsules that own `systemd-sysusers`, `systemd-tmpfiles` and `systemctl`.
- [ ] The build notes say which package each handler moves to once systemd is built from source.

### US-003: Users and directories
**Acceptance criteria:**
- [ ] Given an offline root without user `warrentest`, when a package with a `sysusers.d` entry for it is installed, then `/etc/passwd` and `/etc/group` in that root contain it and the host's files are unchanged.
- [ ] In the same install, a `tmpfiles.d` entry `d /var/lib/warrentest 0750 warrentest warrentest` produces that directory with that mode and owner.
- [ ] Running the same handlers a second time leaves `/etc/passwd`, `/etc/group`, `/etc/shadow` and the directory unchanged, byte for byte and by mode and owner.
- [ ] When the user already exists with another UID, as after a capsule's scriptlet, the handler keeps that UID and exits 0.
- [ ] The tmpfiles handler creates entries only from the files it was given, not from every file on the system.
- [ ] A malformed `sysusers.d` file produces an error in Conary's output that names the file.

### US-004: Ownership check
**Acceptance criteria:**
- [ ] Given a build whose package requires `userinfo:` or `groupinfo:`, `build-source.sh` exits non-zero before `rmake commit` and names the package and the user or group.
- [ ] A build with only root-owned files commits as before.
- [ ] The error says what to do: let `tmpfiles.d` set the owner (a `d` line for a directory, a `z` line for a packaged file).

### US-005: systemd units
**Acceptance criteria:**
- [ ] First install, preset `enable`: `systemctl --root DIR is-enabled UNIT` prints `enabled`.
- [ ] First install, preset `disable`, or no preset with Fedora's final `disable *`: it prints `disabled`.
- [ ] Given a unit enabled by its preset and then disabled by the administrator, after an update with a changed unit file it is still `disabled`. The reverse case stays `enabled`.
- [ ] An update that adds a second unit applies the preset to the new unit only.
- [ ] Removing the package leaves no link to its units in `/etc/systemd/system`.
- [ ] Removing the handler package does not stop or disable any service.
- [ ] In an offline root, `daemon-reload`, start, stop and restart are never called. A stub `systemctl` that logs its calls proves it.

### US-006: Live updates
**Acceptance criteria (on a booted VM):**
- [ ] Updating a running service whose unit file changed causes a `daemon-reload` and one restart. `MainPID` changes and the service is active.
- [ ] Updating a running service when only its binary changed also causes one restart.
- [ ] A service that is stopped stays stopped after the update.
- [ ] A service marked as opted out keeps its `MainPID`, and systemd is still reloaded.
- [ ] Removing the package stops the service before its files are removed.
- [ ] If the new version fails to start, the update finishes, and Conary's output names the failed unit.

### US-007: Config files
**Acceptance criteria:**
- [ ] A file under `/etc` with a local edit on one line and a shipped change on a distant line contains both changes after the update.
- [ ] When both change the same line, the result (which text is kept, and what file or message is left) is recorded in a test and in the build notes. No local text is lost silently.
- [ ] A file marked `InitialContents` is created on first install and never changed by an update.
- [ ] The build notes map RPM `%config`, `%config(noreplace)` and `%ghost` to `Config`, `InitialContents`, `Transient` or a `tmpfiles.d` line, with one example each.

### US-008: Recipe convention and test package
**Acceptance criteria:**
- [ ] The build notes describe where service files live (`recipes/NAME/`), how they are added with `r.addSource(..., dest=...)`, and how the origin, commit and licence of each file taken from Fedora are recorded. An upstream file is preferred where one exists.
- [ ] A test package `warren-test-service` has two versions covering US-003, US-005, US-006 and US-007: a unit, a user, a state directory, a config file and an `InitialContents` file.
- [ ] A test fails if a recipe adds a file from Fedora without an origin line.

### US-009: chrony from source
**Acceptance criteria:**
- [ ] A recipe builds chrony from the upstream tarball, pinned by sha256, with the stage-2 toolchain and no toolchain capsule in the chroot.
- [ ] Its upstream test suite runs in the build. Each failure or skip is explained, as in milestone 1.
- [ ] Its unit, `sysusers.d`, `tmpfiles.d`, `chrony.conf`, `chrony.keys`, sysconfig and logrotate files match Fedora's, or the difference is explained in the build notes. NetworkManager and dhclient hooks are left out, since Warren has neither.
- [ ] After installation, `/etc/chrony.keys` is `0640 root:chrony` although the package ships it as root-owned. The test also records what `conary verify` says about it, and that an update keeps the owner and mode.
- [ ] `/var/lib/chrony` and `/var/log/chrony` are `0750 chrony:chrony`.

### US-010: Boot proof
**Acceptance criteria:**
- [ ] A group on the test label contains group-bootstrap plus the handler package, the test package and chrony. Its image is separate from `work/image.raw`.
- [ ] The image boots under QEMU and Lima. `systemctl is-active` prints `active` for chronyd and the test service, and `systemctl --failed` lists nothing.
- [ ] chronyd runs as user `chrony`. `chronyc tracking` answers. Reaching a time server is not required.
- [ ] US-006 passes in this VM.
- [ ] `run-proof.sh --repo hosted --from root` still passes, and the version lists of all existing labels are the same before and after, except for the approved additions.

## 4. Functional requirements

- **FR-1:** Handlers live in one Warren package, separate from Conary, conary-policy and the recipes that use them.
- **FR-2:** Handlers run in the order sysusers, tmpfiles, units. Since Conary sorts by path, the file names fix the order, and all three implement the same update actions.
- **FR-3:** `build-source.sh` refuses a package with a `userinfo:` or `groupinfo:` requirement before it commits.
- **FR-4:** Every handler gives the same result when run twice, and works on a root already set up by a capsule.
- **FR-5:** Presets apply only when a unit is first installed. An update never changes whether a unit is enabled.
- **FR-6:** On a running system, an update that changes a service's unit file or its program restarts the service if it was running, at most once per Conary update job. A package can opt out.
- **FR-7:** On removal, units are stopped (running system only) and disabled. Users, groups and state directories stay, as with RPM, and the build notes say so.
- **FR-8:** In an offline root, handlers change only that root and never contact a running systemd.
- **FR-9:** A handler that fails exits non-zero and prints the file or unit concerned.
- **FR-10:** File names reach handlers on standard input, one per line, so that a long list cannot exceed the command line limit. Handlers quote every name and reject a path outside the directories they manage.
- **FR-11:** Work in progress is committed to the test label only. The handler package and chrony go to `localhost@warren:1` once, after their tests pass.

## 5. Non-goals

- Changing group-bootstrap, or replacing any capsule on the boot path (milestone 4).
- Building systemd, dbus, openssh, shadow-utils or util-linux from source (milestones 4 and 5).
- Go applications (milestone 3).
- User units (`/usr/lib/systemd/user`), udev rules, hwdb, sysctl, binfmt and journal catalogs. Fedora has triggers for these; none of the proof packages needs them.
- Conary's own `info-` user packages.
- Handlers for alternatives and `/etc/shells`. US-008's notes list the capsules that use them today (bash, netcat, p11-kit-trust) so that a later milestone can decide.
- Removing users or state directories when a package is removed.
- Changes to conary-policy.
- x86_64.

## 6. Technical considerations

- **Labels are permanent.** A package on a label cannot be taken back. Handler development runs in scratch repositories first, then on the test label.
- **Conary changes.** The aim is none. A change to how Conary calls handlers would affect all users of Conary, so it needs the user's approval (US-001).
- **Fedora's helper.** The systemd capsule has `/usr/lib/systemd/systemd-update-helper`, which marks units and restarts them together with `systemctl enqueue-marked`. The unit handler may use the same `systemctl` commands. It should not depend on the helper script, which is internal to Fedora's packaging.
- **Capsule triggers do not cover this.** Fedora's systemd has RPM file triggers for these directories, but they run only for RPM transactions. When a capsule and a source build are updated together, both may act, hence FR-4.
- **Offline tmpfiles.** Fedora's trigger skips `systemd-tmpfiles` when systemd is not running and leaves it to the next boot. Warren runs it at install, limited to the package's own files, so that the root is complete before boot.
- **chrony's libraries.** libcap, libseccomp, gnutls, nettle and libedit are runtime capsules on fc45 already. The build uses libcap (run as user chrony) and libseccomp (system call filter) only, see section 8.
- **chrony and time sync.** The chrony unit conflicts with `systemd-timesyncd`. Fedora's preset enables chronyd and disables timesyncd, so no preset change is expected.
- **Security.** Handlers run as root on input from packages. FR-10 limits what they accept. chrony keeps the sandbox settings of Fedora's unit.
- **Testing.** Most handler tests run in the devenv container on scratch roots, with a stub `systemctl` for the calls that must not happen. US-006 and US-010 need a VM.

## 7. Success metrics

- The test service and chrony are active in a booted VM, with no failed unit.
- Every row of the table in section 1 that a handler relies on has a test that fails when the behaviour changes.
- A new daemon needs only its recipe and standard files: chrony needs no handler written for it.
- group-bootstrap, its image and the existing labels are unchanged.

## 8. Open questions

Settled at import (user, 2026-12-23):
1. **Label writes approved**, commits only (never remove or markremove): create `localhost@warren:1-test` and commit the handler package, test service, chrony and test group to it. After the boot proof passes, commit the handler package and chrony to `localhost@warren:1`. Nothing else on `:1` changes.
2. **chrony build capsules approved** on `localhost@bootstrap:fc45-devel`: `libcap-devel`, `libseccomp-devel` and only what they strictly need. chrony is built without NTS (gnutls, nettle) and without command line editing in chronyc (libedit); the build notes say so. Any other package needs a new approval.

To settle during the work:
3. How a handler tells a first install from an update, and a binary-only change (US-001).
4. How a package opts out of the restart: a tag exception in the recipe, or a setting in the unit file.
