# volucer-packaging

Distribution packaging for [Volucer](https://github.com/sailantis/volucer) and its PHP plugin
(`volucer-php-plugin`).

This repository is the single home for:

- Open Build Service recipes for deb and rpm distributions (Ubuntu, Debian, Fedora, openSUSE,
  SLES 16, AlmaLinux/Rocky);
- Alpine `APKBUILD` recipes and the GitHub Actions workflow that builds APKs for `x86_64` and
  `aarch64`;
- shared packaging scripts and the target matrix (`targets.yml`);
- smoke tests and package documentation.

Volucer's binary releases remain in `sailantis/volucer`; the plugin source and its build
tooling remain in `sailantis/volucer-php-plugin`.

## Design

The packaging follows one principle: **build the complete PHP stack ourselves in Ondřej
Surý's layout, in all four combinations of PHP branch and threading model, so a deployment
never depends on what a distribution happens to ship and both NTS and ZTS are always
available as `php<v>[-zts]-*` packages.**

| Family | deb/rpm source | Flavors |
|---|---|---|
| Ubuntu, Debian | `php` built from Ondřej Surý's `debian.tar.xz` from our own sources | `8.5-nts`, `8.5-zts`, `8.3-nts`, `8.3-zts` |
| Fedora, openSUSE, SLES 16, EL | `php` built from our own RPM recipe (`body.inc` + thin specs) | `8.5-nts`, `8.5-zts`, `8.3-nts`, `8.3-zts`, `7.4-nts` |
| Alpine | Alpine `php85`/`php83` (native layout) | `php85-zts` built by us, beside Alpine's NTS `php85` |

NTS follows Ondřej's structure (`/etc/php/8.5/...`, `php8.5-cli`, `php8.5-fpm`, ...).
ZTS is the same structure with a `-zts` suffix (`/etc/php/8.5-zts/...`, `php8.5-zts-*`,
`/usr/lib/php/<zend-api>-zts`). Alpine keeps its native `php85` layout; its ZTS companion is
built by `alpine/php85-zts` and installs the same way with an `85-zts` suffix
(`/etc/php85-zts`, `/usr/lib/php85-zts`, `php85-zts`, `php-config85-zts`, `php-fpm85-zts`).

PHP 7.4 is an extra, NTS-only branch for users hosting older projects. It exists in the RPM
repositories only: PHP 7.4 reached end of life before 8.5, so Ubuntu/Debian users get 7.4 from
Ondřej's PPA and from the distribution. The RPM `7.4-nts` flavor is built from the plain
`php-7.4.33.tar.xz` plus Ondřej's `php7.4` `debian/` directory (the only place 7.4 still gets
maintenance patches), with his packaging-specific patches left out — see `SKIP74` in
`gen_body.py`. It is independent of Volucer and has no `volucer-php-plugin` or PECL companion. No
`.dsc` exists for it, so OBS reports `7.4-nts` as excluded on the Ubuntu/Debian repositories.

`php-imagick` is excluded on `EL_9` aarch64 for now (`ARCH_EXCLUSIONS` in `gen-pecl.py`, which
emits a `%_repository`-guarded `ExcludeArch: aarch64` into its `body.inc`). OBS's
download-on-demand index for `Fedora:EPEL:9` aarch64 is frozen at ImageMagick 6.9.13.56, while
upstream serves 6.9.13.63, so the `ImageMagick-devel` build dependency cannot be downloaded and
all four flavors sit in `blocked` ("downloading 3 dod packages"). `ExcludeArch` makes OBS report
them as `excluded` instead. `EL_9` x86_64 (ImageMagick already cached) and every other
repository and architecture still build `php-imagick`; remove the `ARCH_EXCLUSIONS` entry once
the EPEL index is refreshed.

Remi's repository (`/opt/remi/php85`) is not used as a dependency or path model.

## OBS project and repositories

