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

The packaging follows one principle: **use the distribution's own PHP where it already ships
the required version; everywhere else, provide our own co-installable packages in Ondřej
Surý's layout; and always build the ZTS flavour ourselves.**

| Family | NTS source | ZTS source |
|---|---|---|
| Ubuntu | `packages.sury.org/php` / `ppa:ondrej/php` | our `php8.5-zts-*` packages |
| Debian | `packages.sury.org/php` | our `php8.5-zts-*` packages |
| Fedora | distro PHP when its branch matches; our `php8.5-*` NTS packages otherwise | our `php8.5-zts-*` packages |
| openSUSE | distro PHP when its branch matches; our `php8.5-*` NTS packages otherwise | our `php8.5-zts-*` packages |
| SLES 16.0/16.1 | distro PHP when its branch matches; our `php8.5-*` NTS packages otherwise | our `php8.5-zts-*` packages |
| EL (AlmaLinux/Rocky 9) | our `php8.5-*` NTS packages | our `php8.5-zts-*` packages |
| Alpine | Alpine `php85`/`php83` (native layout) | optional `php85-zts` APK |

NTS follows Ondřej's structure (`/etc/php/8.5/...`, `php8.5-cli`, `php8.5-fpm`, ...).
ZTS is the same structure with a `-zts` suffix (`/etc/php/8.5-zts/...`, `php8.5-zts-*`,
`/usr/lib/php/<zend-api>-zts`). Alpine keeps its native `php85` layout.

Remi's repository (`/opt/remi/php85`) is not used as a dependency or path model.

## OBS project and repositories

Everything is built in **one OBS project, the maintainer's home project `home:sailantis`**,
with one repository per distribution. A project can hold any number of repositories; each
publishes its own signed APT/DNF tree under the same project URL, and packages in the project can
depend on each other (the plugin's PHP build dependencies resolve against the `php-zts` packages
built here).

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
| `php-nts` | our Ondřej-layout NTS PHP stack | Fedora, openSUSE, SLES 16, EL (where the distro lacks the branch; Ubuntu/Debian use Ondřej's packages) |
| `php-zts` | our ZTS PHP stack (embed, cli, fpm, cgi, apache, dev, extensions) | all |

Ubuntu/Debian NTS PHP comes from `packages.sury.org/php` (or `ppa:ondrej/php`). That is an
external repository, not an OBS project, and a regular OBS account cannot add a
Download-on-Demand repository to its project (OBS requires admin rights for `<download>`
metadata). The Ubuntu/Debian NTS branch is therefore either built here as our own `php-nts`
packages or consumed from `packages.sury.org` once the OBS admins register it for the instance.
No Remi repository is used.

OBS publishes signed APT and DNF repositories under `download.opensuse.org`:

```text
https://download.opensuse.org/repositories/home:/sailantis/xUbuntu_24.04/
https://download.opensuse.org/repositories/home:/sailantis/Fedora_43/
https://download.opensuse.org/repositories/home:/sailantis/openSUSE_Tumbleweed/
https://download.opensuse.org/repositories/home:/sailantis/SLE_16.1/
https://download.opensuse.org/repositories/home:/sailantis/EL_9/
```

A `volucer-release` package (deb/rpm) installs the repository file and GPG keyring pointing at
`REPO_BASE_URL` in `targets.yml`. A CDN mirror behind a custom domain (for example
`https://repo.volucer.dev/`) can be added later by syncing the published OBS trees; APT/DNF
metadata is portable, so only the repository config and DNS change.

Alpine APKs are built in GitHub Actions and can be hosted on GitHub Pages or a CDN under a
custom domain such as `https://apk.volucer.dev/`.

## OBS build mechanics

The public OBS instance has no `cargo_vendor`/`cargo-packaging` services and build-time services
run without network access, so the Rust packages are built this way:

- `_service` uses `tar_scm` (server-side) against the GitHub release tag and `recompress` to
  produce `<name>-<version>.tar.gz`.
- `vendor.tar.gz` is generated by `scripts/make-vendor-tarball.sh` and committed to the OBS
  package (not to git) beside the spec. `scripts/make-vendor-tarball.sh
  https://github.com/sailantis/volucer.git v0.10.0-rc.3 vendor.tar.gz`.
- `rust-toolchain` downloads the official rustc/cargo/rust-std 1.99.1 tarballs for x86_64 and
  aarch64 and installs them under `/usr/lib/rust-1.99.1`; the other packages put that `bin`
  directory on `PATH` and build with `CARGO_NET_OFFLINE=true`.
- Debian recipes use a `.dsc` file with `DEBTRANSFORM-TAR` plus flat `debian.control` /
  `debian.rules` / `debian.changelog` files at the package root; the recipe is copied into
  `debian/` by `debtransform` and the build sees `../SOURCES/` for the extra tarballs.

## Layout

```text
targets.yml                         distro x release x arch x php version x flavour matrix
scripts/
  assemble-distro-sdk.sh            stage a UnixDevel SDK from a distro's php-config
  package-plugin.sh                 build module/host and assemble a plugin package
  make-vendor-tarball.sh            vendor a Rust workspace into vendor.tar.gz for OBS
obs/
  project/                          OBS project metadata (DoD repositories, constraints)
  packages/
    rust-toolchain/                 Rust 1.99.1 toolchain (static.rust-lang.org) for build jobs
    volucer/                        server package: spec, debian/, systemd unit
    php-nts/                        Ondřej-style NTS PHP for targets without an upstream source
    php-zts/                        ZTS PHP stack (embed, cli, fpm, cgi, apache, dev, extensions)
    volucer-php-plugin/             plugin package built against NTS or ZTS PHP (per flavour/PHP branch)
alpine/
  APKBUILD                          volucer, volucer-php85-nts and optional php85-zts
.github/workflows/
  alpine.yml                        builds Alpine APKs for x86_64 and aarch64
  trigger-obs.yml                   triggers OBS rebuilds on tags/pushes
  smoke-test.yml                    installs packages per distro/arch in containers
```
