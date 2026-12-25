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

prefix=$("$PHP_CONFIG" --prefix 2>/dev/null || echo /usr)
include_dir=$("$PHP_CONFIG" --include-dir)
# php-config 8.3 (Sury's 8.3 packaging) has no --lib-dir or --lib-embed: it prints its usage text
# and exits 1, and under `set -e` the command substitution aborts before anything is staged. Read
# the values into plain variables and drop anything that is not a path.
php_config_query() {
    local out
    out=$("$PHP_CONFIG" "$1" 2>/dev/null) || return 0
    case "$out" in
        /*) printf '%s' "$out" ;;
    esac
}
lib_dir=$(php_config_query --lib-dir)
[ -n "$lib_dir" ] || lib_dir="$prefix/lib"
embed=$(php_config_query --lib-embed)

# Debian's php-config ships --lib-dir unexpanded ("${prefix}/lib/php") and an empty --lib-embed
# (php_embed_type is never set there); the embed package installs the engine as
# /usr/lib/libphp<major>.<minor>[-zts].so, so ${prefix} is expanded here and the prefix libdirs
# are searched as well.
case "$lib_dir" in
    *'${prefix}'*) lib_dir=$(printf '%s' "$lib_dir" | sed "s|\${prefix}|${prefix}|g") ;;
esac

if [ ! -f "$include_dir/main/php.h" ]; then
    echo "no PHP headers at $include_dir/main/php.h" >&2
    exit 1
fi

rm -rf "$DEST"
mkdir -p "$DEST/include" "$DEST/lib"
cp -a "$include_dir/." "$DEST/include/"

# The shim includes sapi/embed/php_embed.h. Debian's php*-dev installs it (every SAPI shares one
# tree); RPM's php*-devel does since the php package copies it from the embed SAPI explicitly.
if [ ! -f "$DEST/include/sapi/embed/php_embed.h" ]; then
    echo "sapi/embed/php_embed.h is missing from $include_dir; install the PHP devel/embed package for this branch" >&2
    exit 1
fi

major_minor=$("$PHP_CONFIG" --version 2>/dev/null | cut -d. -f1-2 || true)
api=$("$PHP_CONFIG" --phpapi 2>/dev/null || true)
zts_suffix=
case "$api" in *-zts) zts_suffix=-zts ;; esac

engine=""
if [ -n "$embed" ] && [ -e "$embed" ]; then
    engine=$embed
else
    search_dirs="$lib_dir $prefix/lib $prefix/lib64 $prefix/lib/x86_64-linux-gnu $prefix/lib/aarch64-linux-gnu"
    for dir in $search_dirs; do
        for candidate in "libphp${major_minor}${zts_suffix}.so" "libphp${major_minor}.so" \
                         libphp.so libphp.a libphp.so.1; do
            if [ -e "$dir/$candidate" ]; then
                engine=$dir/$candidate
                break 2
            fi
        done
    done
fi

if [ -z "$engine" ] || [ ! -e "$engine" ]; then
    echo "no embed library found (php-config --lib-embed='${embed:-}', looked in ${search_dirs:-$lib_dir})" >&2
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
