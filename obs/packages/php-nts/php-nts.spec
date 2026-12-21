# Ondrej-style NTS PHP packages for targets where the distro does not ship the required branch
# (Fedora/openSUSE/EL and any other target without an upstream co-installable source).
#
# Layout mirrors packages.sury.org/php:
#   /etc/php/<version>/{cli,fpm,cgi,apache2,mods-available,conf.d}
#   /usr/bin/php<version>, /usr/sbin/php-fpm<version>, /usr/bin/php-cgi<version>
#   /usr/bin/phpize<version>, /usr/bin/php-config<version>
#   /usr/lib64/php/<zend-api>/  (extensions)
#   /usr/lib64/libphp<version>.so (embed library)
#
# The ZTS counterpart lives in ..\php-zts\php-zts.spec and shares the same SAPI/extension list.

%global php_version 8.5
%global php_short 85
%global php_dir /etc/php/%{php_version}

Name:           php%{php_short}
Version:        @PHP_VERSION@
Release:        1%{?dist}
Summary:        PHP %{php_version} (NTS, co-installable, Ondrej layout)

License:        PHP-3.01
URL:            https://www.php.net/
Source0:        php-%{version}.tar.xz

BuildRequires:  gcc gcc-c++ make autoconf bison re2c pkgconfig
BuildRequires:  libxml2-devel sqlite-devel oniguruma-devel libzip-devel libpng-devel openssl-devel
BuildRequires:  libcurl-devel libicu-devel gmp-devel zlib-devel libxslt-devel bzip2-devel

%description
A co-installable NTS PHP %{php_version} runtime in the layout used by packages.sury.org/php.
The distro's own PHP packages are not replaced; this package installs under /etc/php/%{php_version}
and %{_prefix}/bin/php%{php_version}.

%package cli
Summary:        PHP %{php_version} command line interface
%description cli
The PHP %{php_version} CLI SAPI.

%package fpm
Summary:        PHP %{php_version} FastCGI Process Manager
%description fpm
The PHP %{php_version} FPM SAPI and systemd unit php%{php_version}-fpm.service.

%package cgi
Summary:        PHP %{php_version} CGI
%description cgi
The PHP %{php_version} CGI SAPI.

%package embed
Summary:        PHP %{php_version} embed library
%description embed
The shared embed library (libphp%{php_version}.so) for applications that embed PHP.

%package devel
Summary:        PHP %{php_version} development files
%description devel
Headers, phpize%{php_version} and php-config%{php_version}.

%package apache
Summary:        Apache module for PHP %{php_version}
%description apache
The Apache 2 module for PHP %{php_version} (prefork MPM for NTS).

%prep
%autosetup -n php-%{version}

%build
./configure \
    --prefix=%{_prefix} \
    --with-config-file-path=%{php_dir}/%{sapi_name} \
    --with-config-file-scan-dir=%{php_dir}/%{sapi_name}/conf.d \
    --disable-zts \
    --enable-embed=shared \
    --enable-cli \
    --enable-fpm \
    --enable-cgi \
    --enable-apache2handler \
    --enable-opcache \
    --enable-mbstring \
    --enable-bcmath \
    --enable-exif \
    --enable-pcntl \
    --enable-posix \
    --enable-soap \
    --enable-sockets \
    --enable-sysvsem \
    --enable-sysvshm \
    --enable-sysvmsg \
    --enable-pdo \
    --with-pdo-sqlite \
    --with-pdo-mysql=mysqlnd \
    --with-pdo-pgsql \
    --with-mysqli=mysqlnd \
    --with-curl \
    --with-openssl \
    --with-zlib \
    --with-bz2 \
    --with-gd \
    --with-iconv \
    --with-intl \
    --with-sodium \
    --with-xsl \
    --with-zip
%make_build

%install
make install INSTALL_ROOT=%{buildroot}
mkdir -p %{buildroot}%{php_dir}/{cli,fpm,cgi,apache2,mods-available,conf.d}
install -Dm644 php.ini-production %{buildroot}%{php_dir}/php.ini

%files cli
%{_bindir}/php%{php_version}
%{php_dir}/cli

%files fpm
%{_sbindir}/php-fpm%{php_version}
%{php_dir}/fpm

%files cgi
%{_bindir}/php-cgi%{php_version}
%{php_dir}/cgi

%files embed
%{_libdir}/libphp%{php_version}.so*

%files devel
%{_bindir}/phpize%{php_version}
%{_bindir}/php-config%{php_version}
%{_includedir}/php/

%files apache
%{php_dir}/apache2
%{_libdir}/httpd/modules/libphp%{php_version}.so

%changelog
* Thu Dec 21 2026 Sailantis <noreply@sailantis.dev> - @PHP_VERSION@-1
- Initial package
