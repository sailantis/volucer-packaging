# volucer-packaging

Distribution packaging for [Volucer](https://github.com/sailantis/volucer) and its PHP plugin
(`volucer-php-plugin`).

This repository is the single home for:

- Open Build Service recipes for deb and rpm distributions (Ubuntu, Debian, Fedora, openSUSE,
  SLES 16, AlmaLinux/Rocky);
- Alpine `APKBUILD` recipes and the GitHub Actions workflow that builds APKs for `x86_64` and
  `aarch64`;
- shared packaging scripts and the smoke-test targets (`targets.yml`);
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
maintenance patches), with his packaging-specific patches left out — see the inline skip list in
`body.inc`'s `%prep`. It is independent of Volucer and has no `volucer-php-plugin` or PECL companion. No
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
our own mirror `https://repo.volucer.dev/<family>/<release>/`, which mirrors the package files
OBS publishes and regenerates and signs the metadata itself (see
[Public mirror](#public-mirror)):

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
`obs/mirror/volucer-repo-publish.py` maps the OBS repository names (`xUbuntu_24.04`,
`openSUSE_Leap_16.1`, ...) onto them. OBS's own `home:sailantis.repo` / `home:sailantis.list`
files are not mirrored because they embed the OBS URL and the `xUbuntu_` paths; use the
snippets below. The mirror used to answer on `repo.sailantis.dev` and `apk.sailantis.dev`;
both now redirect to `repo.volucer.dev`.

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
sudo zypper addrepo https://repo.volucer.dev/opensuse/tumbleweed/ volucer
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

The repository metadata and every RPM package are signed with our own key (`Volucer Repository
Signing Key <repo@volucer.dev>`), published as `https://repo.volucer.dev/volucer.asc` and in
every repository as `Release.key` / `repodata/repomd.xml.key`, so one key covers APT, DNF and
zypper. The Alpine repository is not built by OBS: it is built in GitHub Actions, and its index
and packages are signed with our abuild key (`alpine/alpine-keys/volucer.rsa.pub`).

The repository directory names the release, so **after a distribution release upgrade the URL
must be changed** to the new release's directory (APT cannot substitute a codename or version
automatically). Ubuntu's `do-release-upgrade` disables third-party sources that are not in its
mirror list and does not rewrite their suite, so re-run the setup command or edit
`/etc/apt/sources.list.d/volucer.list`; on Debian the file stays untouched and would otherwise
keep installing the old release's packages. The same applies to DNF and zypper repository
files.

Alpine APKs are built in GitHub Actions and published to `https://repo.volucer.dev/alpine/`
(see [Public mirror](#public-mirror)).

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
`_service`: a package nothing touched would otherwise be rebuilt for nothing. When a shared
script changed, the workflow first runs the `volucer-packaging-scripts` service through the
source API (`cmd=runservice`, then `cmd=waitservice`, with `OBS_USER`/`OBS_PASSWORD`) so the
rebuild fetches the new scripts; the trigger token cannot call that API. `gen-pecl.py`
writes the PECL recipes into `obs/packages/php-<ext>/`, so running it and committing the output
triggers exactly the extensions that changed; editing the generator without regenerating logs a
reminder instead of rebuilding all eleven. A `workflow_dispatch` run triggers everything. The
OBS web UI (or `osc results`) is the monitoring surface: an `unresolvable` or `failed` package
shows up there.

### Upstream releases

A `v*` tag in `volucer` or `volucer-php-plugin` starts packaging by itself: the last job of that
repository's release workflow (`packaging`, after every publish job succeeded) mints a GitHub App
installation token and dispatches `.github/workflows/upstream-release.yml` here with the tag and
repository. The workflow can also be run by hand (`workflow_dispatch` with repo and tag) to retry
or package a missed release.

`upstream-release.yml` runs `scripts/bump-release.py <repo> <tag>`, which rewrites every version
pin for that package (OBS `_service`, spec/`body.inc`, the debian `.dsc` files and changelogs, and
the Alpine `APKBUILD` including `sha512sums`), generates `vendor.tar.gz` for the tag with
`scripts/make-vendor-tarball.sh`, uploads the changed recipe files and `vendor.tar.gz` to the OBS
package with OBS credentials (the changed `_service` makes OBS re-run `tar_scm` for the new
tag), and commits and pushes the bump to `main` with the App token. An App push, unlike a
`GITHUB_TOKEN` push, triggers the other workflows: `trigger-obs.yml` requests the OBS rebuilds
and `alpine.yml` builds the new Alpine repository. The bump is idempotent (a repeated dispatch
for the same tag does nothing) and refuses to downgrade.

Prerequisites (one-time): a GitHub App with `Contents: Read and write`, installed on
`sailantis/volucer-packaging`; its Client ID and private key are stored as the secrets
`PACKAGING_CLIENT_ID` / `PACKAGING_APP_KEY` in this repository and in `volucer` and
`volucer-php-plugin`. Source commits use Basic auth from the `OBS_USER` / `OBS_PASSWORD`
secrets (OBS API tokens, `OBS_TOKEN`, only cover the trigger API); `OBS_TOKEN` stays for
`trigger-obs.yml`.

### PHP release watch

Nothing notifies us when PHP or Ondřej Surý releases a new version, so
`.github/workflows/php-watch.yml` polls both once a day with `scripts/check-php.py`. It compares
the pins in `obs/packages/php/_service` and `obs/packages/php-common/_service` with the latest
releases from php.net's release API (`/releases/index.php?json&version=<branch>`) and Sury's
binary `Packages.xz` indexes for the five suites (jammy, noble, resolute, bookworm, trixie),
checks the Alpine `php85-zts` pkgver and that the spec/.dsc pins agree with `_service`, and
diffs the `debian/patches/series` of newly published Sury tarballs against the committed
snapshot `obs/packages/php/sury-patch-series.json` (Sury deletes superseded tarballs from the
pool, so the snapshot is the only baseline for what changed).

`check-php.py` classifies each difference as mechanical (`auto`) or as needing review:

- **Mechanical**: a Sury packaging revision whose patch series did not change (8.3/8.5), any
  7.4 Sury revision (the 7.4 RPM spec applies his whole series), `php-defaults` for
  `php-common`, and an 8.5 point release Sury has packaged for all five suites with an
  unchanged patch series. `php-watch.yml` then dispatches `.github/workflows/php-release.yml`,
  which runs `scripts/bump-php.py` to rewrite the pins (and advance `sury-patch-series.json`),
  uploads the changed `obs/packages/php*` files to OBS with the `OBS_USER` / `OBS_PASSWORD`
  credentials, and pushes the commit
  with the App token so `trigger-obs.yml` (and `alpine.yml` when the Alpine ZTS pin moved)
  rebuilds.
- **Needs review**: an 8.3 upstream release (the RPM build copies Sury's non-upstream fixes as
  `obs/packages/php/php-8.3.*-*.patch`; they must be checked, renamed or dropped), a changed
  Sury patch series for 8.3 or 8.5, a new minor branch (needs a flavor, `php_api` and plugin
  work), or inconsistent pins inside the repository. Those open or update the single
  "PHP packaging drift" issue, which closes itself once everything is in sync again;
  `php-release.yml` refuses such a plan.

### Smoke test

`.github/workflows/smoke-test.yml` derives its job matrix from `targets.yml` with
`scripts/smoke-matrix.py`: every release of every target, on each architecture the target
builds for, with the container image named by the target's `smoke_image`. The `matrix` job
emits the list and the `smoke` job runs `scripts/test-repo.sh` in that container (the arm64
entries run on `ubuntu-24.04-arm`, so the container is native). The script installs `volucer`,
both plugin flavours and every PHP 8.5 extension package from `repo.volucer.dev`, then serves
a request through each plugin and asserts the response: `PHP_ZTS` reports the flavour's
threading model and every extension is loaded. The two flavours are found through the
`threading` field of the installed `plugin.toml`, not from an assumed directory name, because
the plugin directory is `php-8.5` on the RPM NTS package and `php-8.5-nts` on Ubuntu/Debian
and Alpine.

Adding or dropping a release in the smoke test is therefore a change to `targets.yml` alone:
`releases:` drives the matrix, together with `smoke_repo`/`smoke_image` (templates expanded
with `{release}`, or per-release mappings such as openSUSE's). A new distribution or release
in the repositories also needs its `REPO_MAP` entry in `obs/mirror/volucer-repo-publish.py`.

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
guarantee about content or uptime, and it republishes a rebuilt package under the same file
name. We therefore serve `https://repo.volucer.dev/` ourselves from a content-addressed,
signed, atomically published tree.

**Layout.** `<family>/<release>/` is one repository (`ubuntu/24.04`, `opensuse/leap/16.1`,
`el/9`, ...); `REPO_MAP` in `obs/mirror/volucer-repo-publish.py` maps OBS's build-system names
onto those paths.

```text
<repo>/pool/sha256/<xx>/<sha256>/<file>    packages, addressed by the hash of the bytes
<repo>/Packages, Packages.gz, by-hash/...  DEB index (by-hash/SHA256 and /SHA512)
<repo>/Release, InRelease, Release.gpg, Release.key
<repo>/repodata/repomd.xml, <sha256>-primary.xml.gz, ..., repomd.xml.asc, repomd.xml.key
alpine/<release>/<arch>/                   APK repository
volucer.asc                                the signing key, one file for every repository
```

- **Content-addressed packages.** A package lives under the sha256 of the exact bytes served,
  so a URL never changes its content and nginx marks the pool `immutable`. OBS rebuilds a
  package in place when its sources change and the version/release stays the same; on our
  mirror that just produces a new directory, and the metadata points at it. (Alpine packages
  are the exception: `apk` indexes carry no path, so they keep their name and a rebuild has to
  bump `pkgrel`. The publish helper logs a warning when an APK's bytes changed under the same
  name, and APKs are cached for an hour rather than forever so such a rebuild still reaches
  clients.)
- **We sign everything.** Metadata is generated here, not copied from OBS: `apt-ftparchive
  packages` over the staged pool, `Release` with `Acquire-By-Hash: yes`, `InRelease` clearsigned;
  `createrepo_c` for RPM, `repomd.xml` detached-signed. RPM packages are re-signed with
  `rpm --addsign` so no OBS signature is left on a file whose name or URL we changed. One key
  (`Volucer Repository Signing Key <repo@volucer.dev>`) covers both formats. Alpine stays
  signed by abuild in CI; the host verifies the signature and every `C:` checksum and `S:` size
  against `APKINDEX.tar.gz` instead of re-signing.
- **Atomic publication.** `/var/srv/volucer-repo` is what nginx serves. A publish builds a
  complete new tree in `/var/srv/volucer-repo.staging` (hardlinking unchanged files, writing new
  metadata), verifies every signature and checksum, copies the previous generation over, and
  exchanges the two directories with `renameat2(RENAME_EXCHANGE)` — one atomic rename on XFS.
  Clients see the old tree or the new one, never a mix, and an in-flight download keeps its open
  file. A publish that fails verifies nothing and leaves the live tree untouched.
- **Two generations.** The tree holds the files the current metadata references plus those the
  previous metadata referenced, so a client that resolved metadata just before a swap can still
  download everything it points at (the same idea as `rsync --delay-updates` on mirrors).
  Anything older is dropped. `by-hash/`, `repodata/<sha256>-*` and the pool all work this way.
- **No churn when nothing changed.** Metadata is reused (its signatures too) when the package
  set is byte-identical, and the swap is skipped when the staged tree has the same files and
  inodes as the live one, so an unchanged repository keeps its `InRelease`, `repomd.xml` and
  mtimes.
- **Only runtime packages.** Debug symbols (`*-debuginfo`, `*-debugsource`, `*-dbgsym`,
  `*.ddeb`), source packages (`src/`, `.src.rpm`, `.dsc`, `Sources`) and the build-only
  `rust-toolchain` / `volucer-packaging-scripts` are skipped. OBS metadata still lists them, as
  on the openSUSE mirrors which strip debuginfo; the regenerated `Packages`/`primary.xml` list
  only what is in the pool.
- **What triggers it.** `/usr/local/sbin/volucer-repo-publish.py sync` (from `obs/mirror/`) runs
  from `volucer-repo-sync.timer` every 15 minutes. It lists the published files through the
  authenticated OBS published API (`api.opensuse.org/published/home:sailantis/...`, the only
  official per-project listing; credentials in `/etc/volucer-repo/obs-auth`, root-only), reads
  the upstream checksums from the published metadata (`primary.xml.gz`, `Packages`; OBS uses
  sha256 on some repositories and sha512 on the openSUSE ones), and downloads from the openSUSE
  CDN (`downloadcontent.opensuse.org`), falling back to the API. The API is slow (about 10 s per
  listing), so listings and downloads run in parallel.
- **Alpine.** `.github/workflows/alpine.yml` rsyncs the APK repository into
  `/var/srv/volucer-repo.incoming` and runs `volucer-repo-publish.py alpine 3.23 <arch>` over
  SSH; the deploy key is restricted to that rrsync plus that one command. The two paths share
  `/run/volucer-repo-publish.lock`, so a CI upload never races the timer.
- **Signing key.** `/etc/volucer-repo/signing/` (root-only) holds the GNUPGHOME, a 32-byte
  passphrase, the fingerprint, the exported public key and an rpmdb with our public key
  imported. Key: RSA 4096, valid 3 years from creation, created 2026-12-28,
  fingerprint `3A2BEE8B01DD1A61A3C372C3EE7A98E12F5AC17C`. Everything is root-only because the
  publish runs as root from the systemd timer; nginx only reads the published tree.

`volucer-repo-publish.py check` verifies the live tree (signatures, checksums, by-hash files,
pool addresses) and exits non-zero on any mismatch; it is useful before and after a key
rotation or a manual intervention.

**On the host.** These files from `obs/mirror/` belong in `/usr/local/sbin/` (root, 0755) and
`/etc/systemd/system/`:

```text
/usr/local/sbin/volucer-repo-publish.py    sync + alpine + check
/usr/local/sbin/volucer-apk-deploy         forced command of the Alpine deploy key
/usr/local/sbin/volucer-apk-publish        started as root through sudo by the above
/usr/local/sbin/volucer-repo-sync.service  runs `volucer-repo-publish.py sync`
/usr/local/sbin/volucer-repo-sync.timer    every 15 minutes
/etc/nginx/sites-available/volucer-repo    nginx site (cache rules)
```

State and keys live outside the served tree: `/var/srv/volucer-repo.cache/` (root-only:
`state.json` with the current generation, `repos.json` and `rpmsign.json` so unchanged
metadata and RPM signatures are reused instead of regenerated), `/etc/volucer-repo/signing/`
(signing key, passphrase, fingerprint, public key, rpmdb) and `/etc/volucer-repo/alpine-rsa.pub`
(the abuild key the APKs are signed with). `/var/srv/volucer-repo.incoming` is the rrsync
target; `/var/srv/volucer-repo.staging` exists only while a publish runs.

The Alpine deploy key (`deploy@`) is restricted to
`command="/usr/local/sbin/volucer-apk-deploy"`, which accepts two things only: `rsync
--server ...` (handed to `rrsync -wo /var/srv/volucer-repo.incoming`) and `publish-alpine
<release> <arch>` (handed to `volucer-apk-publish` as root through
`/etc/sudoers.d/volucer-apk`). Both arguments are validated by pattern before anything runs.

**Switching keys.** The first publish with our key replaced the OBS key files, so a client that
still trusts the OBS project key has to import ours once
(`/etc/apt/keyrings/volucer.asc`, `RPM-GPG-KEY-volucer`) before its next `apt update` / `dnf
makecache` / `zypper refresh`. Nothing is published to anyone else's key from here on.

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
  distribution or in this repository, so installing the PHP plugin packages needs `epel-release`
  first (`volucer` itself installs without it).
  `php8.5-memcached` additionally links `libmemcached.so.11`, which on EL 9 is in CRB
  (`dnf config-manager --set-enabled crb`); without it only the memcached extension fails to
  install, every other package resolves.

## Layout

```text
targets.yml                         smoke-test targets: distro x release x arch -> repo, image
scripts/
  assemble-distro-sdk.sh            stage a UnixDevel SDK from a distro's php-config
  package-plugin.sh                 build module/host and assemble a plugin package
  make-vendor-tarball.sh            vendor a Rust workspace into vendor.tar.gz for OBS
  gen-pecl.py                       regenerate the 11 PECL OBS packages from one table
  bump-release.py                   bump every version pin of volucer / volucer-php-plugin to a
                                    release tag (OBS recipes, changelogs, Alpine APKBUILD)
  smoke-matrix.py                   derive the smoke-test job matrix (repos, images, arches)
                                    from targets.yml
  check-php.py                      compare PHP pins with php.net and packages.sury.org, diff
                                    Sury patch series; emits the plan php-watch.yml dispatches
  bump-php.py                       apply an auto-eligible PHP plan (pins, changelogs,
                                    Alpine checksum, sury-patch-series.json)
  php_sources.py                    shared php.net / Sury helpers for the two PHP scripts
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
  mirror/
    volucer-repo-publish.py         content-addressed, signed, atomically swapped mirror
                                    publisher (sync | alpine | check)
    volucer-apk-deploy              forced command of the Alpine deploy key
    volucer-apk-publish             root wrapper the deploy key reaches through sudo
    volucer-repo-sync.service       systemd unit running `volucer-repo-publish.py sync`
    volucer-repo-sync.timer         every 15 minutes
    nginx-volucer-repo.conf         the repo.volucer.dev site and its cache rules
    index.html                      landing page served at /
alpine/
  php85-zts/                        the ZTS PHP 8.5 stack (APKBUILD, patches, fpm init/logrotate)
  volucer/                          volucer and volucer-openrc
  volucer-php-plugin/               volucer-php85-nts and volucer-php85-zts (the plugin's own
                                    version, independent of Volucer's)
  alpine-keys/volucer.rsa.pub       public abuild key the APK repository is signed with
.github/workflows/
  alpine.yml                        builds Alpine APKs for x86_64 and aarch64
  trigger-obs.yml                   triggers OBS rebuilds on tags/pushes
  upstream-release.yml              packages a new volucer / volucer-php-plugin release:
                                    bumps pins, uploads to OBS, pushes the commit
  php-watch.yml                     daily PHP pin check; dispatches php-release.yml for
                                    mechanical drift, otherwise opens the "PHP packaging
                                    drift" issue
  php-release.yml                   applies a mechanical PHP plan: bumps pins, uploads to
                                    OBS, pushes the commit
  smoke-test.yml                    derives its matrix from targets.yml, installs each
                                    repository's packages in a container and serves PHP
                                    through both plugin flavours
  tests.yml                         runs tests/test_packaging.py on pushes and pull requests
tests/
  test_packaging.py                 unit tests for the mirror publisher's swap/state/retry logic
                                    and the check-php / bump-release logic (no network)
```

The mirror layout is `<family>/<release>/`, e.g. `ubuntu/24.04/`, `opensuse/leap/16.1/`,
`sles/16.0/`, `el/9/`, `alpine/3.23/`; `REPO_MAP` in `obs/mirror/volucer-repo-publish.py` does
the mapping from OBS repository names.
