# Installs the shared packaging scripts for plugin builds inside OBS.
# The package is noarch and contains scripts/assemble-distro-sdk.sh and scripts/package-plugin.sh.

%global debug_package %{nil}

Name:           volucer-packaging-scripts
Version:        1.0.0
Release:        1%{?dist}
Summary:        Shared packaging scripts for Volucer PHP plugin builds
License:        MIT
URL:            https://github.com/sailantis/volucer-packaging
Source0:        volucer-packaging-scripts-%{version}.tar.gz
BuildArch:      noarch

%description
Shared scripts used by Volucer's OBS packages to stage a distro PHP SDK and assemble a plugin package.

%prep
%autosetup -n volucer-packaging-scripts-%{version}

%install
install -Dm755 scripts/assemble-distro-sdk.sh %{buildroot}%{_datadir}/volucer-packaging/scripts/assemble-distro-sdk.sh
install -Dm755 scripts/package-plugin.sh %{buildroot}%{_datadir}/volucer-packaging/scripts/package-plugin.sh

%files
%dir %{_datadir}/volucer-packaging
%dir %{_datadir}/volucer-packaging/scripts
%{_datadir}/volucer-packaging/scripts/assemble-distro-sdk.sh
%{_datadir}/volucer-packaging/scripts/package-plugin.sh

%changelog
* Mon Dec 28 2026 Sailantis <noreply@sailantis.dev> - 1.0.0-1
- Package the scripts with their own version instead of Volucer's: a Volucer release no longer
  bumps this package, so the plugin packages that build-require it are not rebuilt for nothing

* Sun Dec 27 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.7-1
- Update packaging scripts: strip the plugin binaries and rewrite SUMS over the final bytes

* Mon Dec 21 2026 Sailantis <noreply@sailantis.dev> - 0.10.0~rc.3-1
- Initial package
