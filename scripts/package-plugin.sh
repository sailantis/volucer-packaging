#!/usr/bin/env bash
# Build the Volucer PHP plugin and assemble an installable package directory.
#
#   scripts/package-plugin.sh --src <plugin-checkout> --sdk <sdk-dir> --out <out-dir> \
#       --php-config /usr/bin/php8.5 --flavour zts|nts [--module <path>] [--host <path>] \
#       [--engine-link /usr/lib/libphp8.5.so] [--ini <name>] [--extension-dir <name>]
#
# The package directory is what a distribution package installs under
# /usr/lib/volucer/plugins/php-<version>-<flavour>/.
set -euo pipefail

SRC=""
SDK=${PHP_SDK_PATH:-}
OUT=""
PHP_CONFIG=""
FLAVOUR=""
MODULE=""
HOST=""
ENGINE_LINK=""
INI=""
EXT_DIR=""

usage() {
    echo "usage: $0 --src <dir> --sdk <dir> --out <dir> [--php-config <path>] --flavour zts|nts [--module <path>] [--host <path>] [--engine-link <path>] [--ini <file>] [--extension-dir <dir>]" >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case "$1" in
        --src) SRC=$2; shift 2 ;;
        --sdk) SDK=$2; shift 2 ;;
        --out) OUT=$2; shift 2 ;;
        --php-config) PHP_CONFIG=$2; shift 2 ;;
        --flavour) FLAVOUR=$2; shift 2 ;;
        --module) MODULE=$2; shift 2 ;;
        --host) HOST=$2; shift 2 ;;
        --engine-link) ENGINE_LINK=$2; shift 2 ;;
        --ini) INI=$2; shift 2 ;;
        --extension-dir) EXT_DIR=$2; shift 2 ;;
        -h|--help) usage ;;
        *) usage ;;
    esac
done

[ -n "$SRC" ] && [ -n "$SDK" ] && [ -n "$OUT" ] && [ -n "$FLAVOUR" ] || usage
case "$FLAVOUR" in zts|nts) ;; *) echo "flavour must be zts or nts" >&2; exit 2 ;; esac

if [ -z "$PHP_CONFIG" ]; then
    PHP_CONFIG=$(command -v "php-config${PHP_VERSION:-}" 2>/dev/null || command -v php-config || true)
fi
if [ -z "$ENGINE_LINK" ] && [ -n "$PHP_CONFIG" ] && [ -x "$PHP_CONFIG" ]; then
    # --engine-link makes the package example symlink libphp.so to this path. Only an absolute
    # path is a real engine location: Alpine's php-config prints the bare soname "libphp.so",
    # which would produce a self-referencing symlink. Leaving it empty makes the example copy
    # the SDK's engine into the package directory, so the package owns a real libphp.so.
    candidate=$("$PHP_CONFIG" --lib-embed 2>/dev/null || true)
    case "$candidate" in
        /*) ENGINE_LINK=$candidate ;;
    esac
fi

(
    cd "$SRC"
    # The module and the NTS host are built against the same SDK.
    PHP_SDK_PATH="$SDK" cargo build --release -p volucer-php-module --lib
    if [ "$FLAVOUR" = nts ]; then
        PHP_SDK_PATH="$SDK" cargo build --release -p volucer-php-ffi --features "host serve" --bin volucer-php-host
    fi

    args=("$OUT")
    [ -n "$MODULE" ] && args+=(--module "$MODULE")
    [ -n "$HOST" ] && args+=(--host "$HOST")
    [ -n "$ENGINE_LINK" ] && args+=(--engine-link "$ENGINE_LINK")
    [ -n "$INI" ] && args+=(--ini "$INI")
    [ -n "$EXT_DIR" ] && args+=(--extension-dir "$EXT_DIR")
    args+=(--threading "$FLAVOUR")
    PHP_SDK_PATH="$SDK" cargo run --release -p volucer-php-module --example package -- "${args[@]}"
)

# volucer-php-ffi's build.rs bakes the SDK directory into RUNPATH (`$ORIGIN` plus the build-time
# SDK path). The package ships libphp.so beside the module, so `$ORIGIN` is all the loader needs;
# the build path exists on no other machine, and rpmlint rejects the package for it.
if command -v patchelf >/dev/null 2>&1; then
    for f in "$OUT/volucer_php.so" "$OUT/volucer-php-host"; do
        if [ -f "$f" ] && [ ! -L "$f" ]; then
            patchelf --set-rpath '$ORIGIN' "$f"
        fi
    done
else
    echo "package-plugin.sh: patchelf not found, RUNPATH left as built" >&2
fi

# patchelf changes the binaries after `package` wrote SUMS, and distribution builds strip them
# even later (dh_strip, rpm's brp-strip). Strip here, where it is idempotent, and rewrite SUMS
# over the final bytes, so `volucer plugin verify` accepts the installed package. libphp.so is
# the engine copy `package` makes when --engine-link is not absolute; it is a real ELF file in
# the package directory too and would otherwise be stripped after SUMS was written.
for f in "$OUT/volucer_php.so" "$OUT/volucer-php-host" "$OUT/libphp.so"; do
    if [ -f "$f" ] && [ ! -L "$f" ] && command -v strip >/dev/null 2>&1; then
        strip "$f"
    fi
done

(
    cd "$OUT"
    for f in *; do
        [ "$f" = SUMS ] && continue
        [ -e "$f" ] || continue
        printf '%s  %s\n' "$(sha256sum "$f" | cut -d' ' -f1)" "$f"
    done | LC_ALL=C sort -k2 > SUMS
)

echo "plugin package at $OUT"
