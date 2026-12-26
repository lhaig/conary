# Conary dev container

Conary is Linux-only. All building and testing runs in a Fedora 45 container
with this checkout bind-mounted at `/src` (also the working directory).

    devenv/run <command> [args...]    # e.g. devenv/run make -C conary/lib/ext
    devenv/run                        # interactive bash
    devenv/run devenv/check.sh        # verify the toolchain

- The image `conary-devenv:<hash>-u<uid>-g<gid>` is built on first use and rebuilt
  whenever `devenv/Dockerfile` changes (the hash is of the Dockerfile). The build
  context is `devenv/` only. `devenv/run` passes your uid and gid as the build args
  `DEV_UID` and `DEV_GID`, and the image gives them a passwd and group entry, so
  `getpwuid`/`getgrgid` work for the user the tests run as.
- A TTY is allocated only when stdin is a terminal, so `devenv/run` works in
  pipes and scripts.
- The image provides Fedora's python3 (3.15, meets the >= 3.12 floor),
  python3.11 (only for lib2to3), gcc, glibc-static (test recipes link
  with -static), openssl, squid, cmake, lzop, breezy (bzr), desktop-file-utils,
  python3-setuptools, make, git, Cython 3, pytest, pyflakes and
  openssl/zlib/sqlite/libelf headers. The container's python3 carries the file
  capability cap_sys_chroot=ep so the RPM capsule tests can chroot as the
  non-root test user (conary_test.requireChroot).
- Non-root by default: `devenv/run` always passes `--user $(id -u):$(id -g)` and
  `HOME=/tmp`, on macOS as well as Linux, so files written to the bind mount belong to
  you and permission tests (for example in `py3tests/test_util_rmtree.py`) run instead of
  skipping as root. Set `DEVENV_ROOT=1` to run as root, for example to record which tests
  need root.
- Platform: `DEVENV_PLATFORM=linux/amd64 devenv/run <command>` runs the x86_64 image
  (emulated on Apple silicon). It passes `--platform` to `docker build` and `docker run`
  and uses the tag `conary-devenv:<hash>-u<uid>-g<gid>-amd64`; without it the tag has no
  platform suffix (native). `devenv/conary_test_baseline.sh` passes the variable
  through and records platform, `uname -m`, uid and git HEAD in `<outdir>/env.txt`.
  The repo is shared by both images: run `make -C conary/lib clean`, `make -C conary/lib/ext clean` and `make -C conary_test clean` before building for
  the other platform, because the compiled extensions are architecture specific.
