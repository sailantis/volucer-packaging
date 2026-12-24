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
Version:        0.10.0~rc.3
Release:        3%{?dist}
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

Requires:       volucer >= %{version}
Requires:       php%{php_fullver}-common

%description
The Volucer PHP %{php_ver} plugin for the %{flavour} threading model. It installs the
loadable module, its manifest and (for NTS) the isolated host executable into
%{_prefix}/lib/volucer/plugins/php-%{php_fullver}.

%prep
%autosetup -n volucer-php-plugin-%{version} -a1
mkdir -p .cargo
# volucer-module and volucer-worker are git dependencies (volucer tag v0.10.0-rc.3);
# cargo needs a source replacement entry for that git source as well as crates.io.
cat > .cargo/config.toml <<'CFG'
[source.crates-io]
replace-with = "vendored-sources"

[source."git+https://github.com/sailantis/volucer?tag=v0.10.0-rc.3"]
git = "https://github.com/sailantis/volucer"
tag = "v0.10.0-rc.3"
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
* Thu Dec 24 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.3-3
- Own the plugin directories so SUSE's check-filelist does not reject the package
- Build-require patchelf and replace the build-time SDK path in RUNPATH with $ORIGIN

* Thu Dec 24 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.3-2
- Build-require the OpenSSL, SQLite, zlib and Oniguruma development packages
  the plugin links alongside the shared PHP engine

* Mon Dec 21 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.3-1
- Initial package
