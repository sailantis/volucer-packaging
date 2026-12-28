# Shared RPM spec body for the Volucer PECL package swoole.
#
# The including <flavor>.spec defines:
#   php_ver        8.5 / 8.3
#   php_branch_api 20250925 / 20230831
#   php_zts        1 on the thread-safe flavors
#
# Builds against php%{php_fullver}-devel / php%{php_fullver}-common from this project.

%global php_fullver  %{php_ver}%{?php_zts:-zts}
%global php_apiver   %{php_branch_api}%{?php_zts:-zts}
%global php_libdir   /usr/lib/php
%global php_extdir   %{php_libdir}/%{php_apiver}
%global php_dir      /etc/php/%{php_fullver}

%global _lto_cflags %{nil}

Name:           php%{php_fullver}-swoole
Version:        6.3.2
Release:        2%{?dist}
Summary:        Swoole coroutine and async programming framework for PHP

License:        PHP-3.01 and MIT and BSD-3-Clause
URL:            https://pecl.php.net/package/swoole
Source0:        swoole-6.3.2.tgz

BuildRequires:  gcc gcc-c++ make autoconf pkgconf-pkg-config
BuildRequires:  php%{php_fullver}-devel
BuildRequires:  php%{php_fullver}-common
Requires:       php%{php_fullver}-curl
%if 0%{?fedora}
BuildRequires:  openssl-devel libcurl-devel zlib-devel c-ares-devel brotli-devel libzstd-devel
%endif
%if 0%{?rhel}
BuildRequires:  openssl-devel libcurl-devel zlib-devel c-ares-devel brotli-devel libzstd-devel
%endif
%if 0%{?suse_version}
BuildRequires:  libopenssl-devel libcurl-devel zlib-devel c-ares-devel libbrotli-devel libzstd-devel
%endif

%description
Swoole coroutine and async programming framework for PHP, built for PHP %{php_fullver} in the Ondrej Sury layout.

%prep
%autosetup -n swoole-6.3.2

%build
export EXTENSION_DIR=%{php_extdir}
# Same flags the php package builds the engine with (see the php package's body.inc);
# the compiler's last -O wins. SUSE does not export CFLAGS to %build, hence %{optflags}.
CFLAGS="${CFLAGS:-%{optflags}} -O3 -fno-plt -fno-semantic-interposition"
CXXFLAGS="${CXXFLAGS:-%{optflags}} -O3 -fno-plt -fno-semantic-interposition"
export CFLAGS CXXFLAGS
phpize%{php_fullver}
./configure --with-php-config=%{_bindir}/php-config%{php_fullver} --enable-swoole --enable-swoole-curl --enable-cares --enable-brotli --enable-zstd
make %{?_smp_mflags}

%install
install -d %{buildroot}%{php_extdir}
install -Dm755 modules/*.so %{buildroot}%{php_extdir}/
install -d %{buildroot}%{php_dir}/mods-available
for sapi in cli fpm cgi embed phpdbg litespeed apache2; do
  install -d %{buildroot}%{php_dir}/$sapi/conf.d
done
for so in %{buildroot}%{php_extdir}/*.so; do
  mod=$(basename "$so" .so)
  ini=%{buildroot}%{php_dir}/mods-available/${mod}.ini
  printf '; configuration for php %s module\n; priority=20\nextension=%s.so\n' \
    "$mod" "$mod" > "$ini"
  for sapi in cli fpm cgi embed phpdbg litespeed apache2; do
    ln -s ../../mods-available/${mod}.ini %{buildroot}%{php_dir}/$sapi/conf.d/20-${mod}.ini
  done
done

%check
for m in swoole; do
  test -f %{buildroot}%{php_extdir}/$m.so
  ! ldd %{buildroot}%{php_extdir}/$m.so | grep -q 'not found'
done
%files
%{php_extdir}/*.so
%config(noreplace) %{php_dir}/mods-available/*.ini
%{php_dir}/cli/conf.d/*
%{php_dir}/fpm/conf.d/*
%{php_dir}/cgi/conf.d/*
%{php_dir}/embed/conf.d/*
%{php_dir}/phpdbg/conf.d/*
%{php_dir}/litespeed/conf.d/*
%{php_dir}/apache2/conf.d/*

%changelog
* Mon Dec 28 2026 Sailantis <noreply@sailantis.dev> - 6.3.2-2
- Depend on php<v>-curl: the module lists it in zend_module_dep, so PHP refuses to
  load the extension into an interpreter without it
