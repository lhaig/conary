#!/bin/bash
# End-to-end packaging smoke test, outside the conary_test harness.
#
# Starts Conary's standalone repository server on a scratch SQLite repository,
# cooks a small app from a recipe into a changeset, commits it, installs it
# into a scratch root (from the changeset file, then again from the
# repository), queries, verifies, runs and erases it, using the real
# server.py, cvc and conary commands from this checkout.
#
# Usage (host):  devenv/run bash devenv/pkg_smoke.sh </dev/null
# Prints one line per step and stops at the first failing step, showing the
# tail of that step's output. Exit status 0 means every step passed.
set -uo pipefail

SRC=${SRC:-/src}
WORK=$(mktemp -d /tmp/pkg-smoke.XXXXXX)
ROOT=$WORK/root
export PYTHONPATH=$SRC${PYTHONPATH:+:$PYTHONPATH}
export HOME=$WORK/home
mkdir -p "$HOME" "$ROOT" "$WORK/buildroot" "$WORK/tmp" "$WORK/builds" \
         "$WORK/cache" "$WORK/baseclasses" "$WORK/repo/contents"

CVC="python3 $SRC/commands/cvc"
CONARY="python3 $SRC/commands/conary"
SERVER="python3 $SRC/conary/server/server.py"
POLICY=${CONARY_POLICY_PATH:-/usr/lib/conary/policy}
PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
LABEL=localhost@smoke:1

# The checkout's config, copied as 'make install' puts it under /etc/conary.
for d in arch use components site; do
    mkdir -p "$WORK/etc/$d"
    find "$SRC/config/$d" -maxdepth 1 -type f ! -name Makefile \
        -exec cp {} "$WORK/etc/$d/" ';'
done

cat > "$WORK/serverrc" <<EOF
port              $PORT
serverName        localhost
repositoryDB      sqlite $WORK/repo/sqldb
contentsDir       $WORK/repo/contents
tmpDir            $WORK/tmp
EOF

cat > "$HOME/.conaryrc" <<EOF
# cvc cook reads the installed-system database under root; a scratch one here
root              $WORK/buildroot
buildLabel        $LABEL
installLabelPath  $LABEL
name              Smoke Test
contact           smoke@example.invalid
repositoryMap     localhost http://127.0.0.1:$PORT/conary/
user              localhost smoke smokepw
tmpDir            $WORK/tmp
buildPath         $WORK/builds
lookaside         $WORK/cache
baseClassDir      $WORK/baseclasses
policyDirs        $POLICY
# the policy files come from the conary-policy checkout, not an installed
# trove, as in the conary_test harness
enforceManagedPolicy False
archDirs          $WORK/etc/arch
useDirs           $WORK/etc/use
componentDirs     $WORK/etc/components
siteConfigPath    $WORK/etc/site
defaultMacros     $SRC/config/macros
EOF

cat > "$WORK/hello.recipe" <<'EOF'
class Hello(PackageRecipe):
    name = 'hello'
    version = '1.0'

    clearBuildReqs()

    def setup(r):
        r.Create('hello.c', contents='#include <stdio.h>\n'
                 'int main(void) { puts("hello from conary"); return 0; }\n')
        r.Run('gcc -o hello hello.c')
        r.Install('hello', '%(bindir)s/hello', mode=0o755)
        r.Create('%(sysconfdir)s/hello.conf', contents='greeting = hi\n')
        r.Create('%(thisdocdir)s/README', contents='hello docs\n')
EOF

# The scratch root starts empty, but hello's binary requires the C library
# sonames.  A trove packaging the container's own libc.so.6 and program
# interpreter provides them, so the installs below resolve dependencies
# for real instead of running with --no-deps.
LIBC=$(readlink -f "$(gcc -print-file-name=libc.so.6)")
INTERP=$(readelf -l /bin/sh | sed -n 's/.*interpreter: \(.*\)]$/\1/p')
cat > "$WORK/hostlibc.recipe" <<EOF
class HostLibc(PackageRecipe):
    name = 'hostlibc'
    version = '1.0'

    clearBuildReqs()

    def setup(r):
        r.Run('mkdir -p %(destdir)s$(dirname "$LIBC") %(destdir)s$(dirname "$INTERP")'
              ' && cp -p $LIBC %(destdir)s$LIBC && cp -p $INTERP %(destdir)s$INTERP')
        # binaries using GNU/Linux ELF extensions require the loader with the
        # Linux flag, which a glibc recipe declares by hand (as in
        # packagepolicytest testLinuxAbiProvides)
        # (matched by name: FixupMultilibPaths may move it to /lib64)
        r.Provides('soname: $(basename "$INTERP")(Linux)', '.*/$(basename "$INTERP")')
