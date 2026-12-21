# The Volucer server package (rpm).

%global debug_package %{nil}
%global _build_id_links none

Name:           volucer
Version:        @VOLUCER_VERSION@
Release:        1%{?dist}
Summary:        Cross-platform application server for PHP, Python, Ruby and more
License:        MIT
URL:            https://github.com/sailantis/volucer
Source0:        %{name}-%{version}.tar.gz

BuildRequires:  rustup
BuildRequires:  cargo
BuildRequires:  gcc gcc-c++ make cmake
BuildRequires:  nasm
BuildRequires:  openssl-devel
BuildRequires:  systemd-rpm-macros

Requires:       ca-certificates

%description
Volucer is a single binary application server: HTTP listener, routing, TLS with ACME,
static files, process supervision, and embedded PHP (ZTS) or preforked NTS workers.

%prep
%autosetup -n volucer-%{version}
# Sources are vendored by the OBS cargo source service; the build is offline.
%if 0%{?suse_version}
mkdir -p %{_builddir}/vendor
%endif

%build
export CARGO_HOME=%{_builddir}/cargo-home
cargo build --release --locked -p volucer --features http3
install -Dm755 target/release/volucer %{buildroot}%{_bindir}/volucer
install -Dm644 packaging/systemd/volucer.service %{buildroot}%{_unitdir}/volucer.service

%post
%systemd_post volucer.service

%preun
%systemd_preun volucer.service

%postun
%systemd_postun_with_restart volucer.service

%files
%{_bindir}/volucer
%{_unitdir}/volucer.service
%dir %{_sysconfdir}/volucer
%dir %{_prefix}/lib/volucer
%dir %{_prefix}/lib/volucer/plugins

%changelog
* Thu Dec 21 2026 Sailantis <noreply@sailantis.dev> - @VOLUCER_VERSION@-1
- Initial package
