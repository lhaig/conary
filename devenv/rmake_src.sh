# Sourced by devenv/run (ROOT must be set).
# Resolves the rMake checkout and sets:
#   rmake_args  docker args: -v <checkout>:/rmake (read-write; empty when there is no checkout)
#   rmake_head  `git describe --always --dirty` of the checkout, or "absent"
# CONARY_RMAKE_SRC overrides the default $ROOT/../rmake; an explicit override that is
# missing or unsafe is an error (exit 2), a missing default is not.
rmake_args=()
rmake_head=absent
_rmake_explicit=0
if [ -n "${CONARY_RMAKE_SRC:-}" ]; then
    _rmake_explicit=1
    _rmake_src=$CONARY_RMAKE_SRC
else
    _rmake_src=$ROOT/../rmake
fi
case "$_rmake_src" in
    *[!A-Za-z0-9._/-]*)
        echo "devenv: unsafe rmake path (allowed: A-Za-z0-9._/-): $_rmake_src" >&2
        exit 2;;
esac
if [ -f "$_rmake_src/rmake/__init__.py" ]; then
    _rmake_src=$(cd "$_rmake_src" && pwd -P)
    case "$_rmake_src" in
        *[!A-Za-z0-9._/-]*)
            echo "devenv: unsafe rmake path (allowed: A-Za-z0-9._/-): $_rmake_src" >&2
            exit 2;;
    esac
    rmake_args=(-v "$_rmake_src":/rmake)
    rmake_head=$(git -C "$_rmake_src" describe --always --dirty 2>/dev/null || echo unknown)
elif [ "$_rmake_explicit" = 1 ]; then
    echo "devenv: CONARY_RMAKE_SRC has no rmake/ package: $_rmake_src" >&2
    exit 2
else
    echo "devenv: no rmake checkout at $_rmake_src; /rmake not mounted" >&2
fi
unset _rmake_src _rmake_explicit