Everything is built in **one OBS project, the maintainer's home project `home:sailantis`**,
with one repository per distribution. A project can hold any number of repositories; each
publishes its own signed APT/DNF tree under the same project URL, and packages in the project can
depend on each other (the plugin's PHP build dependencies resolve against the `php` package's
flavors built here).

The public OBS instance does not let a regular account create sub-projects (`create_project` on
`home:<user>:<name>` is refused with "you are not authorized to create this project"); the home
project itself exists for every account and is the project the build uses. It publishes at
`https://download.opensuse.org/repositories/home:/sailantis/<repository>/`. Any personal scratch
package added to the home project publishes alongside the Volucer repositories, so keep it
Volucer-only or move to a sub-project later if OBS enables sub-project creation for the account.

The `SLE_16.0` and `SLE_16.1` repositories exist alongside `openSUSE_Leap_16.0/16.1` so SLES 16
systems get a SUSE-branded repository path. SLES 16.0/16.1 and openSUSE Leap 16.0/16.1 are all
built from the same SLFO base distribution (`SUSE:SLFO:1.2` is the SLES 16.0 base, `SUSE:SLFO:1.3`
the SLES 16.1 base), and the SLE repositories build against those base projects directly, so the
packages link the same glibc (2.40) and libraries a SLES 16 machine has. SLES 15 is not targeted:
the public `SUSE:SLE-15-SP*` projects are currently unresolvable as build paths and PHP 8.5 has
moved to the 16 generation. There is no `SUSE:SLE-16.0:GA` OBS project — the SLFO projects are
the SLE 16 base.

| Package | Builds | Repositories |
|---|---|---|
| `rust-toolchain` | Rust 1.99.1 toolchain (all distro Rust is below the 1.88 MSRV) | all |
| `volucer` | server binary | all |
| `volucer-packaging-scripts` | shared scripts | all |
| `volucer-php-plugin` | NTS and ZTS plugin packages (per flavour and PHP branch) | all |
| `php` | our complete PHP stack in the Ondřej layout, multibuild flavors `8.5-nts`, `8.5-zts`, `8.3-nts`, `8.3-zts`, `7.4-nts` (cli, fpm, cgi, phpdbg, litespeed, embed, apache module, dev, every extension as its own package) | rpm repositories: Fedora, openSUSE, SLES 16, EL. Ubuntu/Debian use Ondřej's packaging (the same `php` package builds from his `debian.tar.xz`) |
| `php-common` | the shared PHP tooling (`phpenmod`/`phpdismod`, `phpquery`, `php-maintscript-helper`, `php-fpm-socket-helper`, `sessionclean`, the session-clean cron job and systemd timer) from Ondřej's `php-defaults`, without telemetry or his `Breaks` list | Ubuntu/Debian |
| `php-<ext>` | one PECL extension package per module (`php-redis`, `php-apcu`, `php-igbinary`, `php-msgpack`, `php-mongodb`, `php-imagick`, `php-xdebug`, `php-uuid`, `php-yaml`, `php-memcached`, `php-swoole`), multibuild with the same four flavors | all |

Ubuntu/Debian PHP is built from Ondřej Surý's `debian.tar.xz` per suite, downloaded into the
`php` package's `_service`; `_multibuild` selects the `8.5-nts` / `8.5-zts` / `8.3-nts` /
`8.3-zts` / `7.4-nts` flavor, and `build.script` rewrites the source name and `phpapi` for the ZTS
flavors. Nothing depends on `packages.sury.org` or `ppa:ondrej/php` at build time, so the
packages are self-contained and available for every suite. No Remi repository is used.

