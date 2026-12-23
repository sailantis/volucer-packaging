#!/usr/bin/env bash
# Stage a UnixDevel PHP SDK from a distribution's php-config.
#
#   scripts/assemble-distro-sdk.sh --php-config php-config8.5 --dest /tmp/sdk-8.5
#
# volucer-php-sdk::inspect expects:
#
#   <dest>/include/{main,Zend,TSRM,sapi,ext}
#   <dest>/lib/libphp.{a,so,dylib}
#
# Debian/Ubuntu ship headers under /usr/include/php/<api>/ and the embed library as
# /usr/lib/libphp8.5.so, so the plugin's build cannot point at the system tree directly. This
# script asks the target's own php-config for the directories and copies/symlinks them into that
# layout. It does not modify the system or rebuild PHP.
set -euo pipefail

PHP_CONFIG=${PHP_CONFIG:-php-config}
DEST=${1:-}
ENGINE_NAME=${ENGINE_NAME:-libphp.so}

usage() {
    echo "usage: $0 [--php-config <path>] [--dest <dir>] [--engine-name <name>]" >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case "$1" in
        --php-config) PHP_CONFIG=$2; shift 2 ;;
        --dest) DEST=$2; shift 2 ;;
        --engine-name) ENGINE_NAME=$2; shift 2 ;;
        -h|--help) usage ;;
        *) [ -z "$DEST" ] && DEST=$1 && shift || usage ;;
    esac
done

[ -n "$DEST" ] || usage
command -v "$PHP_CONFIG" >/dev/null || { echo "php-config not found: $PHP_CONFIG" >&2; exit 1; }

include_dir=$("$PHP_CONFIG" --include-dir)
lib_dir=$("$PHP_CONFIG" --lib-dir)
embed=$("$PHP_CONFIG" --lib-embed 2>/dev/null || true)

if [ ! -f "$include_dir/main/php.h" ]; then
    echo "no PHP headers at $include_dir/main/php.h" >&2
    exit 1
fi

rm -rf "$DEST"
mkdir -p "$DEST/include" "$DEST/lib"
cp -a "$include_dir/." "$DEST/include/"

engine=""
if [ -n "$embed" ] && [ -e "$embed" ]; then
    engine=$embed
else
    major_minor=$("$PHP_CONFIG" --version 2>/dev/null | cut -d. -f1-2 | tr -d . || true)
    api=$("$PHP_CONFIG" --phpapi 2>/dev/null || true)
    zts_suffix=
    case "$api" in *-zts) zts_suffix=-zts ;; esac
    for candidate in libphp.so libphp.a "libphp${major_minor}${zts_suffix}.so" \
                     "libphp${major_minor}.so" libphp.so.1; do
        if [ -e "$lib_dir/$candidate" ]; then
            engine=$lib_dir/$candidate
            break
        fi
    done
fi

if [ -z "$engine" ] || [ ! -e "$engine" ]; then
    echo "no embed library found (php-config --lib-embed='${embed:-}', looked in $lib_dir)" >&2
    echo "install the PHP embed development package for this branch" >&2
    exit 1
fi

# The module links `-lphp` and is loaded with an rpath of `$ORIGIN`, so the SDK copy must be named
# libphp.so/.a/.dylib even when the distribution names it libphp8.5.so.
case "$engine" in
    *.a) ln -sf "$engine" "$DEST/lib/libphp.a" ;;
    *.dylib) ln -sf "$engine" "$DEST/lib/libphp.dylib" ;;
    *) ln -sf "$engine" "$DEST/lib/$ENGINE_NAME" ;;
esac

# ext/ headers are not always installed with the main header tree; the shim needs
# ext/standard/dl.h for dl().
if [ ! -f "$DEST/include/ext/standard/dl.h" ]; then
    for candidate in "$include_dir/.." "$include_dir/../.."; do
        if [ -f "$candidate/ext/standard/dl.h" ]; then
            mkdir -p "$DEST/include/ext"
            cp -a "$candidate/ext/." "$DEST/include/ext/"
            break
        fi
    done
fi

if [ ! -f "$DEST/include/ext/standard/dl.h" ]; then
    echo "ext/standard/dl.h is missing from $DEST/include; the shim cannot expose dl()" >&2
    exit 1
fi

echo "staged SDK at $DEST"
echo "  include  $include_dir"
echo "  engine   $engine"
