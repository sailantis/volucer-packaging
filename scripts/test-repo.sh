#!/bin/sh
# End-to-end test of a published repository inside its target distribution.
#
# Usage (as root, inside the distribution's container):
#     test-repo.sh ubuntu/24.04
#
# Installs volucer, both PHP plugin flavours and every extension package the repository
# publishes for PHP 8.5, then serves a request through each flavour and asserts the
# response: the interpreter reports the expected threading model with every extension
# loaded. POSIX sh, because the Alpine container has no bash.
#
# The plugin directory names differ per family (DEB php-8.5-nts, RPM php-8.5, Alpine
# php-8.5-nts), so the flavours are discovered from the manifests' `threading` field
# rather than assumed from a path.

set -eu

REPO="${1:?usage: test-repo.sh <family>/<release>}"
BASE="https://repo.volucer.dev/$REPO"
ARCH="$(uname -m)"

# PECL extensions built for every PHP flavour by this repository. Every one of them must end
# up loaded through a plain package install: swoole declares a module dependency on curl, so
# its package has to pull php8.5-curl in by itself (the test installs no extension but these).
PECL="redis apcu igbinary msgpack mongodb imagick xdebug uuid yaml memcached swoole"

# php-imagick is excluded on EL 9 aarch64 (ARCH_EXCLUSIONS in gen-pecl.py: the EPEL aarch64
# index OBS builds against has no download-on-demand ImageMagick), so it is not published
# there and the test expects it only where it exists.
if [ "$REPO" = el/9 ] && [ "$ARCH" = aarch64 ]; then
    PECL="redis apcu igbinary msgpack mongodb xdebug uuid yaml memcached swoole"
fi

log() { printf '\n== %s ==\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# --- install ---------------------------------------------------------------------------

ext_pkgs() {
    ver="$1"        # php version prefix, "8.5"
    for e in $PECL; do
        printf 'php%s-%s php%s-zts-%s ' "$ver" "$e" "$ver" "$e"
    done
}

install_packages() {
    if command -v apt-get >/dev/null 2>&1; then
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -qq
        apt-get install -y -qq ca-certificates curl gnupg
        install -d -m 755 /etc/apt/keyrings
        curl -fsSL "$BASE/Release.key" | gpg --dearmor -o /etc/apt/keyrings/volucer.gpg
        echo "deb [signed-by=/etc/apt/keyrings/volucer.gpg] $BASE/ ./" \
            > /etc/apt/sources.list.d/volucer.list
        apt-get update -qq
        # shellcheck disable=SC2046
        apt-get install -y -qq volucer volucer-php8.5-zts volucer-php8.5-nts \
            $(ext_pkgs 8.5)
    elif command -v dnf >/dev/null 2>&1; then
        # EL 9 ships curl-minimal, which conflicts with the curl package.
        dnf install -y ca-certificates
        command -v curl >/dev/null 2>&1 || dnf install -y curl
        if [ "$REPO" = el/9 ]; then
            # EL 9 runtime dependencies that are not in the distribution or in our repository:
            # libargon2.so.1 and libsodium.so.23 come from EPEL, libmemcached.so.11 from CRB
            # (disabled by default).
            dnf install -y epel-release
            dnf config-manager --set-enabled crb
        fi
        curl -fsSL "$BASE/repodata/repomd.xml.key" -o /etc/pki/rpm-gpg/RPM-GPG-KEY-volucer
        printf '[volucer]\nname=Volucer\nbaseurl=%s/\nenabled=1\ngpgcheck=1\nrepo_gpgcheck=1\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-volucer\n' \
            "$BASE" > /etc/yum.repos.d/volucer.repo
        # shellcheck disable=SC2046
        dnf install -y volucer volucer-php8.5-zts volucer-php8.5 $(ext_pkgs 8.5)
    elif command -v zypper >/dev/null 2>&1; then
        zypper -n install ca-certificates curl
        rpm --import "$BASE/repodata/repomd.xml.key"
        zypper -n addrepo -G "$BASE/" volucer
        zypper -n --gpg-auto-import-keys refresh
        # shellcheck disable=SC2046
        zypper -n install volucer volucer-php8.5-zts volucer-php8.5 $(ext_pkgs 8.5)
    elif command -v apk >/dev/null 2>&1; then
        apk add --no-cache ca-certificates curl
        wget -q -O /etc/apk/keys/volucer.rsa.pub \
            https://repo.volucer.dev/alpine/alpine-keys/volucer.rsa.pub
        echo "$BASE" >> /etc/apk/repositories
        apk update
        # Alpine has no ZTS PECL packages: the ZTS stack (alpine/php85-zts) ships the
        # extensions PHP itself builds, and its PECL set is NTS-only (php85-pecl-*).
        # Alpine ships no swoole at all; curl is needed both by the PECL set and by the
        # swoole package's own dependency in the other families.
        nts=""; for e in $PECL; do
            case "$e" in swoole) ;; *) nts="$nts php85-pecl-$e" ;; esac
        done
        # shellcheck disable=SC2086
        apk add --update-cache volucer volucer-php85-zts volucer-php85-nts $nts
        # shellcheck disable=SC2086
        apk add --update-cache php85-curl php85-zts-curl php85-zts-openssl php85-zts-zip \
            php85-zts-mbstring php85-zts-gd php85-zts-intl
        # Alpine ships xdebug's ini commented out (disabled by default); enable it so the
        # test exercises the extension like a user who wants it would.
        sed -i 's/^;zend_extension=xdebug.so/zend_extension=xdebug.so/' \
            /etc/php85/conf.d/50_xdebug.ini
    else
        fail "no supported package manager in this image"
    fi
}

