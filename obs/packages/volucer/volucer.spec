# The Volucer server package (rpm).
#
# Built with our own rust-toolchain package: the distributions in this project ship Rust older
# than the 1.88 MSRV in Volucer's Cargo.toml, and the public OBS has no cargo_vendor service,
# so the crates are vendored in vendor.tar.gz committed beside this spec.

%global debug_package %{nil}

Name:           volucer
Version:        0.11.0~rc.2
Release:        1%{?dist}
Summary:        Cross-platform application server for PHP, Python, Ruby and more
License:        MIT
URL:            https://github.com/sailantis/volucer
Source0:        volucer-%{version}.tar.gz
Source1:        vendor.tar.gz

BuildRequires:  rust-toolchain
BuildRequires:  gcc gcc-c++
BuildRequires:  make cmake
BuildRequires:  nasm
BuildRequires:  systemd-rpm-macros

Requires:       ca-certificates

%description
Volucer is a single binary application server: HTTP listener, routing, TLS with ACME,
static files, process supervision, and embedded PHP (ZTS) or preforked NTS workers.

%prep
%autosetup -n volucer-%{version} -a1
mkdir -p .cargo
cat > .cargo/config.toml <<'CFG'
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "vendor"
CFG

%build
export PATH=/usr/lib/rust-1.99.1/bin:$PATH
export CARGO_HOME=%{_builddir}/cargo-home
export CARGO_NET_OFFLINE=true
cargo build --release --locked -p volucer --features http3

%install
install -Dm755 target/release/volucer %{buildroot}%{_bindir}/volucer
install -Dm644 packaging/systemd/volucer.service %{buildroot}%{_unitdir}/volucer.service
sed -i 's#/usr/local/bin/volucer#%{_bindir}/volucer#g' %{buildroot}%{_unitdir}/volucer.service
install -d %{buildroot}%{_sysconfdir}/volucer
install -d %{buildroot}%{_prefix}/lib/volucer/plugins

%pre
if command -v groupadd >/dev/null 2>&1 && command -v useradd >/dev/null 2>&1; then
    getent group volucer >/dev/null || groupadd -r volucer
    getent passwd volucer >/dev/null || useradd -r -g volucer -d /var/lib/volucer -s /sbin/nologin -c "Volucer server" volucer
fi

%post
%if 0%{?systemd_requires}
%systemd_post volucer.service
%endif

%preun
%if 0%{?systemd_requires}
%systemd_preun volucer.service
%endif

%postun
%if 0%{?systemd_requires}
%systemd_postun_with_restart volucer.service
%endif

%files
%{_bindir}/volucer
%{_unitdir}/volucer.service
%dir %{_sysconfdir}/volucer
%dir %{_prefix}/lib/volucer
%dir %{_prefix}/lib/volucer/plugins

%changelog
* Sat Jan 02 2027 Sailantis <noreply@sailantis.dev> - 0.11.0~rc.2-1
- Update to 0.11.0-rc.2

* Fri Jan 01 2027 Sailantis <noreply@sailantis.dev> - 0.11.0~rc.1-1
- Update to 0.11.0-rc.1

* Wed Dec 30 2026 Sailantis <noreply@sailantis.dev> - 0.10.0-1
- Update to 0.10.0

* Sun Dec 27 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.7-1
- Update to 0.10.0-rc.7

* Mon Dec 21 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.3-1
- Initial package