- conary-policy: cooks need the pluggable policy modules (normally installed in
  `/usr/lib/conary/policy`, which the container lacks). `devenv/run` mounts the
  checkout read-only at `/policy` and sets `CONARY_POLICY_PATH=/policy/policy`, the
  flat layout upstream's `make install` produces. `devenv/policy_src.sh` (sourced by
  `devenv/run` and `devenv/conary_test_baseline.sh`) resolves it:
  - default `$ROOT/../conary-policy`; override with `CONARY_POLICY_SRC=<dir>`
    (the dir must contain `policy/`);
  - paths with characters outside `A-Za-z0-9._/-` are rejected with exit 2 (`:` and
    `,` would break docker's `-v` syntax);
  - an explicit `CONARY_POLICY_SRC` that is unsafe or lacks `policy/` is an error
    (exit 2); a missing default prints one line on stderr and the container runs
    without `CONARY_POLICY_PATH`;
  - `devenv/conary_test_baseline.sh` records `conary-policy:` (`git describe
    --always --dirty`, or `absent`) and `CONARY_POLICY_PATH:` in `<outdir>/env.txt`.
  Manual check: `devenv/run sh -c 'echo $CONARY_POLICY_PATH; ls /policy/policy'`.
  `py3tests/test_devenv_policy_src.py` tests the helper through bash and
  `py3tests/test_conary_policy_load.py` loads every policy module (it fails, not
  skips, when `CONARY_POLICY_PATH` is unset).
- rMake: `devenv/run` mounts the rMake checkout read-write at `/rmake` (builds write
  `.so` files and `bin/` into it; all are gitignored). `devenv/rmake_src.sh` resolves it:
  - default `$ROOT/../rmake`; override with `CONARY_RMAKE_SRC=<dir>` (the dir must
    contain `rmake/__init__.py`);
  - paths with characters outside `A-Za-z0-9._/-` are rejected with exit 2, before and
    after `pwd -P`;
  - an explicit override that is missing or unsafe is an error (exit 2); a missing
    default prints one line on stderr and `/rmake` is not mounted.
  Use `devenv/run env PYTHONPATH=/src:/rmake sh -c 'cd /rmake && make'`.
  `py3tests/test_devenv_rmake_src.py` tests the helper through bash.
- warren: `devenv/run` mounts the warren checkout (https://github.com/warrenlinux/warren) read-write at `/distro`
  (its `work/` directory holds generated RPMs, repo and logs):
  - default `$ROOT/../warren`; override with `CONARY_DISTRO_SRC=<dir>`;
  - a missing default is silently not mounted; an explicit `CONARY_DISTRO_SRC` that
    is not a directory, or any path with characters outside `A-Za-z0-9._/-`, exits 2.
- `devenv/run --root <command>` runs as root, the same as `DEVENV_ROOT=1`. It is only
  recognised as the first argument (`devenv/run foo --root` passes it to `foo`); the
  default stays the host uid.
- `DEVENV_NETWORK=<net>` and `DEVENV_NAME=<name>` (both optional, unset or empty changes
  nothing) add `--network <net>` and `--name <name>` to `docker run`, so two containers can
  reach each other by name on a user-defined network (the rMake multi-host proof,
  `rmake_test/e2e/multihost.sh`). A value outside `A-Za-z0-9_.-`, or one that does not
  start with a letter or digit, exits 2 before any docker call.
- `/build`: the named Docker volume `conary-distro-build`, created on first use,
  holds the installed root and image. It is ext4 inside the Docker VM, so unlike
  `/src` it is case-sensitive. A root one-shot container chowns it to the invoking
  uid:gid when it is created (if that fails the volume is removed again), so the
  default user can write to it; files made in `--root` mode stay root-owned.
  Reset it with `docker volume rm conary-distro-build`.
- `devenv/test_run.sh` is a host-side script that checks `/distro`, `--root`, `/build`
  and the image tools (PASS/FAIL per case, non-zero exit on failure).
- The image also has dosfstools, mtools, e2fsprogs, util-linux, dracut and
  dnf5-plugins (for building a boot image), plus cpio, rpm-build, patch, unzip, lzma (xz-lzma-compat) and `python`
  (python-unversioned-command), which conary_test uses.
- Add packages to the Dockerfile, not ad hoc; keep this directory outside
  `scripts/` so 2to3 does not touch it.

## rMake chroot builds (`devenv/run-rmake`)

`devenv/run-rmake` is a symlink to `run`. It adds `--cap-add SYS_ADMIN` and nothing
else (never `--privileged`); plain `devenv/run` keeps its arguments, which
`devenv/test_run.sh` checks with a stubbed `docker`. Use `devenv/run-rmake --root ...`;
`rmake/py3tests/test_chroot_helper.py` skips with a CAP_SYS_ADMIN message without it.

What rMake's `commands/chroothelper` needs:

- Namespaces (`USE_NAMESPACES=1`): `clone()` with `CLONE_NEWNS|CLONE_NEWIPC|CLONE_NEWPID|CLONE_NEWUTS`,
  plus `CLONE_NEWNET` only with `--net-namespace`.
- Mounts before the clone: the chroot is bind-mounted onto itself, marked `MS_PRIVATE`
  and bind-mounted again; both are unmounted in the parent after the clone.
- Mounts in the child namespace: `proc` on `<root>/proc`, `devpts` on `<root>/dev/pts`
  (`mode=620,gid=5`), `tmpfs` on `<root>/dev/shm`, `tmpfs` on `<root>/tmp` only with
  `--tmpfs`, and any `--extra-mount "from to type data"` (data `bind` means `MS_BIND`).
- Device nodes (mknod as uid 0): null, full, zero, urandom, random, tty, console, ptmx.
  Symlinks `/dev/fd`, `/dev/stdin`, `/dev/stdout`, `/dev/stderr` are made as the rmake user.
- Identity: `prctl(PR_SET_KEEPCAPS)`, then setgroups/setgid/setuid to `rmake`, keeping
  `cap_sys_chroot`, `cap_setuid` and `cap_setgid`; then `chroot()`, `/root/tagscripts`
  via `/bin/sh -l` (unless `--no-tag-scripts`), a switch to `rmake-chroot` (unless
  `--no-chroot-user`), and an exec of the interpreter named in the shebang of the
  chroot's `/usr/bin/conary` running `rootserver.py`.
- `--chroot-caps` uses `cap_set_file` (CAP_SETFCAP). `--clean` / `--unmount` chroot in,
  kill processes (CAP_KILL), unmount and unlink.
- Permission checks: users `rmake` and `rmake-chroot` must exist (the image has none;
  the test creates them, only as root with CAP_SYS_ADMIN inside the container), the
  caller is root or rmake, the chroot is owned by `rmake:rmake`, and its parent is
  `rmake:rmake` with mode exactly 0700.
- Capabilities: CAP_SYS_ADMIN (mount, umount, namespace clone; it also unlocks those
  syscalls in Docker's default seccomp profile) is the only one Docker does not grant
  by default. CAP_MKNOD, CAP_SYS_CHROOT, CAP_SETUID, CAP_SETGID, CAP_SETFCAP, CAP_KILL,
  CAP_DAC_OVERRIDE and CAP_FOWNER are already in Docker's default set.