# --- runtime --------------------------------------------------------------------------

write_app() {
    # $1: space-separated extension names the page must report as loaded.
    mkdir -p /srv/app/public
    cat > /srv/app/public/index.php <<PHP
<?php
echo 'zts=', PHP_ZTS ? '1' : '0', "\n";
foreach (explode(' ', '$1') as \$e) {
    echo \$e, '=', extension_loaded(\$e) ? '1' : '0', "\n";
}
PHP
}

# serve_plugin <label> <plugin-dir> <port> <extensions>
serve_plugin() {
    label="$1" dir="$2" port="$3" exts="$4"
    threading=$(sed -n 's/^threading *= *"\(.*\)"/\1/p' "$dir/plugin.toml")
    case "$threading" in
        zts) kind=embedded_language; extra="" ;;
        nts) kind=embedded_prefork; extra="processes = 2" ;;
        *) fail "$dir: plugin.toml states threading = '$threading'" ;;
    esac

    write_app "$exts"
    cat > "/srv/app/$label.toml" <<TOML
[server]
http = "127.0.0.1:$port"
document_root = "./public"
front_controller = "index.php"

[backends.app]
kind = "$kind"
module = "$dir/volucer_php.so"
$extra
request_timeout = "30s"
TOML

    (cd /srv/app && exec volucer serve --config "$label.toml") > "/tmp/$label.log" 2>&1 &
    pid=$!

    out=""
    i=0
    while [ "$i" -lt 20 ]; do
        sleep 1
        out=$(curl -fsS "http://127.0.0.1:$port/" 2>/dev/null || true)
        [ -n "$out" ] && break
        i=$((i + 1))
    done
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true

    [ -n "$out" ] || { cat "/tmp/$label.log"; fail "$label ($threading) did not answer a request"; }
    printf '%s\n' "$out"

    want_zts=$([ "$threading" = zts ] && echo 1 || echo 0)
    printf '%s\n' "$out" | grep -qx "zts=$want_zts" \
        || { printf '%s\n' "$out"; cat "/tmp/$label.log"; fail "$label: expected zts=$want_zts"; }
    missing=""
    for e in $exts; do
        printf '%s\n' "$out" | grep -qx "$e=1" || missing="$missing $e"
    done
    [ -z "$missing" ] || { cat "/tmp/$label.log"; fail "$label ($threading): extensions not loaded:$missing"; }
    log "$label ($threading): PHP served with $exts"
}

# --- main -----------------------------------------------------------------------------

log "installing from $REPO"
install_packages

log "volucer"
volucer --version

log "plugin packages"
ls -l /usr/lib/volucer/plugins/

for dir in /usr/lib/volucer/plugins/php-8.5*; do
    volucer plugin verify "$dir"
done

# Extensions expected per flavour. On Alpine the PECL set is NTS-only, so the ZTS module is
# checked against the extensions the ZTS stack itself ships. Elsewhere both flavours must load
# every PECL extension, plus curl, which no PECL package installs: it must arrive through
# swoole's own runtime dependency.
if command -v apk >/dev/null 2>&1; then
    zts_exts="curl openssl zip mbstring gd intl"
    nts_exts="$(for e in $PECL; do [ "$e" = swoole ] || printf '%s ' "$e"; done)curl"
else
    zts_exts="$PECL curl"
    nts_exts="$PECL curl"
fi

port=8080
for dir in /usr/lib/volucer/plugins/php-8.5*; do
    threading=$(sed -n 's/^threading *= *"\(.*\)"/\1/p' "$dir/plugin.toml")
    if [ "$threading" = zts ]; then exts="$zts_exts"; else exts="$nts_exts"; fi
    serve_plugin "app-$threading" "$dir" "$port" "$exts"
    port=$((port + 1))
done

log "all checks passed for $REPO"