`php-common` is built here too, for the same reason. Debian 13 and Ubuntu 26.04 ship a
`php-common` that `Breaks: php8.3-common` (Debian's own PHP 8.4), so their `php-common` cannot be
installed beside our `php8.3-common`, and without it nothing can resolve `php-common` for 8.3.
Ondřej's `php-defaults` tarball (the same `phpenmod`, `phpquery`, `php-maintscript-helper`,
`php-fpm-socket-helper`, `sessionclean`, `/etc/cron.d/php`, systemd timer and maintainer scripts
the distribution ships) is rebuilt as `php-common 2:108+volucer1` with three changes:
`Breaks` is dropped entirely, so it neither conflicts with our `php8.x-common` nor with distro
metapackages such as `php-imap`; his `php-common.mk` (which defines the telemetry host/port for
the PHP build) is not installed, so the engine stays telemetry-free even though our `php-common`
is a build dependency of our `php`; and `/usr/lib/php/packaging` (his deb.sury.org branding) is
left out. `debtransform` extracts the `.tar.xz` as the quilt orig tarball and overlays our flat
`debian.*` files on his, so the packaging is ours while the helper scripts remain his. Ubuntu
22.04/24.04 and Debian 12 do not need it, but the same `php-common` package builds for every
Debian/Ubuntu repository, so all of them resolve the same way and a mixed set of distro and
Volucer repositories cannot pick up a `php-common` without our changes.

