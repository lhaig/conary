#!/bin/bash
# Host-side checks for devenv/run (/distro mount, --root, /build volume, image tools).
# Usage: devenv/test_run.sh   (needs docker; the first run may rebuild the image)
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
RUN="$ROOT/devenv/run"
mkdir -p "$ROOT/tmp"
TMP=$(mktemp -d "$ROOT/tmp/test_run.XXXXXX")
trap 'rm -rf "$TMP"' EXIT
FAILS=0

check() {
    local name=$1
    shift
    if "$@" </dev/null >"$TMP/out" 2>&1; then
        echo "PASS $name"
    else
        echo "FAIL $name"
        sed 's/^/    /' "$TMP/out"
        FAILS=$((FAILS + 1))
    fi
}

# Run "$@" and succeed when its stdout (trimmed) equals $1.
out_is() {
    local want=$1 got
    shift
    got=$("$@" </dev/null | tr -d '\r')
    [ "$got" = "$want" ]
}

# Run "$@" and succeed when it exits with status $1.
exits() {
    local want=$1 rc=0
    shift
    "$@" </dev/null >/dev/null 2>&1 || rc=$?
    [ "$rc" = "$want" ]
}

mkdir -p "$TMP/distro"
touch "$TMP/distro/marker-file"

# /distro
distro_lists() { CONARY_DISTRO_SRC="$TMP/distro" "$RUN" ls /distro | grep -x marker-file >/dev/null; }
distro_rw() { CONARY_DISTRO_SRC="$TMP/distro" "$RUN" sh -c 'touch /distro/w && rm /distro/w'; }
check "distro mount lists top level" distro_lists
check "distro mount is read-write" distro_rw

# Default absent: a copied devenv tree with no sibling warren.
mkdir -p "$TMP/repo/devenv"
cp "$ROOT/devenv/run" "$ROOT/devenv/policy_src.sh" "$ROOT/devenv/rmake_src.sh" "$ROOT/devenv/Dockerfile" "$TMP/repo/devenv/"
distro_absent() { env -u CONARY_DISTRO_SRC "$TMP/repo/devenv/run" sh -c 'test ! -e /distro'; }
check "distro absent by default, run still works" distro_absent
distro_missing_explicit() { exits 2 env CONARY_DISTRO_SRC="$TMP/nope" "$RUN" true; }
distro_unsafe() { exits 2 env CONARY_DISTRO_SRC="$TMP/a:b" "$RUN" true; }
check "explicit missing CONARY_DISTRO_SRC exits 2" distro_missing_explicit
# The directory exists, so only the unsafe-character check can reject it.
mkdir -p "$TMP/a:b"
check "unsafe CONARY_DISTRO_SRC exits 2" distro_unsafe

# /rmake
mkdir -p "$TMP/rmake/rmake"
touch "$TMP/rmake/rmake/__init__.py" "$TMP/rmake/marker-file"
rmake_lists() { CONARY_RMAKE_SRC="$TMP/rmake" "$RUN" ls /rmake | grep -x marker-file >/dev/null; }
rmake_rw() { CONARY_RMAKE_SRC="$TMP/rmake" "$RUN" sh -c 'touch /rmake/w && rm /rmake/w'; }
rmake_missing_explicit() { exits 2 env CONARY_RMAKE_SRC="$TMP/nope" "$RUN" true; }
rmake_unsafe() { exits 2 env CONARY_RMAKE_SRC="$TMP/r:b" "$RUN" true; }
check "rmake mount lists top level" rmake_lists
check "rmake mount is read-write" rmake_rw
check "explicit missing CONARY_RMAKE_SRC exits 2" rmake_missing_explicit
mkdir -p "$TMP/r:b/rmake"
touch "$TMP/r:b/rmake/__init__.py"
check "unsafe CONARY_RMAKE_SRC exits 2" rmake_unsafe

# --root
check "--root runs as uid 0" out_is 0 "$RUN" --root id -u
check "default runs as host uid" out_is "$(id -u)" "$RUN" id -u
check "DEVENV_ROOT=1 still runs as uid 0" out_is 0 env DEVENV_ROOT=1 "$RUN" id -u
root_bash() { echo 'id -u' | "$RUN" --root | tr -d '\r' | grep -x 0 >/dev/null; }
check "--root with no command is root bash" root_bash
# Only the first argument is consumed.
root_passthrough() { out_is "--root" "$RUN" echo --root; }
check "--root after the command is passed through" root_passthrough

# /build volume
build_user() { "$RUN" sh -c 'stat -f -c %T /build; touch /build/x && rm /build/x'; }
build_case() {
    "$RUN" sh -c 'cd /build && rm -f caseA casea && touch caseA casea \
        && n=$(ls | grep -ci "^casea$") && rm -f caseA casea && test "$n" = 2'
}
build_root() { "$RUN" --root sh -c 'touch /build/xr && rm /build/xr'; }
check "/build writable as default user" build_user
check "/build is case-sensitive" build_case
check "/build writable as root" build_root

# Image tools
tools() { "$RUN" sh -c 'command -v mkfs.vfat mcopy mkfs.ext4 sfdisk dracut'; }
dnf_dl() { "$RUN" dnf download --help; }
check "mkfs.vfat mcopy mkfs.ext4 sfdisk dracut present" tools
check "dnf download --help works" dnf_dl

if [ "$FAILS" -gt 0 ]; then
    echo "$FAILS case(s) failed"
    exit 1
fi
echo "ALL CASES PASSED"
