# Volucer PHP plugin packages (rpm), NTS and ZTS flavours.
#
# The package directory is installed under /usr/lib/volucer/plugins/php-<major.minor>-<flavour>/.
# NTS packages depend on the target's PHP (Ondrej-style php8.5-cli/fpm/embed on Fedora/openSUSE/EL,
# distro PHP on openSUSE/Fedora when the branch matches, or Ondrej's packages on Debian/Ubuntu).
# ZTS packages depend on our own php8.5-zts-* stack.

%global php_major 8.5
%global php_short 85
%global flavour nts

Name:           volucer-php%{php_short}-%{flavour}
Version:        @VOLUCER_VERSION@
Release:        1%{?dist}
Summary:        Volucer PHP %{php_major} plugin (%{flavour})

License:        MIT
URL:            https://github.com/sailantis/volucer-php-plugin
Source0:        volucer-php-plugin-%{version}.tar.gz

BuildRequires:  rustup
BuildRequires:  cargo
BuildRequires:  gcc gcc-c++ make
BuildRequires:  glibc-devel
BuildRequires:  php%{php_short}-devel
BuildRequires:  php%{php_short}-embed

Requires:       volucer >= %{version}
Requires:       php%{php_short}-cli
BuildRequires:  volucer-packaging-scripts

%description
The Volucer PHP %{php_major} plugin for the %{flavour} threading model.  It installs the
loadable module, its manifest and (for NTS) the isolated host executable into
%{_prefix}/lib/volucer/plugins/php-%{php_major}-%{flavour}.

%prep
%autosetup -n volucer-php-plugin-%{version}

%build
bash /usr/share/volucer-packaging/scripts/assemble-distro-sdk.sh \
    --php-config php-config%{php_short} --dest %{_builddir}/php-sdk-%{php_major}
bash /usr/share/volucer-packaging/scripts/package-plugin.sh --src "$PWD" \
    --sdk %{_builddir}/php-sdk-%{php_major} \
    --out %{buildroot}%{_prefix}/lib/volucer/plugins/php-%{php_major}-%{flavour} \
    --flavour %{flavour}

%files
%{_prefix}/lib/volucer/plugins/php-%{php_major}-%{flavour}

%changelog
* Thu Dec 21 2026 Sailantis <noreply@sailantis.dev> - @VOLUCER_VERSION@-1
- Initial package