`obs/project/_config` (the project's prjconf) carries one `Prefer:` for Debian 12 and 13:
`libjpeg-turbo`'s `libjpeg62-turbo-dev` also `Provides: libjpeg-dev` there, so `php-imagick`'s
`libmagickcore-*-dev` build dependency was an unresolved choice between two packages that pull in
the same library. The `Prefer:` names `libjpeg-dev`; a package that needs it picks that provider
without a `have choice` error. OBS prepends `%define _repository <repository name>` to the prjconf,
so the `%if "%_repository" == ...` guard scopes the preference to those two repositories and
leaves every other distribution untouched.

The DEB build applies Ondřej's complete `debian/patches/series`, so every security backport he
carries on top of an upstream release is in the Ubuntu/Debian packages. The RPM build only has
the plain upstream tarball (plus, for 7.4, his `debian/` directory), so the fixes he carries as
patches for 8.3 are copied into `obs/packages/php/` and applied in `%prep`: the
`fpm_status_export_to_zval()` null dereference (`php-8.3.38-fpm-status-null-deref.patch`), the
SSLv3 guards for OpenSSL 4.0 (`php-8.3.38-openssl4-sslv3.patch`) and the removal of the remote
W3C validator icon from the FPM status page (`php-8.3.38-fpm-status-no-w3c-icon.patch`). 8.5.14
already has the first two upstream and ships the icon inline; 7.4 gets the whole series.
When a new upstream release lands, check his series for patches that are not upstream yet and
add them (or drop them once upstream has the fix).

OBS publishes the signed APT and DNF repositories under
`https://download.opensuse.org/repositories/home:/sailantis/<repository>/`. Users install from
our own mirror `https://repo.volucer.dev/<family>/<release>/` (`base_url` in `targets.yml`),
which is a copy of the same OBS-published files:

```text
https://repo.volucer.dev/ubuntu/24.04/
https://repo.volucer.dev/debian/13/
https://repo.volucer.dev/fedora/44/
https://repo.volucer.dev/opensuse/tumbleweed/
https://repo.volucer.dev/sles/16.1/
https://repo.volucer.dev/el/9/
https://repo.volucer.dev/alpine/3.23/
```

The public paths are lowercase, distro family first, then release; `REPO_MAP` in
`obs/mirror/sync-volucer-repo.py` maps the OBS repository names (`xUbuntu_24.04`,
`openSUSE_Leap_16.1`, ...) onto them. Metadata paths are relative, so the mapping does not
change any checksum or signature. OBS's own `home:sailantis.repo` / `home:sailantis.list` files
are not mirrored because they embed the OBS URL and the `xUbuntu_` paths; use the snippets
below. The mirror used to answer on `repo.sailantis.dev` and `apk.sailantis.dev`; both now
redirect to `repo.volucer.dev`.

### Installing

APT (Ubuntu, Debian; use the directory for your release):

```sh
sudo install -d -m 755 /etc/apt/keyrings
sudo curl -fsSL https://repo.volucer.dev/ubuntu/24.04/Release.key -o /etc/apt/keyrings/volucer.asc
echo "deb [signed-by=/etc/apt/keyrings/volucer.asc] https://repo.volucer.dev/ubuntu/24.04/ ./" \
  | sudo tee /etc/apt/sources.list.d/volucer.list
sudo apt update
```

DNF (Fedora, EL):

```sh
# EL 9 only: libargon2.so.1 and libsodium.so.23 come from EPEL, and the memcached extension
# needs libmemcached.so.11 from CRB (disabled by default)
sudo dnf install -y epel-release                     # EL 9 only
sudo dnf config-manager --set-enabled crb            # EL 9 only, for php8.5-memcached
sudo curl -fsSL https://repo.volucer.dev/fedora/44/repodata/repomd.xml.key -o /etc/pki/rpm-gpg/RPM-GPG-KEY-volucer
sudo tee /etc/yum.repos.d/volucer.repo <<'EOF'
[volucer]
name=Volucer
baseurl=https://repo.volucer.dev/fedora/44/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-volucer
EOF
```

On EL 9, replace `fedora/44` with `el/9` and run the two `# EL 9 only` commands first.

The PHP plugin packages are separate and named per flavour: on the RPM repositories
`volucer-php8.5` (NTS) and `volucer-php8.5-zts` (ZTS) (also `volucer-php8.3`,
`volucer-php8.3-zts`), on Ubuntu/Debian `volucer-php8.5-nts` and `volucer-php8.5-zts`, and on
Alpine `volucer-php85-nts` and `volucer-php85-zts`. The plugin directory is named after the
PHP configuration directory it belongs to (`/etc/php/8.5` or `/etc/php/8.5-zts`), so it is
`/usr/lib/volucer/plugins/php-8.5-zts` for ZTS and `php-8.5` for the RPM NTS plugin (whose
package is `volucer-php8.5`, with no `-nts` in the name), while the Ubuntu/Debian and Alpine
NTS packages install into `php-8.5-nts`. `volucer plugin verify` re-checks the installed
files against the package's `SUMS`.

zypper (openSUSE, SLES):

```sh
sudo rpm --import https://repo.volucer.dev/opensuse/tumbleweed/repodata/repomd.xml.key
sudo zypper addrepo -G https://repo.volucer.dev/opensuse/tumbleweed/ volucer
sudo zypper refresh
```

APK (Alpine 3.23):

```sh
sudo wget -P /etc/apk/keys https://repo.volucer.dev/alpine/alpine-keys/volucer.rsa.pub
echo "https://repo.volucer.dev/alpine/3.23" | sudo tee -a /etc/apk/repositories
sudo apk add --update-cache volucer
# embedded_language (the main backend) needs a ZTS module; Alpine ships no ZTS PHP, so the
# ZTS stack comes from the same repository:
sudo apk add volucer-php85-zts php85-zts-embed php85-zts-openssl
# embedded_prefork and the isolated host run against Alpine's own php85:
sudo apk add volucer-php85-nts
```

apk appends `/<arch>` to every line in `/etc/apk/repositories` itself, which is why the line
names the release directory and not the architecture. The plugin packages are named after the
flavour (`volucer-php85-nts`, `volucer-php85-zts`) and load from
`/usr/lib/volucer/plugins/php-8.5-<flavour>/`. PECL extensions come from Alpine's own
`php85-pecl-*` packages (NTS only); the ZTS stack in this repository ships the extensions PHP
itself builds (`php85-zts-curl`, `-openssl`, `-zip`, ...), so a ZTS extension directory has no
`php85-pecl-*` equivalent. Alpine ships `php85-pecl-xdebug`'s ini with the
`zend_extension=xdebug.so` line commented out, so xdebug stays off until that file is edited.

The repository metadata is the OBS project key (`home:sailantis OBS Project`, also shipped in
every repository as `Release.key` / `repodata/repomd.xml.key`), so the signatures verify
unchanged against the mirror. The Alpine repository is not built by OBS: it is built in GitHub
Actions, and its index and packages are signed with our own abuild key
(`alpine/alpine-keys/volucer.rsa.pub`).

The repository directory names the release, so **after a distribution release upgrade the URL
must be changed** to the new release's directory (APT cannot substitute a codename or version
automatically). Ubuntu's `do-release-upgrade` disables third-party sources that are not in its
mirror list and does not rewrite their suite, so re-run the setup command or edit
`/etc/apt/sources.list.d/volucer.list`; on Debian the file stays untouched and would otherwise
keep installing the old release's packages. The same applies to DNF and zypper repository
files.

