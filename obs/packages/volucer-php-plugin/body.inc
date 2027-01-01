# Shared RPM spec body for the Volucer PHP plugin packages.
#
# The including <flavor>.spec defines:
#   php_fullver   8.5, 8.5-zts, 8.3, 8.3-zts   (package suffix and PHP config dir)
#   php_ver       8.5 / 8.3
#   flavour       nts / zts
#
# Builds against the PHP stack from this project (php<v>[-zts]-devel for php-config/phpize and
# libphp<v>[-zts]-embed for the shared engine the module links). The package directory is
# /usr/lib/volucer/plugins/php-<flavor>/ with plugin.toml, volucer_php.so, libphp.so (symlink to
# the shared engine) and, for NTS, volucer-php-host.

%global php_major %{php_ver}

Name:           volucer-php%{php_fullver}
# The plugin is released on its own schedule (volucer-php-plugin v0.1.0-rc.1), so this package
# carries the plugin's version, not Volucer's. The packages published before the split were
# 0.10.0~rc.7 with epoch 0; the epoch makes the lower plugin version an upgrade.
Epoch:          1
Version:        0.2.0~rc.2
Release:        1%{?dist}
Summary:        Volucer PHP %{php_ver} plugin (%{flavour})

License:        MIT
URL:            https://github.com/sailantis/volucer-php-plugin
Source0:        volucer-php-plugin-%{version}.tar.gz
Source1:        vendor.tar.gz

BuildRequires:  rust-toolchain
BuildRequires:  gcc gcc-c++ make
BuildRequires:  patchelf
BuildRequires:  php%{php_fullver}-devel
BuildRequires:  libphp%{php_fullver}-embed
BuildRequires:  volucer-packaging-scripts
# volucer-php-ffi links the shared engine together with -lssl -lcrypto -lsqlite3 -lz
# -lonig, and php*-devel does not pull in the -devel package of any of them.
%if 0%{?suse_version}
BuildRequires:  libopenssl-devel sqlite3-devel zlib-devel oniguruma-devel
%else
BuildRequires:  openssl-devel sqlite-devel zlib-devel oniguruma-devel
%endif

# The engine is a compatibility floor, not a lockstep version: v0.10.0-rc.5 is the first release
# with `volucer plugin verify` and the manifest's config_file field. A newer Volucer satisfies
# it, so bumping Volucer no longer forces this package to rebuild.
Requires:       volucer >= 0.10.0~rc.5
Requires:       php%{php_fullver}-common
# The module links the soname `libphp.so`, and every libphp*-embed and libapache2-mod-php*
# package provides it. Without naming the engine package, dnf is free to "satisfy" it with an
# Apache module (which installs libphp8.3.so under httpd's module directory), leaving the
# package's libphp.so symlink dangling.
Requires:       libphp%{php_fullver}-embed

%description
The Volucer PHP %{php_ver} plugin for the %{flavour} threading model. It installs the
loadable module, its manifest and (for NTS) the isolated host executable into
%{_prefix}/lib/volucer/plugins/php-%{php_fullver}.

%prep
%autosetup -n volucer-php-plugin-%{version} -a1
mkdir -p .cargo
# volucer-module and volucer-worker are git dependencies at the tag pinned in the plugin's
# Cargo.toml. Read it from there rather than repeating it: a plugin release may pin a newer
# Volucer, and a stale source-replacement key here fails the offline build.
volucer_tag=$(grep -m1 '^volucer-module = ' Cargo.toml | sed 's/.*tag = "//; s/".*//')
test -n "$volucer_tag"
cat > .cargo/config.toml <<CFG
[source.crates-io]
replace-with = "vendored-sources"

[source."git+https://github.com/sailantis/volucer?tag=${volucer_tag}"]
git = "https://github.com/sailantis/volucer"
tag = "${volucer_tag}"
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "vendor"
CFG

%build
export PATH=/usr/lib/rust-1.99.1/bin:$PATH
export CARGO_HOME=%{_builddir}/cargo-home
export CARGO_NET_OFFLINE=true
bash /usr/share/volucer-packaging/scripts/assemble-distro-sdk.sh \
    --php-config %{_bindir}/php-config%{php_fullver} --dest %{_builddir}/php-sdk-%{php_fullver}
bash /usr/share/volucer-packaging/scripts/package-plugin.sh --src "$PWD" \
    --sdk %{_builddir}/php-sdk-%{php_fullver} \
    --out %{buildroot}%{_prefix}/lib/volucer/plugins/php-%{php_fullver} \
    --php-config %{_bindir}/php-config%{php_fullver} \
    --flavour %{flavour}

%files
%dir %{_prefix}/lib/volucer
%dir %{_prefix}/lib/volucer/plugins
%{_prefix}/lib/volucer/plugins/php-%{php_fullver}

%changelog
* Fri Jan 01 2027 Sailantis <noreply@sailantis.dev> - 1:0.2.0~rc.2-1
- Update to 0.2.0-rc.2

* Fri Jan 01 2027 Sailantis <noreply@sailantis.dev> - 1:0.2.0~rc.1-1
- Update to 0.2.0-rc.1

* Wed Dec 30 2026 Sailantis <noreply@sailantis.dev> - 1:0.1.0-1
- Update to 0.1.0

* Mon Dec 28 2026 Sailantis <noreply@sailantis.dev> - 1:0.1.0~rc.1-1
- Version the package after the plugin release (v0.1.0-rc.1) instead of Volucer's; epoch 1
  upgrades over the published 0.10.0~rc.7
- Require volucer >= 0.10.0~rc.5 (the compatibility floor) rather than the package's own
  version, so a Volucer release no longer forces a plugin rebuild

* Sun Dec 27 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.7-1
- Build from the plugin v0.1.0-rc.1 tag (volucer-module and volucer-worker at v0.10.0-rc.5)
- Require libphp%{php_fullver}-embed by name: every embed and Apache package provides the
  libphp.so soname, and dnf otherwise picks libapache2-mod-php8.3, whose libphp8.3.so is in
  the httpd module directory and leaves this package's libphp.so symlink dangling

* Thu Dec 24 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.3-3
- Own the plugin directories so SUSE's check-filelist does not reject the package
- Build-require patchelf and replace the build-time SDK path in RUNPATH with $ORIGIN

* Thu Dec 24 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.3-2
- Build-require the OpenSSL, SQLite, zlib and Oniguruma development packages
  the plugin links alongside the shared PHP engine

* Mon Dec 21 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.3-1
- Initial package