EOF

SERVER_PID=
cleanup() {
    [ -n "$SERVER_PID" ] && kill "$SERVER_PID" 2>/dev/null && wait "$SERVER_PID" 2>/dev/null
}
trap cleanup EXIT

LOG=$WORK/step.log
fail() {
    echo "FAIL  $1"
    echo "----- last 40 lines of output -----"
    tail -40 "$LOG"
    if [ -s "$WORK/server.log" ]; then
        echo "----- last 20 lines of server log -----"
        tail -20 "$WORK/server.log"
    fi
    echo "----- work dir: $WORK (inside the container) -----"
    exit 1
}
step() {
    local name=$1; shift
    if (cd "$WORK" && "$@") >"$LOG" 2>&1; then echo "PASS  $name"; else fail "$name"; fi
}
check() {
    local name=$1; shift
    if (cd "$WORK" && eval "$*") >"$LOG" 2>&1; then echo "PASS  $name"; else fail "$name"; fi
}

step  "server: add user"           sh -c "echo smokepw | $SERVER --config-file '$WORK/serverrc' --add-user smoke --admin"
$SERVER --config-file "$WORK/serverrc" >"$WORK/server.log" 2>&1 &
SERVER_PID=$!
check "server: answers"            "for i in \$(seq 50); do python3 -c 'import socket; socket.create_connection((\"127.0.0.1\", $PORT), 1)' 2>/dev/null && exit 0; kill -0 $SERVER_PID || exit 1; sleep 0.2; done; exit 1"

step  "cook recipe to changeset"   $CVC cook hello.recipe
check "changeset file exists"      'ls hello-1.0*.ccs'
CCS=$(cd "$WORK" && ls hello-1.0*.ccs | head -1)
check "hello requires libc soname" "$CONARY showcs '$WORK/$CCS' --deps | grep -q 'soname: ELF64/libc.so.6'"

step  "cook host libc trove"       $CVC cook hostlibc.recipe
LIBCCS=$(cd "$WORK" && ls hostlibc-1.0*.ccs | head -1)
step  "install host libc trove"    $CONARY update "$WORK/$LIBCCS" --root "$ROOT"
check "libc provides sonames"      "$CONARY q hostlibc --root '$ROOT' --deps | grep -q 'soname: ELF64/libc.so.6'"
step  "install from changeset"     $CONARY update "$WORK/$CCS" --root "$ROOT"
check "binary installed"           "test -x '$ROOT/usr/bin/hello'"
check "binary runs"                "'$ROOT/usr/bin/hello' | grep -qx 'hello from conary'"
check "config file installed"      "grep -qx 'greeting = hi' '$ROOT/etc/hello.conf'"
check "query lists hello"          "$CONARY q --root '$ROOT' | grep -q '^hello'"
step  "verify installed trove"     $CONARY verify hello --root "$ROOT"
step  "erase trove"                $CONARY erase hello --root "$ROOT"
check "binary removed"             "test ! -e '$ROOT/usr/bin/hello'"
check "query empty after erase"    "! $CONARY q --root '$ROOT' | grep -q '^hello'"

# A recipe cooked from a file gets a local@local version and cannot be
# committed; the repository workflow is newpkg, commit the source, cook it.
step  "cvc newpkg"                 $CVC newpkg hello
step  "add recipe to checkout"     sh -c "cp '$WORK/hello.recipe' '$WORK/hello/' && cd '$WORK/hello' && $CVC add hello.recipe"
step  "commit source to repo"      sh -c "cd '$WORK/hello' && $CVC commit -m 'smoke test'"
step  "cook from repository"       $CVC cook hello
check "repository lists hello"     "$CONARY rq hello | grep -q '^hello'"
step  "install from repository"    $CONARY update hello --root "$ROOT"
check "binary runs (from repo)"    "'$ROOT/usr/bin/hello' | grep -qx 'hello from conary'"
step  "erase (from repo)"          $CONARY erase hello --root "$ROOT"

echo "ALL STEPS PASSED"
rm -rf "$WORK"