Alpine APKs are built in GitHub Actions and published to `https://repo.volucer.dev/alpine/`
(see [Alpine](#alpine)).

## Maintenance

OBS is a build service, not a CDN: it publishes only through `download.opensuse.org` (and its
mirror network), rebuilds a package when a source file changes, and has no concept of a release.
Keeping the repositories current is therefore our job, and it consists of three recurring tasks:

1. **Upstream versions.** PHP releases (8.5.x, 8.3.x) mean bumping `_service` and the thin specs
   of `php`, plus the PECL versions in `scripts/gen-pecl.py`; PECL releases mean running
   `gen-pecl.py` and pushing the regenerated packages. Both are a single edit and a
   `osc ci`/`git push`; the packages rebuild against all 13 repositories and both architectures
   on their own.
2. **PECL compatibility.** A new PHP branch can drop an extension (as igbinary 3.2.16 was
   incompatible with 8.5), so the generator carries one version per module; when a module does
   not build, it is bumped in the table and the package regenerated.
3. **Drift.** `_service` downloads the upstream tarballs and Ondřej's `debian.tar.xz`, so builds
   always re-run those services instead of reusing stale sources; the `trigger-obs.yml` workflow
   re-triggers rebuilds after a push so the matrix is rebuilt on demand.

`.github/workflows/trigger-obs.yml` triggers only the packages whose recipe under
`obs/packages/<name>/` changed in the push (plus the plugin packages when a shared packaging
script changed), because `/trigger/rebuild` rebuilds the current sources and does not re-run
`_service`: a package nothing touched would otherwise be rebuilt for nothing. `gen-pecl.py`
writes the PECL recipes into `obs/packages/php-<ext>/`, so running it and committing the output
triggers exactly the extensions that changed; editing the generator without regenerating logs a
reminder instead of rebuilding all eleven. A `workflow_dispatch` run triggers everything. The
OBS web UI (or `osc results`) is the monitoring surface: an `unresolvable` or `failed` package
shows up there.

### Smoke test

`.github/workflows/smoke-test.yml` runs `scripts/test-repo.sh` for every repository in
`targets.yml`, on both architectures (the arm64 entries run on `ubuntu-24.04-arm`, so the
container is native). The script installs `volucer`, both plugin flavours and every PHP 8.5
extension package from `repo.volucer.dev`, then serves a request through each plugin and
asserts the response: `PHP_ZTS` reports the flavour's threading model and every extension is
loaded. The two flavours are found through the `threading` field of the installed
`plugin.toml`, not from an assumed directory name, because the plugin directory is `php-8.5`
on the RPM NTS package and `php-8.5-nts` on Ubuntu/Debian and Alpine.

The workflow runs on a tag and on `workflow_dispatch`; it is not triggered by every push
because it installs from the mirror, which syncs 15 minutes after OBS publishes. Run it by
hand after a mirror sync when checking a recipe change:

```sh
gh workflow run smoke-test.yml -R sailantis/volucer-packaging --ref main
```

The EL 9 job enables CRB before installing (`php8.5-memcached` links `libmemcached.so.11`),
and the Alpine job enables `php85-pecl-xdebug`'s ini, which Alpine ships commented out.

### Package versions

`volucer` and the PHP stack follow Volucer's and PHP's upstream releases. The plugin packages and
`volucer-packaging-scripts` are versioned independently: `volucer-php-plugin` follows the plugin's
own releases (`v0.1.0-rc.1`) and the scripts carry `1.0.0`, so a Volucer release bumps neither and
neither is rebuilt for it. The plugin's dependency on the engine is a compatibility floor
(`volucer >= 0.10.0~rc.5`, the first release with `volucer plugin verify` and the manifest's
`config_file` field), and the manifest declares `abi = "1.0"`, so a newer Volucer satisfies it
without rebuilding the plugin.

The plugin packages published before that split were `0.10.0~rc.7`; their own version sorts below
it, which is why RPM sets `Epoch: 1` and DEB `Version: 1:`. Alpine has no epoch, so the plugin
lives in its own `alpine/volucer-php-plugin` APKBUILD and an installed `0.10.0_rc7-r0` package is
not offered `0.1.0_rc1-r0` by `apk upgrade` (which never downgrades); install it with
`apk add volucer-php85-nts=0.1.0_rc1-r0` or `apk upgrade --available`.

## Public mirror

OBS is a build service, not a CDN: it publishes only through `download.opensuse.org` (a
redirector in front of a few mirrors and the openSUSE CDN), which has rate limits and no
guarantee about content or uptime. We therefore serve `https://repo.volucer.dev/` ourselves:

- **On the host:** `/usr/local/sbin/sync-volucer-repo.py` (from `obs/mirror/`) runs from
  `volucer-repo-sync.timer` every 15 minutes. It lists the published files through the
  authenticated OBS published API (`api.opensuse.org/published/home:sailantis/...`, the only
  official per-project listing; it needs an OBS account credential in
  `/etc/volucer-repo/obs-auth`, root-only) and downloads them from the openSUSE CDN
  (`downloadcontent.opensuse.org`, same current files, full speed), falling back to the API.
  The API is slow (about 10 s per listing), so all listings of a repository run in parallel.
- **Layout:** `/var/srv/volucer-repo/<family>/<release>/`, served by nginx (`obs/mirror/
  nginx-volucer-repo.conf`) under `repo.volucer.dev`; the old `repo.sailantis.dev` and
  `apk.sailantis.dev` names redirect there.
- **What is mirrored:** runtime packages only. Debug symbols (`*-debuginfo`, `*-debugsource`,
  `*-dbgsym`, `*.ddeb`), source packages (`src/`, `.src.rpm`, `.dsc`, `Sources`), and the
  build-only `rust-toolchain` / `volucer-packaging-scripts` packages are skipped, which keeps
  the tree at about 2.1 GB. OBS metadata still lists the skipped files (as on the openSUSE
  mirrors, which strip debuginfo); package managers only fetch files they actually need.
- **Signing:** unchanged. RPM payloads and both metadata formats are signed by OBS with the
  project key; the key files are mirrored as-is and verify against the new URL because the
  signatures cover checksums, not locations.
- **Rebuilt packages:** OBS rebuilds a package in place when its sources change and its
  version/release stays the same, so a published RPM keeps its NEVRA name but changes its
  bytes. Every local package file is therefore verified against the checksum the upstream
  repository metadata publishes (`primary.xml.gz` for RPM, `Packages` for DEB), and
  re-downloaded when it no longer matches; an existing file is never assumed current by name.
- **Failure behaviour:** downloads go to a temp file, the checksum is checked, and only then
  is the file renamed into place; per repository, package files are fetched before metadata,
  and metadata is skipped entirely if any package file failed, so a client never sees metadata
  ahead of the files it references. Files OBS no longer lists are removed. A failed repository
  is logged and makes the unit fail; the previous mirror stays intact.

Mirroring from `download.opensuse.org` is not official practice for a `home:` project: the
openSUSE rsync module (`rsync.opensuse.org/buildservice-repos`) does not carry `home:sailantis`,
and the CDN has no directory listings (403), which is why the OBS API is used for listing.

## OBS build mechanics

The public OBS instance has no `cargo_vendor`/`cargo-packaging` services and build-time services
run without network access, so the Rust packages are built this way:

- `_service` uses `tar_scm` (server-side) against the GitHub release tag and `recompress` to
  produce `<name>-<version>.tar.gz`.
- `vendor.tar.gz` is generated by `scripts/make-vendor-tarball.sh` and committed to the OBS
  package (not to git) beside the spec. `scripts/make-vendor-tarball.sh
  https://github.com/sailantis/volucer.git v0.10.0-rc.7 vendor.tar.gz`; the plugin package uses
  its own tag, `v0.1.0-rc.1` (`volucer-module` and `volucer-worker` pinned to `v0.10.0-rc.5` in
  its `Cargo.lock`, which is also the tag its `.cargo/config.toml` source replacement names).
  Regenerate both whenever the tag or `Cargo.lock` changes and `osc add vendor.tar.gz`.
- `rust-toolchain` downloads the official rustc/cargo/rust-std 1.99.1 tarballs for x86_64 and
  aarch64 and installs them under `/usr/lib/rust-1.99.1`; the other packages put that `bin`
  directory on `PATH` and build with `CARGO_NET_OFFLINE=true`.
- Debian recipes use a `.dsc` file with `DEBTRANSFORM-TAR` plus flat `debian.control` /
  `debian.rules` / `debian.changelog` files at the package root; the recipe is copied into
  `debian/` by `debtransform` and the build sees `../SOURCES/` for the extra tarballs.
- The PHP engine is built with `-O3 -fno-plt -fno-semantic-interposition` appended to the
  distribution's default flags (`body.inc` for RPM, `build.script` for DEB): an ePHPm
  microbenchmark of `htmlspecialchars` was ~30% faster than an `-O2` engine. The last `-O`
  on the compiler command line wins, so the flags are appended after the distro's `-O2`.
- OBS expands a deb recipe's build dependencies from the `.dsc`, not from `debian.control`
  (which `build.script` patches afterwards). The PHP headers come from `php<v>[-zts]-dev` and
  the shared embed library from `libphp<v>[-zts]-embed`, so both, plus
  `volucer-packaging-scripts`, must be listed in every `volucer-php-plugin` `.dsc`; otherwise
  `dpkg-checkbuilddeps` fails with `Unmet build dependencies`.
- `assemble-distro-sdk.sh` stages the SDK the plugin's shim compiles against. On Debian
  `php-config --lib-embed` is empty and `--lib-dir` is the unexpanded `${prefix}/lib/php`, while
  the embed package installs `/usr/lib/libphp<major>.<minor>[-zts].so`; the script expands
  `${prefix}` and searches the prefix libdirs for the versioned engine name. RPM's `php*-devel`
  installs `sapi/embed/php_embed.h` explicitly in `%install` (the CLI configure only registers
  the CLI SAPI's headers); Debian's `php*-dev` gets it from Sury's merged install. The script
  fails loudly if the header is missing rather than leaving the error to the C compile.
- The plugin's `volucer-php-ffi` crate links the shared engine together with `-lssl -lcrypto
  -lsqlite3 -lz -lonig`, and no distribution's `php*-dev`/`php*-devel` pulls in the development
  package of any of them. The plugin package therefore names them itself: `libssl-dev`,
  `libsqlite3-dev`, `zlib1g-dev`, `libonig-dev` in the `.dsc`/`debian.control`, and `openssl-devel
  sqlite-devel zlib-devel oniguruma-devel` (SUSE: `libopenssl-devel`, `sqlite3-devel`) in
  `body.inc`. Without them a host with a shared `libphp.so` fails in the linker with `unable to
  find library -lsqlite3` / `-lonig` (Fedora and EL pass only because their `php-devel` happens
  to require those `-devel` packages).
- `volucer-php-ffi`'s `build.rs` also bakes the SDK directory into the module's RUNPATH
  (`$ORIGIN:<build>/php-sdk-8.5/lib`). `package-plugin.sh` runs `patchelf --set-rpath '$ORIGIN'`
  on the module and the NTS host after packaging: the package ships `libphp.so` beside the
  module, so `$ORIGIN` is all the loader needs, and SUSE's rpmlint rejects any RUNPATH naming a
  path outside `/usr/lib` (`binary-or-shlib-defines-rpath`, badness 10000). `patchelf` is a
  BuildRequire of the plugin package on every repository that has it.
- `volucer plugin verify <dir>` checks every file in a plugin package against its `SUMS`, and
  `patchelf` plus the distribution's own strip step run after the package example writes those
  checksums. `package-plugin.sh` therefore strips `volucer_php.so`, `volucer-php-host` and a
  copied `libphp.so` itself and rewrites `SUMS` over the final bytes, and the DEB recipe
  overrides `dh_strip` to leave the staged files alone. RPM's `brp-strip` is a no-op on an
  already stripped binary. A build that strips after `SUMS` is written produces a package that
  installs but fails `volucer plugin verify` ("SUMS says ..., the file is ...").
- The plugin package's `Requires` names the engine package (`libphp%{php_fullver}-embed` on RPM,
  `libphp@PHPVER@-embed | php@PHPVER@-embed` on DEB) instead of relying on the `libphp.so`
  soname: every `libphp*-embed` and `libapache2-mod-php*` package provides that soname, so dnf
  otherwise picks an Apache module, whose `libphp8.3.so` lives in httpd's module directory and
  leaves the plugin's `libphp.so` symlink dangling.
- EL 9 builds and installs against EPEL: `libargon2.so.1` and `libsodium.so.23` are not in the
  distribution or in this repository, so `dnf install volucer` needs `epel-release` first.
  `php8.5-memcached` additionally links `libmemcached.so.11`, which on EL 9 is in CRB
  (`dnf config-manager --set-enabled crb`); without it only the memcached extension fails to
  install, every other package resolves.

## Layout

```text
targets.yml                         distro x release x arch x php version x flavour matrix
scripts/
  assemble-distro-sdk.sh            stage a UnixDevel SDK from a distro's php-config
  package-plugin.sh                 build module/host and assemble a plugin package
  make-vendor-tarball.sh            vendor a Rust workspace into vendor.tar.gz for OBS
  gen-pecl.py                       regenerate the 11 PECL OBS packages from one table
  test-repo.sh                      install a repository's packages in a container and serve
                                    PHP through both plugin flavours
obs/
  project/                          OBS project metadata and prjconf (_config)
  packages/
    rust-toolchain/                 Rust 1.99.1 toolchain (static.rust-lang.org) for build jobs
    volucer/                        server package: spec, debian/, systemd unit
    php/                            complete PHP stack (multibuild: 8.5-nts, 8.5-zts, 8.3-nts, 8.3-zts,
                                    7.4-nts)
                                    deb: sury debian.tar.xz + build.script; rpm: body.inc + thin specs
    php-common/                     php-common for Debian/Ubuntu (ondrej's php-defaults, without
                                    Breaks or the telemetry makefile snippet)
    php-<ext>/                      11 PECL extension packages (redis, apcu, igbinary, msgpack,
                                    mongodb, imagick, xdebug, uuid, yaml, memcached, swoole)
    volucer-php-plugin/             plugin package per PHP branch and threading flavour
alpine/
  php85-zts/                        the ZTS PHP 8.5 stack (APKBUILD, patches, fpm init/logrotate)
  volucer/                          volucer and volucer-openrc
  volucer-php-plugin/               volucer-php85-nts and volucer-php85-zts (the plugin's own
                                    version, independent of Volucer's)
  alpine-keys/volucer.rsa.pub       public abuild key the APK repository is signed with
.github/workflows/
  alpine.yml                        builds Alpine APKs for x86_64 and aarch64
  trigger-obs.yml                   triggers OBS rebuilds on tags/pushes
  smoke-test.yml                    installs each repository's packages in a container and
                                    serves PHP through both plugin flavours
```

The mirror layout is `<family>/<release>/`, e.g. `ubuntu/24.04/`, `opensuse/leap/16.1/`,
`sles/16.0/`, `el/9/`, `alpine/3.23/`; `REPO_MAP` in `obs/mirror/sync-volucer-repo.py` does
the mapping from OBS repository names.
