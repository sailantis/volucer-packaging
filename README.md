# volucer-packaging

Distribution packaging for [Volucer](https://github.com/sailantis/volucer) and its PHP plugin
(`volucer-php-plugin`).

This repository is the single home for:

- Open Build Service recipes for deb and rpm distributions (Ubuntu, Debian, Fedora, openSUSE,
  AlmaLinux/Rocky);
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
| EL (AlmaLinux/Rocky 9) | our `php8.5-*` NTS packages | our `php8.5-zts-*` packages |
| Alpine | Alpine `php85`/`php83` (native layout) | optional `php85-zts` APK |

NTS follows Ondřej's structure (`/etc/php/8.5/...`, `php8.5-cli`, `php8.5-fpm`, ...).
ZTS is the same structure with a `-zts` suffix (`/etc/php/8.5-zts/...`, `php8.5-zts-*`,
`/usr/lib/php/<zend-api>-zts`). Alpine keeps its native `php85` layout.

Remi's repository (`/opt/remi/php85`) is not used as a dependency or path model.

## Repositories and URLs

OBS publishes signed APT and DNF repositories under `download.opensuse.org`:

```text
https://download.opensuse.org/repositories/home:/<obs-user>:/volucer/xUbuntu_24.04/
https://download.opensuse.org/repositories/home:/<obs-user>:/volucer/Fedora_43/
https://download.opensuse.org/repositories/home:/<obs-user>:/volucer/openSUSE_Tumbleweed/
https://download.opensuse.org/repositories/home:/<obs-user>:/volucer/EL_9/
```

A `volucer-release` package (deb/rpm) installs the repository file and GPG keyring pointing at
`REPO_BASE_URL` in `targets.yml`. A CDN mirror behind a custom domain (for example
`https://repo.volucer.dev/`) can be added later by syncing the published OBS trees; APT/DNF
metadata is portable, so only the repository config and DNS change.

Alpine APKs are built in GitHub Actions and can be hosted on GitHub Pages or a CDN under a
custom domain such as `https://apk.volucer.dev/`.

## Layout

```text
targets.yml                         distro x release x arch x php version x flavour matrix
scripts/
  assemble-distro-sdk.sh            stage a UnixDevel SDK from a distro's php-config
  package-plugin.sh                 build module/host and assemble a plugin package
obs/
  project/                          OBS project metadata (DoD repositories, constraints)
  packages/
    volucer/                        server package: spec, debian/, systemd unit
    php-nts/                        Ondřej-style NTS PHP for targets without an upstream source
    php-zts/                        ZTS PHP stack (embed, cli, fpm, cgi, apache, dev, extensions)
    volucer-php-plugin/             plugin package built against NTS or ZTS PHP
alpine/
  APKBUILD                          volucer, volucer-php85-nts and optional php85-zts
.github/workflows/
  alpine.yml                        builds Alpine APKs for x86_64 and aarch64
  trigger-obs.yml                   triggers OBS rebuilds on tags/pushes
  smoke-test.yml                    installs packages per distro/arch in containers
```
