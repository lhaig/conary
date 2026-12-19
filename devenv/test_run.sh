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

# run-rmake: --cap-add SYS_ADMIN and nothing else. docker is stubbed, so this
# pins plain run's arguments exactly.
mkdir -p "$TMP/bin" "$TMP/stubsrc/distro" "$TMP/stubsrc/rmake/rmake" "$TMP/stubsrc/policy/policy"
touch "$TMP/stubsrc/rmake/rmake/__init__.py"
cat >"$TMP/bin/docker" <<'STUB'
#!/bin/sh
case "$1" in
    image|volume) exit 0;;
    run) shift; printf '%s\n' "$@";;
esac
STUB
chmod +x "$TMP/bin/docker"
stub_args() {
    local script=$1
    shift
    env -u DEVENV_ROOT -u DEVENV_PLATFORM -u DEVENV_NETWORK -u DEVENV_NAME PATH="$TMP/bin:$PATH" \
        CONARY_DISTRO_SRC="$TMP/stubsrc/distro" CONARY_RMAKE_SRC="$TMP/stubsrc/rmake" \
        CONARY_POLICY_SRC="$TMP/stubsrc/policy" ${STUB_ENV:-} "$script" "$@" </dev/null
}
stub_expected() {
    local tag extra=${2:-}
    tag="conary-devenv:$(shasum -a 256 "$ROOT/devenv/Dockerfile" | cut -c1-12)-u$(id -u)-g$(id -g)"
    printf '%s\n' --rm -i -v "$ROOT:/src" -v conary-distro-build:/build -w /src
    if [ "${1:-}" = rmake ]; then printf '%s\n' --cap-add SYS_ADMIN; fi
    printf '%s\n' -v "$(cd "$TMP/stubsrc/policy" && pwd -P):/policy:ro" \
        -e CONARY_POLICY_PATH=/policy/policy \
        -v "$(cd "$TMP/stubsrc/distro" && pwd -P):/distro" \
        -v "$(cd "$TMP/stubsrc/rmake" && pwd -P):/rmake"
    # shellcheck disable=SC2086
    [ -z "$extra" ] || printf '%s\n' $extra
    printf '%s\n' --user "$(id -u):$(id -g)" -e HOME=/tmp "$tag" true
}
plain_args_exact() { [ "$(stub_args "$RUN" true)" = "$(stub_expected)" ]; }
rmake_args_exact() { [ "$(stub_args "$ROOT/devenv/run-rmake" true)" = "$(stub_expected rmake)" ]; }
plain_no_cap() {
    local out
    out=$(stub_args "$RUN" --root true)
    # --root really took the root path: no --user argument.
    [ -n "$out" ] && ! printf '%s\n' "$out" | grep -e --cap-add -e --user >/dev/null
}
check "run args are exactly as expected" plain_args_exact
check "run-rmake adds only --cap-add SYS_ADMIN" rmake_args_exact
check "run never adds --cap-add, even with --root" plain_no_cap
# DEVENV_NETWORK / DEVENV_NAME: optional, validated, a no-op when unset or empty.
plain_network() { [ "$(STUB_ENV=DEVENV_NETWORK=n1 stub_args "$RUN" true)" = "$(stub_expected '' '--network n1')" ]; }
rmake_network() { [ "$(STUB_ENV=DEVENV_NETWORK=n1 stub_args "$ROOT/devenv/run-rmake" true)" = "$(stub_expected rmake '--network n1')" ]; }
plain_name() { [ "$(STUB_ENV=DEVENV_NAME=c1 stub_args "$RUN" true)" = "$(stub_expected '' '--name c1')" ]; }
rmake_both() {
    [ "$(STUB_ENV="DEVENV_NETWORK=n1 DEVENV_NAME=c1.x-y_z" stub_args "$ROOT/devenv/run-rmake" true)" = \
      "$(stub_expected rmake '--network n1 --name c1.x-y_z')" ]
}
empty_unchanged() {
    [ "$(STUB_ENV="DEVENV_NETWORK= DEVENV_NAME=" stub_args "$RUN" true)" = "$(stub_expected)" ]
}
check "DEVENV_NETWORK adds only --network (run)" plain_network
check "DEVENV_NETWORK adds only --network (run-rmake)" rmake_network
check "DEVENV_NAME adds only --name" plain_name
check "DEVENV_NETWORK and DEVENV_NAME together" rmake_both
check "empty DEVENV_NETWORK and DEVENV_NAME leave the arguments unchanged" empty_unchanged
# a bad value exits 2 and reaches docker with nothing
bad_value() {
    local var=$1 val=$2 rc=0 out
    out=$(env "$var=$val" PATH="$TMP/bin:$PATH" CONARY_DISTRO_SRC="$TMP/stubsrc/distro" \
        CONARY_RMAKE_SRC="$TMP/stubsrc/rmake" CONARY_POLICY_SRC="$TMP/stubsrc/policy" \
        "$RUN" true </dev/null 2>&1) || rc=$?
    [ "$rc" = 2 ] && [ -z "$(printf '%s' "$out" | grep -v '^devenv: unsafe')" ]
}
for var in DEVENV_NETWORK DEVENV_NAME; do
    for val in 'a;b' '--privileged' 'a b' 'x/y' '-x' '.x' '_x' 'a$b'; do
        check "$var='$val' exits 2" bad_value "$var" "$val"
    done
done
RMAKE_RUN="$ROOT/devenv/run-rmake"
sys_admin_set() {
    local hex
    hex=$("$@" sh -c "grep CapEff /proc/self/status" | tr -d '\r' | awk '{print $2}')
    [ $(( 0x$hex >> 21 & 1 )) = 1 ]
}
check "run-rmake --root has CAP_SYS_ADMIN" sys_admin_set "$RMAKE_RUN" --root
no_sys_admin() { ! sys_admin_set "$RUN" --root; }
check "run --root has no CAP_SYS_ADMIN" no_sys_admin

if [ "$FAILS" -gt 0 ]; then
    echo "$FAILS case(s) failed"
    exit 1
fi
echo "ALL CASES PASSED"
