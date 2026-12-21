# The ZTS PHP stack: the flavour no distribution or Ondrej/Remi repository ships.
#
# Same source and SAPI/extension list as ..\php-nts\php-nts.spec, with --enable-zts and the -zts
# namespace so it never collides with the distro's NTS packages:
#
#   /etc/php/<version>-zts/{cli,fpm,cgi,apache2,mods-available,conf.d}
#   /usr/bin/php<version>-zts, /usr/sbin/php-fpm<version>-zts, /usr/bin/php-cgi<version>-zts
#   /usr/lib64/php/<zend-api>-zts/  (extensions)
#   /usr/lib64/libphp<version>-zts.so (shared engine beside the Volucer module)
#
# The Volucer ZTS plugin package links this engine and ships libphp.so beside volucer_php.so.

%global php_version 8.5
%global php_short 85
%global php_dir /etc/php/%{php_version}-zts

Name:           php%{php_short}-zts
Version:        @PHP_VERSION@
Release:        1%{?dist}
Summary:        PHP %{php_version} (ZTS, embed, co-installable, Ondrej layout)

License:        PHP-3.01
URL:            https://www.php.net/
Source0:        php-%{version}.tar.xz

BuildRequires:  gcc gcc-c++ make autoconf bison re2c pkgconfig
BuildRequires:  libxml2-devel sqlite-devel oniguruma-devel libzip-devel libpng-devel openssl-devel
BuildRequires:  libcurl-devel libicu-devel gmp-devel zlib-devel libxslt-devel bzip2-devel

%description
A co-installable thread-safe (ZTS) PHP %{php_version} stack with the shared embed library,
CLI, FPM, CGI, Apache module and development files. Built for Volucer's embedded_language backend.

%package embed
Summary:        PHP %{php_version} ZTS shared embed engine
%description embed
libphp%{php_version}-zts.so for embedded_language and for building the Volucer ZTS module.

%package cli
Summary:        PHP %{php_version} ZTS command line interface
%description cli
The PHP %{php_version} ZTS CLI SAPI (php%{php_version}-zts).

%package fpm
Summary:        PHP %{php_version} ZTS FastCGI Process Manager
%description fpm
The PHP %{php_version} ZTS FPM SAPI and systemd unit php%{php_version}-zts-fpm.service.

%package cgi
Summary:        PHP %{php_version} ZTS CGI
%description cgi
The PHP %{php_version} ZTS CGI SAPI (FastCGI for Lighttpd and other web servers).

%package apache
Summary:        Apache module for PHP %{php_version} ZTS
%description apache
The Apache 2 module for PHP %{php_version} ZTS (threaded MPM).

%package devel
Summary:        PHP %{php_version} ZTS development files
%description devel
Headers, phpize%{php_version}-zts and php-config%{php_version}-zts.

%prep
%autosetup -n php-%{version}

%build
./configure \
    --prefix=%{_prefix} \
    --with-config-file-path=%{php_dir}/%{sapi_name} \
    --with-config-file-scan-dir=%{php_dir}/%{sapi_name}/conf.d \
    --enable-zts \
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

%files embed
%{_libdir}/libphp%{php_version}-zts.so*

%files cli
%{_bindir}/php%{php_version}-zts
%{php_dir}/cli

%files fpm
%{_sbindir}/php-fpm%{php_version}-zts
%{php_dir}/fpm

%files cgi
%{_bindir}/php-cgi%{php_version}-zts
%{php_dir}/cgi

%files devel
%{_bindir}/phpize%{php_version}-zts
%{_bindir}/php-config%{php_version}-zts
%{_includedir}/php/

%files apache
%{php_dir}/apache2
%{_libdir}/httpd/modules/libphp%{php_version}-zts.so

%changelog
* Thu Dec 21 2026 Sailantis <noreply@sailantis.dev> - @PHP_VERSION@-1
- Initial package
