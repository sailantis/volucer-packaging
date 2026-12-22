# The Rust toolchain Volucer is built with (rustc, cargo and the standard library).
#
# Ubuntu 22.04/24.04, Debian 12/13 and EL 9 ship a Rust older than the 1.88 MSRV in Volucer's
# Cargo.toml, and the public OBS has no cargo_vendor/cargo-packaging services. This package
# installs the official static Linux toolchain from static.rust-lang.org under
# /usr/lib/rust-<version> so build jobs can put its bin directory on PATH. It installs no
# /usr/bin symlinks and does not conflict with a distribution rustc.

%global rt_version 1.99.1
%global rt_libdir %{_prefix}/lib/rust-%{rt_version}

%ifarch x86_64
%global rt_triple x86_64-unknown-linux-gnu
%endif
%ifarch aarch64
%global rt_triple aarch64-unknown-linux-gnu
%endif

%global debug_package %{nil}
%define __strip /bin/true
%define __os_install_post %{nil}

Name:           rust-toolchain
Version:        %{rt_version}
Release:        1%{?dist}
Summary:        Rust %{rt_version} toolchain for building Volucer
License:        MIT OR Apache-2.0
URL:            https://www.rust-lang.org/
Source0:        rustc-%{rt_version}-%{rt_triple}.tar.xz
Source1:        cargo-%{rt_version}-%{rt_triple}.tar.xz
Source2:        rust-std-%{rt_version}-%{rt_triple}.tar.xz

%description
The official Rust %{rt_version} toolchain (rustc, cargo and the standard library) for the
build architecture. Installed under %{rt_libdir}; nothing is placed on the default PATH.

%prep
# Prebuilt binaries; unpacked and installed in the build section.

%build
true

%install
set -e
work=%{_builddir}/rust-toolchain-%{version}
rm -rf "$work"
mkdir -p "$work"
for n in rustc cargo rust-std; do
    mkdir -p "$work/$n"
    tar -xJf %{_sourcedir}/$n-%{rt_version}-%{rt_triple}.tar.xz -C "$work/$n" --strip-components=1
    bash "$work/$n/install.sh" --destdir=%{buildroot} --prefix=%{rt_libdir} --disable-ldconfig
done
# The shared libraries in the toolchain tarball lack the executable bit; rpm's ELF dependency
# generator (el9) only emits Provides for executable shared objects, so restore it.
find %{buildroot}%{rt_libdir} -type f \( -name '*.so' -o -name '*.so.*' \) -exec chmod 0755 {} +
# The installer manifest records the buildroot path; it and the rustup-style uninstaller are
# not useful inside a distribution package.
rm -f %{buildroot}%{rt_libdir}/lib/rustlib/install.log \
      %{buildroot}%{rt_libdir}/lib/rustlib/manifest-* \
      %{buildroot}%{rt_libdir}/lib/rustlib/uninstall.sh

%check
true

%files
%{rt_libdir}

%changelog
* Mon Dec 21 2026 Sailantis <noreply@sailantis.dev> - 1.99.1-1
- Initial package
