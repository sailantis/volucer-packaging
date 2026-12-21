# Installs the shared packaging scripts for plugin builds inside OBS.
# The package is noarch and contains scripts/assemble-distro-sdk.sh and scripts/package-plugin.sh.

%global debug_package %{nil}

Name:           volucer-packaging-scripts
Version:        @VOLUCER_VERSION@
Release:        1%{?dist}
Summary:        Shared packaging scripts for Volucer PHP plugin builds
License:        MIT
URL:            https://github.com/sailantis/volucer-packaging
BuildArch:      noarch
Source0:        volucer-packaging-%{version}.tar.gz

%description
Shared scripts used by Volucer's OBS packages to stage a distro PHP SDK and assemble a plugin package.

%prep
%autosetup -n volucer-packaging-%{version}

%install
install -Dm755 scripts/assemble-distro-sdk.sh %{buildroot}%{_datadir}/volucer-packaging/scripts/assemble-distro-sdk.sh
install -Dm755 scripts/package-plugin.sh %{buildroot}%{_datadir}/volucer-packaging/scripts/package-plugin.sh

%files
%{_datadir}/volucer-packaging/scripts/
