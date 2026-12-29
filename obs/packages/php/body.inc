# Shared RPM spec body for the Volucer PHP stacks (8.5 / 8.3 NTS+ZTS, 7.4 NTS).
#
# The layout of Ondrej Sury's packages.sury.org/php packages is reproduced on every
# distribution so the Volucer SDK script, the plugin packages and the documentation work
# unchanged:
#
#   /etc/php/<v>/<sapi>/{php.ini,conf.d}        <v> = 8.5, 8.5-zts, 8.3, 8.3-zts, 7.4
#   /etc/php/<v>/mods-available/<ext>.ini       extension configuration, like Debian's
#   /usr/bin/php<v>, phar<v>, php-cgi<v>, phpdbg<v>, lsphp<v>
#   /usr/sbin/php-fpm<v>
#   /usr/lib/libphp<v>.so                      embed SAPI shared library
#   /usr/lib/php/<api>[-zts]/                  extension directory (php-config --extension-dir)
#   /usr/lib/php/<api>[-zts]/build/            phpize build environment
#   /usr/include/php/<api>[-zts]/              headers (php-config --include-dir)
#   <apache module dir>/libphp<v>.so           Apache module
#
# Every extension is a shared module in its own package, like Debian's php<v>-<ext>; the
# extensions Debian keeps in php<v>-common live in php<v>-common here as well, so a plugin
# package can Require php<v>-common and get the whole shared extension set.
#
# The including <flavor>.spec defines:
#   php_ver      8.5 / 8.3 / 7.4        (path and package suffix)
#   php_version  8.5.14 / 8.3.38 / 7.4.33 (upstream tarball version = package Version)
#   php_branch   85 / 83 / 74          (for %if tests)
#   php_api      20250925 / 20230831 / 20190902 (Zend module API number)
#   php_zts      1                     (only on the thread-safe builds)

# The opcache JIT uses global register variables, which GCC refuses to compile with LTO.
%global _lto_cflags %{nil}

# The embed library keeps the upstream SONAME (libphp.so, which the plugin modules link against);
# Fedora/EL's brp-ldconfig would create an unowned /usr/lib/libphp.so symlink in the buildroot,
# which would collide between the NTS and the ZTS flavour.
%if 0%{?fedora} || 0%{?rhel}
%global __brp_ldconfig %{nil}
%endif

%global php_fullver    %{php_ver}%{?php_zts:-zts}
%global php_apiver     %{php_api}%{?php_zts:-zts}
%global php_libdir     /usr/lib/php
%global php_extdir     %{php_libdir}/%{php_apiver}
%global php_builddir   %{php_libdir}/%{php_apiver}/build
%global php_dir        /etc/php/%{php_fullver}
%global php_datadir    %{_datadir}/php/%{php_fullver}
%global php_incdir     %{_includedir}/php/%{php_apiver}
%global php_embedlib   %{_prefix}/lib/libphp%{php_fullver}.so
# PHP 8 links the embed and Apache SAPIs as libphp.so, PHP 7.4 as libphp7.so; the installed
# names are versioned on every branch.
%if %{php_branch} == 74
%global php_sapilib    libphp7.so
%else
%global php_sapilib    libphp.so
%endif

%if 0%{?suse_version}
%global php_moddir     %{_libdir}/apache2
%global php_fpm_user   wwwrun
%global php_fpm_group  www
%else
%global php_moddir     %{_libdir}/httpd/modules
%global php_fpm_user   apache
%global php_fpm_group  apache
%endif

# Optional extensions. A bcond defaults off where a distribution lacks the library.
%if 0%{?suse_version}
# SUSE has no firebird-devel.
%bcond_with interbase
%else
%bcond_without interbase
%endif
%bcond_without sybase
%if %{php_branch} == 83 || %{php_branch} == 74
%bcond_without pspell
%bcond_without opcache
# No distribution ships libc-client-devel; the build fails without it.
%bcond_with imap
%endif
%if %{php_branch} == 74
# PHP 7.4 keeps json in a shared module (it is part of the engine from 8.0 on).
%bcond_without json
%endif

Name:           php%{php_fullver}
Version:        %{php_version}
Release:        4%{?dist}
Summary:        PHP %{php_version}%{?php_zts: (ZTS)} complete stack in the Ondrej Sury layout

License:        PHP-3.01 and Zend-2.0 and BSD-3-Clause and MIT
URL:            https://www.php.net/
Source0:        php-%{php_version}.tar.xz
%if %{php_branch} == 74
# Ondrej Sury's debian/ directory for php7.4 (patches, rules, control) plus two patches
# from Remi's php74 package and ours.
Source1:        debian.7.4-24.04.1.tar.xz
Source2:        php-7.4.26-snmp.patch
Source3:        php-7.4.33-gd-flip.patch
%endif
%if %{php_branch} == 83
# Fixes Ondrej Sury carries for 8.3 on top of the 8.3.38 tarball (they are upstream in
# 8.5.14, or Debian-only there). The RPM build uses the plain tarball, so they are applied
# here explicitly.
Source4:        php-8.3.38-fpm-status-null-deref.patch
Source5:        php-8.3.38-openssl4-sslv3.patch
Source6:        php-8.3.38-fpm-status-no-w3c-icon.patch
%endif

BuildRequires:  gcc gcc-c++ make autoconf automake bison re2c pkgconf-pkg-config
BuildRequires:  libxml2-devel libcurl-devel libicu-devel gmp-devel libxslt-devel
BuildRequires:  oniguruma-devel libedit-devel libffi-devel cyrus-sasl-devel
BuildRequires:  gd-devel libzip-devel libwebp-devel net-snmp-devel
BuildRequires:  unixODBC-devel lmdb-devel krb5-devel pam-devel
BuildRequires:  libevent-devel pcre2-devel libacl-devel
BuildRequires:  systemd-devel systemd-rpm-macros

%if 0%{?fedora}
BuildRequires:  httpd-devel
BuildRequires:  libpng-devel libjpeg-turbo-devel freetype-devel
BuildRequires:  openldap-devel openssl-devel sqlite-devel zlib-devel bzip2-devel
BuildRequires:  enchant2-devel libargon2-devel libsodium-devel libtidy-devel libpq-devel
%if %{with interbase}
BuildRequires:  firebird-devel
%endif
%if %{with sybase}
BuildRequires:  freetds-devel
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with pspell}
BuildRequires:  aspell-devel
%endif
%if %{php_branch} == 83 || %{php_branch} == 74
BuildRequires:  libdb-devel
%endif
%endif

%if 0%{?rhel}
BuildRequires:  httpd-devel
BuildRequires:  libpng-devel libjpeg-turbo-devel freetype-devel
BuildRequires:  openldap-devel openssl-devel sqlite-devel zlib-devel bzip2-devel
BuildRequires:  enchant2-devel libpq-devel
%if %{with interbase}
BuildRequires:  firebird-devel
%endif
%if %{with sybase}
BuildRequires:  freetds-devel
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with pspell}
BuildRequires:  aspell-devel
%endif
%if %{php_branch} == 83 || %{php_branch} == 74
BuildRequires:  libdb-devel
%endif
# libargon2-devel, libsodium-devel, libtidy-devel, freetds-devel, firebird-devel and re2c
# come from EPEL 9.
BuildRequires:  libargon2-devel libsodium-devel libtidy-devel
%endif

%if 0%{?suse_version}
BuildRequires:  apache2-devel
# gd-devel pulls the png/jpeg/freetype development packages; naming libjpeg8-devel directly
# conflicts with libjpeg62-devel on Leap.
BuildRequires:  libopenssl-devel
# postgresql-devel pulls postgresql15-devel (headers too old for PHP 8.5's PQclosePrepared while
# libpq.so is 18); require the 18 headers directly.
BuildRequires:  postgresql18-devel
BuildRequires:  sqlite3-devel libbz2-devel freetds-devel
BuildRequires:  enchant-devel argon2-devel libsodium-devel libtidy-devel
%if %{with sybase}
BuildRequires:  freetds-devel
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with pspell}
BuildRequires:  aspell-devel
%endif
%if %{php_branch} == 83 || %{php_branch} == 74
BuildRequires:  libdb-4_8-devel
%endif
%if 0%{?suse_version} >= 1699
BuildRequires:  openldap2-devel
%else
BuildRequires:  openldap2_6-devel
%endif
%endif

Requires:       php%{php_fullver}-common = %{version}-%{release}
Requires:       php%{php_fullver}-cli = %{version}-%{release}

%description
A complete PHP %{php_fullver} stack in the layout used by packages.sury.org/php: CLI, FPM,
CGI, PHPDBG, LiteSpeed, the embed library, the Apache module, development files and every
extension as a separate installable package. Installing this package installs the common
files and the CLI.

%package -n php%{php_fullver}-common
Summary:        PHP %{php_fullver} common files and shared extensions
Provides:       phpapi-%{php_apiver}
%description -n php%{php_fullver}-common
Core shared extensions, the extension configuration directory and the default php.ini.

%package -n php%{php_fullver}-cli
Summary:        PHP %{php_fullver} command line interface
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-cli
The PHP %{php_fullver} CLI binary and phar.

%package -n php%{php_fullver}-fpm
Summary:        PHP %{php_fullver} FastCGI Process Manager
Requires:       php%{php_fullver}-common = %{version}-%{release}
%{?systemd_requires}
%if 0%{?fedora} || 0%{?rhel}
Requires(pre):  shadow-utils
%endif
%description -n php%{php_fullver}-fpm
The PHP %{php_fullver} FPM SAPI and its systemd unit.

%package -n php%{php_fullver}-cgi
Summary:        PHP %{php_fullver} CGI SAPI
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-cgi
The /usr/bin/php-cgi%{php_fullver} CGI binary.

%package -n php%{php_fullver}-phpdbg
Summary:        PHP %{php_fullver} PHPDBG SAPI
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-phpdbg
The PHP %{php_fullver} PHPDBG interactive debugger.

%package -n php%{php_fullver}-litespeed
Summary:        PHP %{php_fullver} LiteSpeed SAPI
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-litespeed
The PHP %{php_fullver} LiteSpeed (lsphp) binary.

%package -n libphp%{php_fullver}-embed
Summary:        PHP %{php_fullver} embed SAPI shared library
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n libphp%{php_fullver}-embed
The libphp%{php_fullver}.so embed library for applications that embed PHP.

%package -n libapache2-mod-php%{php_fullver}
Summary:        PHP %{php_fullver} Apache 2 module
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n libapache2-mod-php%{php_fullver}
The Apache 2 PHP %{php_fullver} module.

%package -n php%{php_fullver}-devel
Summary:        PHP %{php_fullver} development files
Requires:       php%{php_fullver}-common = %{version}-%{release}
Requires:       php%{php_fullver}-cli = %{version}-%{release}
Requires:       autoconf automake libtool pkgconf-pkg-config
# The installed headers include pcre2.h and the OpenSSL headers; building an
# extension out of tree needs those development packages too.
%if 0%{?suse_version}
Requires:       pcre2-devel libopenssl-devel
%else
Requires:       pcre2-devel openssl-devel
%endif
%description -n php%{php_fullver}-devel
Headers, php-config%{php_fullver} and phpize%{php_fullver} for building extensions.

%package -n php%{php_fullver}-bcmath
Summary:        Bcmath module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-bcmath
The Bcmath module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-bz2
Summary:        bzip2 module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-bz2
The bzip2 module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-curl
Summary:        CURL module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-curl
The CURL module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-dba
Summary:        DBA module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-dba
The DBA module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-enchant
Summary:        Enchant module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-enchant
The Enchant module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-gd
Summary:        GD module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-gd
The GD module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-gmp
Summary:        GMP module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-gmp
The GMP module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-intl
Summary:        Internationalisation module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-intl
The Internationalisation module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-ldap
Summary:        LDAP module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-ldap
The LDAP module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-mbstring
Summary:        MBSTRING module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-mbstring
The MBSTRING module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-mysql
Summary:        MySQL module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-mysql
The MySQL module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-odbc
Summary:        ODBC module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-odbc
The ODBC module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-pgsql
Summary:        PostgreSQL module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-pgsql
The PostgreSQL module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-readline
Summary:        readline module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-readline
The readline module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-snmp
Summary:        SNMP module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-snmp
The SNMP module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-soap
Summary:        SOAP module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-soap
The SOAP module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-sqlite3
Summary:        SQLite3 module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-sqlite3
The SQLite3 module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-tidy
Summary:        tidy module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-tidy
The tidy module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-xml
Summary:        DOM, SimpleXML, XML, and XSL module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-xml
The DOM, SimpleXML, XML, and XSL module(s) for PHP %{php_fullver}.

%package -n php%{php_fullver}-zip
Summary:        Zip module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-zip
The Zip module(s) for PHP %{php_fullver}.
%if %{with interbase}

%package -n php%{php_fullver}-interbase
Summary:        Interbase module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-interbase
The Interbase module(s) for PHP %{php_fullver}.
%endif
%if %{with sybase}

%package -n php%{php_fullver}-sybase
Summary:        Sybase module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-sybase
The Sybase module(s) for PHP %{php_fullver}.
%endif
%if (%{php_branch} == 83) && %{with imap}

%package -n php%{php_fullver}-imap
Summary:        IMAP module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-imap
The IMAP module(s) for PHP %{php_fullver}.
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with pspell}

%package -n php%{php_fullver}-pspell
Summary:        pspell module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-pspell
The pspell module(s) for PHP %{php_fullver}.
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with opcache}

%package -n php%{php_fullver}-opcache
Summary:        Zend OpCache module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-opcache
The Zend OpCache module(s) for PHP %{php_fullver}.
%endif
%if (%{php_branch} == 74) && %{with json}

%package -n php%{php_fullver}-json
Summary:        JSON module(s) for PHP %{php_fullver}
Requires:       php%{php_fullver}-common = %{version}-%{release}
%description -n php%{php_fullver}-json
The JSON module(s) for PHP %{php_fullver}.
%endif

%prep
%autosetup -n php-%{php_version}
%if %{php_branch} == 74
tar xJf %{SOURCE1}
while read -r p rest; do
  case "$p" in
    ''|\#*) continue ;;
    0007-php-5.4.7-libdb.patch|0010-qdbm-is-usr_include_qdbm.patch|0011-session_save_path.patch|0012-php-fpm-man-section-and-cleanup.patch|0016-temporary-path-fixes-for-multiarch.patch|0023-expose_all_built_and_installed_apis.patch|0027-php-5.4.8-ldap_r.patch|0032-Add-patch-to-install-php7-module-directly-to-APXS_LI.patch|0040-libtool2.2.patch|0041-Include-all-libtool-files-from-phpize.m4.patch|0042-In-phpize-also-copy-config.guess-config.sub-ltmain.s.patch|0044-Show-packaging-credits.patch|0045-Allow-printing-credits-buffer-larger-than-4k.patch|0046-Don-t-close-the-credits-buffer-file-descriptor-too-e.patch) continue ;;
  esac
  patch -p1 --no-backup-if-mismatch -s < debian/patches/$p || exit 1
done < debian/patches/series
# net-snmp 5.9 on Fedora and EL is built without DES; PHP 7.4's ext/snmp does not compile then.
patch -p1 --no-backup-if-mismatch -s < %{SOURCE2} || exit 1
# openSUSE Leap's libgd header has no GD_FLIP_* constants.
patch -p1 --no-backup-if-mismatch -s < %{SOURCE3} || exit 1
%endif
%if %{php_branch} == 83
# Backports from PHP 8.5 that upstream 8.3.38 does not carry (Ondrej Sury's php8.3 series).
patch -p1 --no-backup-if-mismatch -s < %{SOURCE4} || exit 1
patch -p1 --no-backup-if-mismatch -s < %{SOURCE5} || exit 1
patch -p1 --no-backup-if-mismatch -s < %{SOURCE6} || exit 1
%endif

# Teach the build the Ondrej/Sury versioned PHP API:
#   php-config --phpapi   <ZEND_MODULE_API_NO>[-zts]
#   php-config --include-dir  /usr/include/php/<api>[-zts]
#   phpize build directory    /usr/lib/php/<api>[-zts]/build
# EXTENSION_DIR keeps the bare ZEND_MODULE_API_NO; configure.ac appends -zts itself.
# PHP 7.4 already carries this through Sury's extension_api patch.
%if %{php_branch} == 83
sed -i \
  -e 's|^\(ZEND_MODULE_API_NO=.*\)$|\1\nDEBIAN_PHP_API=$ZEND_MODULE_API_NO\nif test "$PHP_THREAD_SAFETY" = "yes"; then\n  DEBIAN_PHP_API=$DEBIAN_PHP_API-zts\nfi|' \
  -e 's|^\(PHP_SUBST_OLD(\[\?EXTENSION_DIR\]\?)\)$|PHP_SUBST_OLD(DEBIAN_PHP_API)\n\1|' \
  configure.ac
%else
%if %{php_branch} == 85
sed -i \
  -e 's|^\(ZEND_MODULE_API_NO=.*\)$|\1\nDEBIAN_PHP_API=$ZEND_MODULE_API_NO%{?php_zts:-zts}|' \
  -e 's|^\(PHP_SUBST_OLD(\[\?EXTENSION_DIR\]\?)\)$|PHP_SUBST_OLD(DEBIAN_PHP_API)\n\1|' \
  configure.ac
%endif
%endif

# buildconf needs only autoconf; the tarball ships the generated scanners.
./buildconf --force

sed -i 's|^include_dir="@includedir@/php"$|include_dir="@includedir@/php/%{php_apiver}"|' scripts/php-config.in
if ! grep -q '^phpapi=' scripts/php-config.in; then
  sed -i 's|^php_sapis="@PHP_INSTALLED_SAPIS@"$|php_sapis="@PHP_INSTALLED_SAPIS@"\nphpapi="@DEBIAN_PHP_API@"|' scripts/php-config.in
fi
sed -i 's|^php_sapis="@PHP_INSTALLED_SAPIS@"$|php_sapis="cli cgi fpm phpdbg litespeed embed apache2handler"|' scripts/php-config.in
sed -i 's|^phpdir="`eval echo @libdir@`/build"$|phpdir="%{php_builddir}"|; s|^includedir="`eval echo @includedir@`/php"$|includedir="%{php_incdir}"|' scripts/phpize.in
sed -i 's|^phpincludedir = \$(includedir)/php$|phpincludedir = %{php_incdir}|; s|^phpbuilddir = \$(libdir)/build$|phpbuilddir = %{php_builddir}|' scripts/Makefile.frag
sed -i 's|^# Remove quotes$|php_embed_lib=%{php_embedlib}\n# Remove quotes|' scripts/php-config.in

# php-config: --phpapi, plus --lib-dir / --lib-embed where upstream lacks them (PHP 8.3).
# scripts/assemble-distro-sdk.sh and scripts/package-plugin.sh read them.
if ! grep -q '^--phpapi)' scripts/php-config.in; then
  sed -i 's|^--php-sapis)$|--phpapi)\n  echo $phpapi;;\n--php-sapis)|' scripts/php-config.in
fi
if ! grep -q '^--lib-dir)' scripts/php-config.in; then
  sed -i 's|^--php-binary)$|--lib-dir)\n  echo $lib_dir;;\n--lib-embed)\n  echo $php_embed_lib;;\n--php-binary)|' scripts/php-config.in
  sed -i 's|^\(  --php-binary        \[$php_binary\]\)$|\1\n  --lib-dir           [$lib_dir]\n  --lib-embed         [$php_embed_lib]|' scripts/php-config.in
fi
if ! grep -q '^lib_dir=' scripts/php-config.in; then
  sed -i '/^includes="/i lib_dir="%{php_libdir}"' scripts/php-config.in
fi

%build
export EXTENSION_DIR=%{php_extdir}

# ePHPm measured htmlspecialchars ~30% faster in an engine built with -O3
# -fno-plt -fno-semantic-interposition than with PHP's default -O2. The compiler's
# last -O wins, so appending overrides the -O2 from %{optflags}.
CFLAGS="${CFLAGS:-%{optflags}} -O3 -fno-plt -fno-semantic-interposition"
CXXFLAGS="${CXXFLAGS:-%{optflags}} -O3 -fno-plt -fno-semantic-interposition"
%if %{php_branch} == 74
# PHP 7.4 predates the current compiler warnings (implicit function declarations,
# strict prototypes) and needs C++17 for ICU >= 75; these are the flags Sury's
# php7.4 debian/rules uses.
CFLAGS="$CFLAGS -std=gnu99 -Wno-error=incompatible-pointer-types -Wno-error=strict-prototypes -Wno-deprecated-declarations -fno-strict-aliasing -fsigned-char"
CXXFLAGS="$CXXFLAGS -std=c++17 -fpermissive -Wno-deprecated-declarations -fno-strict-aliasing -fsigned-char"
%endif
export CFLAGS CXXFLAGS

PHP_COMMON_CONFIG="--prefix=%{_prefix} --with-libdir=%{_lib} --libdir=%{php_libdir} --libexecdir=%{php_libdir} --datadir=%{php_datadir} --program-suffix=%{php_fullver} --sysconfdir=/etc --localstatedir=/var --mandir=%{_mandir} --disable-all --disable-debug --disable-rpath --disable-static --disable-dtrace --with-pic --with-layout=GNU --without-pear --enable-filter --with-openssl --with-password-argon2 --with-external-pcre --with-libxml --enable-session --with-sodium --with-zlib"
%if %{php_branch} == 83 || %{php_branch} == 74
PHP_COMMON_CONFIG="$PHP_COMMON_CONFIG --with-zlib-dir=%{_prefix}"
%endif
if [ -n "%{?php_zts}" ]; then
  PHP_COMMON_CONFIG="$PHP_COMMON_CONFIG --enable-zts"
fi

# Shared extensions are compiled once, in the CLI build; the other SAPIs build PHP core only.
EXT_CONFIG="--enable-bcmath=shared --with-bz2=shared --with-curl=shared --enable-dba=shared --without-gdbm --with-lmdb --enable-inifile --enable-flatfile --with-enchant=shared --with-gmp=shared --enable-intl=shared --with-ldap=shared --with-ldap-sasl --enable-mbstring=shared --enable-mbregex --enable-pdo=shared --enable-mysqlnd=shared --enable-mysqlnd-compression-support --with-mysqli=shared,mysqlnd --with-mysql-sock=/var/run/mysqld/mysqld.sock --with-pdo-mysql=shared,mysqlnd --with-unixODBC=shared --with-pdo-odbc=shared,unixODBC,%{_prefix} --with-pgsql=shared --with-pdo-pgsql=shared --with-sqlite3=shared --with-pdo-sqlite=shared --with-snmp=shared --enable-soap=shared --with-tidy=shared --with-xsl=shared --enable-dom=shared --enable-simplexml=shared --enable-xml=shared --enable-xmlreader=shared --enable-xmlwriter=shared --with-zip=shared --with-ffi=shared --enable-ftp=shared --with-gettext=shared --with-iconv=shared --enable-phar=shared --enable-posix=shared --enable-shmop=shared --enable-sockets=shared --enable-sysvmsg=shared --enable-sysvsem=shared --enable-sysvshm=shared --enable-tokenizer=shared --enable-exif=shared --enable-calendar=shared --enable-ctype=shared --enable-fileinfo=shared --enable-gd=shared --with-external-gd"
%if %{php_branch} == 83 || %{php_branch} == 74
EXT_CONFIG="$EXT_CONFIG --with-db4"
%else
EXT_CONFIG="$EXT_CONFIG --without-db4"
%endif
%if %{with interbase}
EXT_CONFIG="$EXT_CONFIG --with-pdo-firebird=shared"
%endif
%if %{with sybase}
EXT_CONFIG="$EXT_CONFIG --with-pdo-dblib=shared"
%endif
%if %{php_branch} == 83 && %{with imap}
EXT_CONFIG="$EXT_CONFIG --with-imap=shared --with-kerberos --with-imap-ssl=yes"
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with pspell}
EXT_CONFIG="$EXT_CONFIG --with-pspell=shared"
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with opcache}
EXT_CONFIG="$EXT_CONFIG --enable-opcache --enable-huge-code-pages"
%endif
%if %{php_branch} == 74
EXT_CONFIG="$EXT_CONFIG --enable-json=shared"
%endif

build_sapi() {
  sapi=$1; shift
  mkdir -p %{_builddir}/build-$sapi
  ( cd %{_builddir}/build-$sapi && \
    %{_builddir}/php-%{php_version}/configure $PHP_COMMON_CONFIG "$@" && \
    make %{?_smp_mflags} )
}

build_sapi cli --enable-cli --disable-cgi --disable-phpdbg --enable-pcntl \
  --with-config-file-path=%{php_dir}/cli \
  --with-config-file-scan-dir=%{php_dir}/cli/conf.d \
  --with-libedit=shared $EXT_CONFIG
build_sapi fpm --enable-fpm --enable-cli --disable-cgi --disable-phpdbg \
  --sysconfdir=%{php_dir}/fpm \
  --with-fpm-user=%{php_fpm_user} --with-fpm-group=%{php_fpm_group} --with-fpm-acl \
  --with-config-file-path=%{php_dir}/fpm \
  --with-config-file-scan-dir=%{php_dir}/fpm/conf.d \
  --with-fpm-systemd
build_sapi cgi --enable-cgi --enable-cli --disable-phpdbg --enable-pcntl \
  --with-config-file-path=%{php_dir}/cgi \
  --with-config-file-scan-dir=%{php_dir}/cgi/conf.d
build_sapi embed --enable-embed --enable-cli --disable-cgi --disable-phpdbg --enable-pcntl \
  --with-config-file-path=%{php_dir}/embed \
  --with-config-file-scan-dir=%{php_dir}/embed/conf.d
build_sapi phpdbg --enable-phpdbg --enable-cli --disable-cgi --enable-pcntl \
  --with-config-file-path=%{php_dir}/phpdbg \
  --with-config-file-scan-dir=%{php_dir}/phpdbg/conf.d \
  --with-libedit=shared
build_sapi litespeed --enable-litespeed --enable-cli --disable-cgi --disable-phpdbg \
  --sysconfdir=%{php_dir}/litespeed \
  --with-config-file-path=%{php_dir}/litespeed \
  --with-config-file-scan-dir=%{php_dir}/litespeed/conf.d
build_sapi apache2 --with-apxs2=%{_bindir}/apxs --enable-cli --disable-cgi --disable-phpdbg \
  --with-config-file-path=%{php_dir}/apache2 \
  --with-config-file-scan-dir=%{php_dir}/apache2/conf.d

%install
export EXTENSION_DIR=%{php_extdir}
for sapi in cli fpm cgi embed phpdbg litespeed apache2; do
  install -d %{buildroot}/etc/php/%{php_fullver}/$sapi/conf.d
done
install -d %{buildroot}/etc/php/%{php_fullver}/mods-available
install -d %{buildroot}%{php_extdir} %{buildroot}%{php_libdir} %{buildroot}%{php_datadir} %{buildroot}%{php_datadir}/fpm
install -d %{buildroot}%{_bindir} %{buildroot}%{_sbindir} %{buildroot}%{_mandir}/man1 %{buildroot}%{_mandir}/man8
install -d %{buildroot}%{php_moddir} %{buildroot}%{php_libdir}/%{php_fullver}/sapi
install -d %{buildroot}%{_unitdir} %{buildroot}%{_tmpfilesdir}

# CLI build: php, phar, phpize, php-config, headers, shared modules and the phpize build dir.
( cd %{_builddir}/build-cli && make install INSTALL_ROOT=%{buildroot} )

# The CLI configure only registers headers installed by the CLI SAPI. sapi/embed/php_embed.h
# comes from the embed SAPI header list. Debian packaging merges every SAPI into one tree, so
# the Debian php*-dev has the file; copy it here so php*-devel is complete for embedders.
install -Dm644 %{_builddir}/php-%{php_version}/sapi/embed/php_embed.h \
    %{buildroot}%{php_incdir}/sapi/embed/php_embed.h

# php.ini, with the same hardening as the Debian/Sury packages.
sed -e '/^expose_php = / s/On/Off/' \
    -e 's|;include_path = ".:/php/includes"|;include_path = ".:/usr/share/php"|' \
    php.ini-production > php.ini-production.sury
sed -e 's/^memory_limit = 128M/memory_limit = -1/' php.ini-production.sury > php.ini-production.cli
sed -e '/^expose_php = / s/On/Off/' \
    -e 's|;include_path = ".:/php/includes"|;include_path = ".:/usr/share/php"|' \
    php.ini-development > php.ini-development.sury
for sapi in cli fpm cgi embed phpdbg litespeed apache2; do
  install -Dm644 php.ini-production.sury %{buildroot}/etc/php/%{php_fullver}/$sapi/php.ini
done
install -Dm644 php.ini-production.cli %{buildroot}/etc/php/%{php_fullver}/cli/php.ini
install -Dm644 php.ini-production.sury %{buildroot}%{php_datadir}/php.ini-production
install -Dm644 php.ini-production.cli %{buildroot}%{php_datadir}/php.ini-production.cli
install -Dm644 php.ini-development.sury %{buildroot}%{php_datadir}/php.ini-development

# FPM
install -Dm755 %{_builddir}/build-fpm/sapi/fpm/php-fpm %{buildroot}%{_sbindir}/php-fpm%{php_fullver}
install -Dm644 %{_builddir}/build-fpm/sapi/fpm/php-fpm.8 %{buildroot}%{_mandir}/man8/php-fpm%{php_fullver}.8
install -Dm644 %{_builddir}/build-fpm/sapi/fpm/status.html %{buildroot}%{php_datadir}/fpm/status.html
install -Dm644 %{_builddir}/build-fpm/sapi/fpm/php-fpm.conf %{buildroot}/etc/php/%{php_fullver}/fpm/php-fpm.conf
install -Dm644 %{_builddir}/build-fpm/sapi/fpm/www.conf %{buildroot}/etc/php/%{php_fullver}/fpm/pool.d/www.conf
# The 7.4 template leaves error_log uncommented with the @PHP_*_VERSION@ placeholders
# unexpanded, so the ';' is optional in both patterns.
sed -i \
  -e 's|^;*pid = .*|pid = /run/php/php%{php_fullver}-fpm.pid|' \
  -e 's|^;*error_log = .*|error_log = /var/log/php%{php_fullver}-fpm.log|' \
  -e 's|^include=.*|include=/etc/php/%{php_fullver}/fpm/pool.d/*.conf|' \
  %{buildroot}/etc/php/%{php_fullver}/fpm/php-fpm.conf
sed -i \
  -e 's|^user = .*|user = %{php_fpm_user}|' \
  -e 's|^group = .*|group = %{php_fpm_group}|' \
  -e 's|^listen = .*|listen = /run/php/php%{php_fullver}-fpm.sock|' \
  -e 's|^;listen.owner = .*|listen.owner = %{php_fpm_user}|' \
  -e 's|^;listen.group = .*|listen.group = %{php_fpm_group}|' \
  %{buildroot}/etc/php/%{php_fullver}/fpm/pool.d/www.conf
cat > %{buildroot}%{_unitdir}/php%{php_fullver}-fpm.service <<'UNIT'
[Unit]
Description=The PHP %{php_fullver} FastCGI Process Manager
Documentation=man:php-fpm%{php_fullver}(8)
After=network.target

[Service]
Type=notify
PIDFile=/run/php/php%{php_fullver}-fpm.pid
RuntimeDirectory=php
ExecStart=%{_sbindir}/php-fpm%{php_fullver} --nodaemonize --fpm-config /etc/php/%{php_fullver}/fpm/php-fpm.conf
ExecReload=/bin/kill -USR2 $MAINPID
Restart=on-failure
ProtectSystem=full
PrivateDevices=true
ProtectKernelModules=true
ProtectKernelTunables=true
ProtectControlGroups=true
RestrictRealtime=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_NETLINK AF_UNIX
RestrictNamespaces=true

[Install]
WantedBy=multi-user.target
UNIT
echo 'd /run/php 0755 root root -' > %{buildroot}%{_tmpfilesdir}/php%{php_fullver}-fpm.conf

# CGI
install -Dm755 %{_builddir}/build-cgi/sapi/cgi/php-cgi %{buildroot}%{_bindir}/php-cgi%{php_fullver}
install -Dm644 %{_builddir}/build-cgi/sapi/cgi/php-cgi.1 %{buildroot}%{_mandir}/man1/php-cgi%{php_fullver}.1
install -d %{buildroot}%{_libdir}/cgi-bin
ln -sf %{_bindir}/php-cgi%{php_fullver} %{buildroot}%{_libdir}/cgi-bin/php%{php_fullver}

# PHPDBG and LiteSpeed
install -Dm755 %{_builddir}/build-phpdbg/sapi/phpdbg/phpdbg %{buildroot}%{_bindir}/phpdbg%{php_fullver}
install -Dm644 %{_builddir}/build-phpdbg/sapi/phpdbg/phpdbg.1 %{buildroot}%{_mandir}/man1/phpdbg%{php_fullver}.1
# PHP 7.4 names the LiteSpeed binary sapi/litespeed/php, PHP 8 sapi/litespeed/lsphp.
lsphp=%{_builddir}/build-litespeed/sapi/litespeed/lsphp
test -x "$lsphp" || lsphp=%{_builddir}/build-litespeed/sapi/litespeed/php
install -Dm755 "$lsphp" %{buildroot}%{_bindir}/lsphp%{php_fullver}

# Embed library and Apache module
install -Dm755 %{_builddir}/build-embed/libs/%{php_sapilib} %{buildroot}%{php_embedlib}
install -Dm755 %{_builddir}/build-apache2/libs/%{php_sapilib} %{buildroot}%{php_moddir}/libphp%{php_fullver}.so

# make install leaves one static archive per shared extension (PHP 7.4 does).
rm -f %{buildroot}%{php_extdir}/*.a

# SAPI markers: phpquery/phpenmod discover a version's SAPIs from /usr/lib/php/<v>/sapi.
for sapi in cli fpm cgi embed phpdbg litespeed apache2; do
  touch %{buildroot}%{php_libdir}/%{php_fullver}/sapi/$sapi
done

# Extension configuration: one ini in mods-available and a priority-prefixed symlink in every
# SAPI's conf.d, like Debian's phpenmod enables modules by default.
write_ini() {
  module=$1; dsoname=$2; priority=$3; line=$4
  ini=%{buildroot}/etc/php/%{php_fullver}/mods-available/${dsoname}.ini
  printf '; configuration for php %s module\n; priority=%s\n%s=%s.so\n' \
    "$module" "$priority" "$line" "$dsoname" > "$ini"
  for sapi in cli fpm cgi embed phpdbg litespeed apache2; do
    ln -s ../../mods-available/${dsoname}.ini \
      %{buildroot}/etc/php/%{php_fullver}/$sapi/conf.d/${priority}-${dsoname}.ini
  done
}

write_ini calendar calendar 20 extension
write_ini ctype ctype 20 extension
write_ini exif exif 20 extension
write_ini fileinfo fileinfo 20 extension
write_ini ffi ffi 20 extension
write_ini ftp ftp 20 extension
write_ini gettext gettext 20 extension
write_ini iconv iconv 20 extension
write_ini pdo pdo 10 extension
write_ini phar phar 20 extension
write_ini posix posix 20 extension
write_ini shmop shmop 20 extension
write_ini sockets sockets 20 extension
write_ini sysvmsg sysvmsg 20 extension
write_ini sysvsem sysvsem 20 extension
write_ini sysvshm sysvshm 20 extension
write_ini tokenizer tokenizer 20 extension

write_ini bcmath bcmath 20 extension
write_ini bz2 bz2 20 extension
write_ini curl curl 20 extension
write_ini dba dba 20 extension
write_ini enchant enchant 20 extension
write_ini gd gd 20 extension
write_ini gmp gmp 20 extension
write_ini intl intl 20 extension
write_ini ldap ldap 20 extension
write_ini mbstring mbstring 20 extension
write_ini mysqlnd mysqlnd 10 extension
write_ini mysqli mysqli 20 extension
write_ini pdo_mysql pdo_mysql 20 extension
write_ini odbc odbc 20 extension
write_ini pdo_odbc pdo_odbc 20 extension
write_ini pgsql pgsql 20 extension
write_ini pdo_pgsql pdo_pgsql 20 extension
write_ini readline readline 20 extension
write_ini snmp snmp 20 extension
write_ini soap soap 20 extension
write_ini sqlite3 sqlite3 20 extension
write_ini pdo_sqlite pdo_sqlite 20 extension
write_ini tidy tidy 20 extension
write_ini dom dom 20 extension
write_ini simplexml simplexml 20 extension
write_ini xml xml 15 extension
write_ini xmlreader xmlreader 20 extension
write_ini xmlwriter xmlwriter 20 extension
write_ini xsl xsl 20 extension
write_ini zip zip 20 extension
%if %{with interbase}
write_ini pdo_firebird pdo_firebird 20 extension
%endif
%if %{with sybase}
write_ini pdo_dblib pdo_dblib 20 extension
%endif
%if (%{php_branch} == 83) && %{with imap}
write_ini imap imap 20 extension
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with pspell}
write_ini pspell pspell 20 extension
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with opcache}
write_ini opcache opcache 10 zend_extension
%if %{php_branch} != 74
echo 'opcache.jit=off' >> %{buildroot}/etc/php/%{php_fullver}/mods-available/opcache.ini
%endif
%endif
%if (%{php_branch} == 74) && %{with json}
write_ini json json 20 extension
%endif

%check
%{_builddir}/build-cli/sapi/cli/php -n -v | grep -q '^PHP %{php_version}'
test "$(sh %{_builddir}/build-cli/scripts/php-config --phpapi)" = "%{php_apiver}"
test "$(sh %{_builddir}/build-cli/scripts/php-config --lib-embed)" = "%{php_embedlib}"

%files

%files -n php%{php_fullver}-common
%doc NEWS
%license LICENSE
%dir /etc/php
%dir %{php_libdir}
%dir %{_datadir}/php
%dir %{php_dir}
%dir %{php_dir}/mods-available
%dir %{php_dir}/cli
%dir %{php_dir}/cli/conf.d
%dir %{php_dir}/fpm
%dir %{php_dir}/fpm/conf.d
%dir %{php_dir}/cgi
%dir %{php_dir}/cgi/conf.d
%dir %{php_dir}/embed
%dir %{php_dir}/embed/conf.d
%dir %{php_dir}/phpdbg
%dir %{php_dir}/phpdbg/conf.d
%dir %{php_dir}/litespeed
%dir %{php_dir}/litespeed/conf.d
%dir %{php_dir}/apache2
%dir %{php_dir}/apache2/conf.d
%dir %{php_extdir}
%dir %{php_datadir}
%dir %{php_datadir}/fpm
%{php_datadir}/fpm/status.html
%{php_datadir}/php.ini-production
%{php_datadir}/php.ini-production.cli
%{php_datadir}/php.ini-development
%dir %{php_libdir}/%{php_fullver}
%dir %{php_libdir}/%{php_fullver}/sapi
%{php_extdir}/calendar.so
%{php_extdir}/ctype.so
%{php_extdir}/exif.so
%{php_extdir}/fileinfo.so
%{php_extdir}/ffi.so
%{php_extdir}/ftp.so
%{php_extdir}/gettext.so
%{php_extdir}/iconv.so
%{php_extdir}/pdo.so
%{php_extdir}/phar.so
%{php_extdir}/posix.so
%{php_extdir}/shmop.so
%{php_extdir}/sockets.so
%{php_extdir}/sysvmsg.so
%{php_extdir}/sysvsem.so
%{php_extdir}/sysvshm.so
%{php_extdir}/tokenizer.so
%config(noreplace) %{php_dir}/mods-available/calendar.ini
%{php_dir}/cli/conf.d/20-calendar.ini
%{php_dir}/fpm/conf.d/20-calendar.ini
%{php_dir}/cgi/conf.d/20-calendar.ini
%{php_dir}/embed/conf.d/20-calendar.ini
%{php_dir}/phpdbg/conf.d/20-calendar.ini
%{php_dir}/litespeed/conf.d/20-calendar.ini
%{php_dir}/apache2/conf.d/20-calendar.ini
%config(noreplace) %{php_dir}/mods-available/ctype.ini
%{php_dir}/cli/conf.d/20-ctype.ini
%{php_dir}/fpm/conf.d/20-ctype.ini
%{php_dir}/cgi/conf.d/20-ctype.ini
%{php_dir}/embed/conf.d/20-ctype.ini
%{php_dir}/phpdbg/conf.d/20-ctype.ini
%{php_dir}/litespeed/conf.d/20-ctype.ini
%{php_dir}/apache2/conf.d/20-ctype.ini
%config(noreplace) %{php_dir}/mods-available/exif.ini
%{php_dir}/cli/conf.d/20-exif.ini
%{php_dir}/fpm/conf.d/20-exif.ini
%{php_dir}/cgi/conf.d/20-exif.ini
%{php_dir}/embed/conf.d/20-exif.ini
%{php_dir}/phpdbg/conf.d/20-exif.ini
%{php_dir}/litespeed/conf.d/20-exif.ini
%{php_dir}/apache2/conf.d/20-exif.ini
%config(noreplace) %{php_dir}/mods-available/fileinfo.ini
%{php_dir}/cli/conf.d/20-fileinfo.ini
%{php_dir}/fpm/conf.d/20-fileinfo.ini
%{php_dir}/cgi/conf.d/20-fileinfo.ini
%{php_dir}/embed/conf.d/20-fileinfo.ini
%{php_dir}/phpdbg/conf.d/20-fileinfo.ini
%{php_dir}/litespeed/conf.d/20-fileinfo.ini
%{php_dir}/apache2/conf.d/20-fileinfo.ini
%config(noreplace) %{php_dir}/mods-available/ffi.ini
%{php_dir}/cli/conf.d/20-ffi.ini
%{php_dir}/fpm/conf.d/20-ffi.ini
%{php_dir}/cgi/conf.d/20-ffi.ini
%{php_dir}/embed/conf.d/20-ffi.ini
%{php_dir}/phpdbg/conf.d/20-ffi.ini
%{php_dir}/litespeed/conf.d/20-ffi.ini
%{php_dir}/apache2/conf.d/20-ffi.ini
%config(noreplace) %{php_dir}/mods-available/ftp.ini
%{php_dir}/cli/conf.d/20-ftp.ini
%{php_dir}/fpm/conf.d/20-ftp.ini
%{php_dir}/cgi/conf.d/20-ftp.ini
%{php_dir}/embed/conf.d/20-ftp.ini
%{php_dir}/phpdbg/conf.d/20-ftp.ini
%{php_dir}/litespeed/conf.d/20-ftp.ini
%{php_dir}/apache2/conf.d/20-ftp.ini
%config(noreplace) %{php_dir}/mods-available/gettext.ini
%{php_dir}/cli/conf.d/20-gettext.ini
%{php_dir}/fpm/conf.d/20-gettext.ini
%{php_dir}/cgi/conf.d/20-gettext.ini
%{php_dir}/embed/conf.d/20-gettext.ini
%{php_dir}/phpdbg/conf.d/20-gettext.ini
%{php_dir}/litespeed/conf.d/20-gettext.ini
%{php_dir}/apache2/conf.d/20-gettext.ini
%config(noreplace) %{php_dir}/mods-available/iconv.ini
%{php_dir}/cli/conf.d/20-iconv.ini
%{php_dir}/fpm/conf.d/20-iconv.ini
%{php_dir}/cgi/conf.d/20-iconv.ini
%{php_dir}/embed/conf.d/20-iconv.ini
%{php_dir}/phpdbg/conf.d/20-iconv.ini
%{php_dir}/litespeed/conf.d/20-iconv.ini
%{php_dir}/apache2/conf.d/20-iconv.ini
%config(noreplace) %{php_dir}/mods-available/pdo.ini
%{php_dir}/cli/conf.d/10-pdo.ini
%{php_dir}/fpm/conf.d/10-pdo.ini
%{php_dir}/cgi/conf.d/10-pdo.ini
%{php_dir}/embed/conf.d/10-pdo.ini
%{php_dir}/phpdbg/conf.d/10-pdo.ini
%{php_dir}/litespeed/conf.d/10-pdo.ini
%{php_dir}/apache2/conf.d/10-pdo.ini
%config(noreplace) %{php_dir}/mods-available/phar.ini
%{php_dir}/cli/conf.d/20-phar.ini
%{php_dir}/fpm/conf.d/20-phar.ini
%{php_dir}/cgi/conf.d/20-phar.ini
%{php_dir}/embed/conf.d/20-phar.ini
%{php_dir}/phpdbg/conf.d/20-phar.ini
%{php_dir}/litespeed/conf.d/20-phar.ini
%{php_dir}/apache2/conf.d/20-phar.ini
%config(noreplace) %{php_dir}/mods-available/posix.ini
%{php_dir}/cli/conf.d/20-posix.ini
%{php_dir}/fpm/conf.d/20-posix.ini
%{php_dir}/cgi/conf.d/20-posix.ini
%{php_dir}/embed/conf.d/20-posix.ini
%{php_dir}/phpdbg/conf.d/20-posix.ini
%{php_dir}/litespeed/conf.d/20-posix.ini
%{php_dir}/apache2/conf.d/20-posix.ini
%config(noreplace) %{php_dir}/mods-available/shmop.ini
%{php_dir}/cli/conf.d/20-shmop.ini
%{php_dir}/fpm/conf.d/20-shmop.ini
%{php_dir}/cgi/conf.d/20-shmop.ini
%{php_dir}/embed/conf.d/20-shmop.ini
%{php_dir}/phpdbg/conf.d/20-shmop.ini
%{php_dir}/litespeed/conf.d/20-shmop.ini
%{php_dir}/apache2/conf.d/20-shmop.ini
%config(noreplace) %{php_dir}/mods-available/sockets.ini
%{php_dir}/cli/conf.d/20-sockets.ini
%{php_dir}/fpm/conf.d/20-sockets.ini
%{php_dir}/cgi/conf.d/20-sockets.ini
%{php_dir}/embed/conf.d/20-sockets.ini
%{php_dir}/phpdbg/conf.d/20-sockets.ini
%{php_dir}/litespeed/conf.d/20-sockets.ini
%{php_dir}/apache2/conf.d/20-sockets.ini
%config(noreplace) %{php_dir}/mods-available/sysvmsg.ini
%{php_dir}/cli/conf.d/20-sysvmsg.ini
%{php_dir}/fpm/conf.d/20-sysvmsg.ini
%{php_dir}/cgi/conf.d/20-sysvmsg.ini
%{php_dir}/embed/conf.d/20-sysvmsg.ini
%{php_dir}/phpdbg/conf.d/20-sysvmsg.ini
%{php_dir}/litespeed/conf.d/20-sysvmsg.ini
%{php_dir}/apache2/conf.d/20-sysvmsg.ini
%config(noreplace) %{php_dir}/mods-available/sysvsem.ini
%{php_dir}/cli/conf.d/20-sysvsem.ini
%{php_dir}/fpm/conf.d/20-sysvsem.ini
%{php_dir}/cgi/conf.d/20-sysvsem.ini
%{php_dir}/embed/conf.d/20-sysvsem.ini
%{php_dir}/phpdbg/conf.d/20-sysvsem.ini
%{php_dir}/litespeed/conf.d/20-sysvsem.ini
%{php_dir}/apache2/conf.d/20-sysvsem.ini
%config(noreplace) %{php_dir}/mods-available/sysvshm.ini
%{php_dir}/cli/conf.d/20-sysvshm.ini
%{php_dir}/fpm/conf.d/20-sysvshm.ini
%{php_dir}/cgi/conf.d/20-sysvshm.ini
%{php_dir}/embed/conf.d/20-sysvshm.ini
%{php_dir}/phpdbg/conf.d/20-sysvshm.ini
%{php_dir}/litespeed/conf.d/20-sysvshm.ini
%{php_dir}/apache2/conf.d/20-sysvshm.ini
%config(noreplace) %{php_dir}/mods-available/tokenizer.ini
%{php_dir}/cli/conf.d/20-tokenizer.ini
%{php_dir}/fpm/conf.d/20-tokenizer.ini
%{php_dir}/cgi/conf.d/20-tokenizer.ini
%{php_dir}/embed/conf.d/20-tokenizer.ini
%{php_dir}/phpdbg/conf.d/20-tokenizer.ini
%{php_dir}/litespeed/conf.d/20-tokenizer.ini
%{php_dir}/apache2/conf.d/20-tokenizer.ini

%files -n php%{php_fullver}-cli
%{_bindir}/php%{php_fullver}
%{_bindir}/phar%{php_fullver}
%{_bindir}/phar%{php_fullver}.phar
%{_mandir}/man1/php%{php_fullver}.1*
%{_mandir}/man1/phar%{php_fullver}.1*
%{_mandir}/man1/phar%{php_fullver}.phar.1*
%config(noreplace) %{php_dir}/cli/php.ini
%{php_libdir}/%{php_fullver}/sapi/cli

%files -n php%{php_fullver}-fpm
%{_sbindir}/php-fpm%{php_fullver}
%{_mandir}/man8/php-fpm%{php_fullver}.8*
%{_unitdir}/php%{php_fullver}-fpm.service
%{_tmpfilesdir}/php%{php_fullver}-fpm.conf
%dir %{php_dir}/fpm/pool.d
%config(noreplace) %{php_dir}/fpm/php-fpm.conf
%config(noreplace) %{php_dir}/fpm/pool.d/www.conf
%config(noreplace) %{php_dir}/fpm/php.ini
%{php_libdir}/%{php_fullver}/sapi/fpm

%files -n php%{php_fullver}-cgi
%{_bindir}/php-cgi%{php_fullver}
%{_mandir}/man1/php-cgi%{php_fullver}.1*
%dir %{_libdir}/cgi-bin
%{_libdir}/cgi-bin/php%{php_fullver}
%config(noreplace) %{php_dir}/cgi/php.ini
%{php_libdir}/%{php_fullver}/sapi/cgi

%files -n php%{php_fullver}-phpdbg
%{_bindir}/phpdbg%{php_fullver}
%{_mandir}/man1/phpdbg%{php_fullver}.1*
%config(noreplace) %{php_dir}/phpdbg/php.ini
%{php_libdir}/%{php_fullver}/sapi/phpdbg

%files -n php%{php_fullver}-litespeed
%{_bindir}/lsphp%{php_fullver}
%config(noreplace) %{php_dir}/litespeed/php.ini
%{php_libdir}/%{php_fullver}/sapi/litespeed

%files -n libphp%{php_fullver}-embed
%{php_embedlib}
%config(noreplace) %{php_dir}/embed/php.ini
%{php_libdir}/%{php_fullver}/sapi/embed

%files -n libapache2-mod-php%{php_fullver}
%{php_moddir}/libphp%{php_fullver}.so
%config(noreplace) %{php_dir}/apache2/php.ini
%{php_libdir}/%{php_fullver}/sapi/apache2

%files -n php%{php_fullver}-devel
%{_bindir}/php-config%{php_fullver}
%{_bindir}/phpize%{php_fullver}
%{_mandir}/man1/php-config%{php_fullver}.1*
%{_mandir}/man1/phpize%{php_fullver}.1*
%dir %{_includedir}/php
%{php_incdir}
%{php_builddir}

%files -n php%{php_fullver}-bcmath
%{php_extdir}/bcmath.so
%config(noreplace) %{php_dir}/mods-available/bcmath.ini
%{php_dir}/cli/conf.d/20-bcmath.ini
%{php_dir}/fpm/conf.d/20-bcmath.ini
%{php_dir}/cgi/conf.d/20-bcmath.ini
%{php_dir}/embed/conf.d/20-bcmath.ini
%{php_dir}/phpdbg/conf.d/20-bcmath.ini
%{php_dir}/litespeed/conf.d/20-bcmath.ini
%{php_dir}/apache2/conf.d/20-bcmath.ini

%files -n php%{php_fullver}-bz2
%{php_extdir}/bz2.so
%config(noreplace) %{php_dir}/mods-available/bz2.ini
%{php_dir}/cli/conf.d/20-bz2.ini
%{php_dir}/fpm/conf.d/20-bz2.ini
%{php_dir}/cgi/conf.d/20-bz2.ini
%{php_dir}/embed/conf.d/20-bz2.ini
%{php_dir}/phpdbg/conf.d/20-bz2.ini
%{php_dir}/litespeed/conf.d/20-bz2.ini
%{php_dir}/apache2/conf.d/20-bz2.ini

%files -n php%{php_fullver}-curl
%{php_extdir}/curl.so
%config(noreplace) %{php_dir}/mods-available/curl.ini
%{php_dir}/cli/conf.d/20-curl.ini
%{php_dir}/fpm/conf.d/20-curl.ini
%{php_dir}/cgi/conf.d/20-curl.ini
%{php_dir}/embed/conf.d/20-curl.ini
%{php_dir}/phpdbg/conf.d/20-curl.ini
%{php_dir}/litespeed/conf.d/20-curl.ini
%{php_dir}/apache2/conf.d/20-curl.ini

%files -n php%{php_fullver}-dba
%{php_extdir}/dba.so
%config(noreplace) %{php_dir}/mods-available/dba.ini
%{php_dir}/cli/conf.d/20-dba.ini
%{php_dir}/fpm/conf.d/20-dba.ini
%{php_dir}/cgi/conf.d/20-dba.ini
%{php_dir}/embed/conf.d/20-dba.ini
%{php_dir}/phpdbg/conf.d/20-dba.ini
%{php_dir}/litespeed/conf.d/20-dba.ini
%{php_dir}/apache2/conf.d/20-dba.ini

%files -n php%{php_fullver}-enchant
%{php_extdir}/enchant.so
%config(noreplace) %{php_dir}/mods-available/enchant.ini
%{php_dir}/cli/conf.d/20-enchant.ini
%{php_dir}/fpm/conf.d/20-enchant.ini
%{php_dir}/cgi/conf.d/20-enchant.ini
%{php_dir}/embed/conf.d/20-enchant.ini
%{php_dir}/phpdbg/conf.d/20-enchant.ini
%{php_dir}/litespeed/conf.d/20-enchant.ini
%{php_dir}/apache2/conf.d/20-enchant.ini

%files -n php%{php_fullver}-gd
%{php_extdir}/gd.so
%config(noreplace) %{php_dir}/mods-available/gd.ini
%{php_dir}/cli/conf.d/20-gd.ini
%{php_dir}/fpm/conf.d/20-gd.ini
%{php_dir}/cgi/conf.d/20-gd.ini
%{php_dir}/embed/conf.d/20-gd.ini
%{php_dir}/phpdbg/conf.d/20-gd.ini
%{php_dir}/litespeed/conf.d/20-gd.ini
%{php_dir}/apache2/conf.d/20-gd.ini

%files -n php%{php_fullver}-gmp
%{php_extdir}/gmp.so
%config(noreplace) %{php_dir}/mods-available/gmp.ini
%{php_dir}/cli/conf.d/20-gmp.ini
%{php_dir}/fpm/conf.d/20-gmp.ini
%{php_dir}/cgi/conf.d/20-gmp.ini
%{php_dir}/embed/conf.d/20-gmp.ini
%{php_dir}/phpdbg/conf.d/20-gmp.ini
%{php_dir}/litespeed/conf.d/20-gmp.ini
%{php_dir}/apache2/conf.d/20-gmp.ini

%files -n php%{php_fullver}-intl
%{php_extdir}/intl.so
%config(noreplace) %{php_dir}/mods-available/intl.ini
%{php_dir}/cli/conf.d/20-intl.ini
%{php_dir}/fpm/conf.d/20-intl.ini
%{php_dir}/cgi/conf.d/20-intl.ini
%{php_dir}/embed/conf.d/20-intl.ini
%{php_dir}/phpdbg/conf.d/20-intl.ini
%{php_dir}/litespeed/conf.d/20-intl.ini
%{php_dir}/apache2/conf.d/20-intl.ini

%files -n php%{php_fullver}-ldap
%{php_extdir}/ldap.so
%config(noreplace) %{php_dir}/mods-available/ldap.ini
%{php_dir}/cli/conf.d/20-ldap.ini
%{php_dir}/fpm/conf.d/20-ldap.ini
%{php_dir}/cgi/conf.d/20-ldap.ini
%{php_dir}/embed/conf.d/20-ldap.ini
%{php_dir}/phpdbg/conf.d/20-ldap.ini
%{php_dir}/litespeed/conf.d/20-ldap.ini
%{php_dir}/apache2/conf.d/20-ldap.ini

%files -n php%{php_fullver}-mbstring
%{php_extdir}/mbstring.so
%config(noreplace) %{php_dir}/mods-available/mbstring.ini
%{php_dir}/cli/conf.d/20-mbstring.ini
%{php_dir}/fpm/conf.d/20-mbstring.ini
%{php_dir}/cgi/conf.d/20-mbstring.ini
%{php_dir}/embed/conf.d/20-mbstring.ini
%{php_dir}/phpdbg/conf.d/20-mbstring.ini
%{php_dir}/litespeed/conf.d/20-mbstring.ini
%{php_dir}/apache2/conf.d/20-mbstring.ini

%files -n php%{php_fullver}-mysql
%{php_extdir}/mysqlnd.so
%{php_extdir}/mysqli.so
%{php_extdir}/pdo_mysql.so
%config(noreplace) %{php_dir}/mods-available/mysqlnd.ini
%{php_dir}/cli/conf.d/10-mysqlnd.ini
%{php_dir}/fpm/conf.d/10-mysqlnd.ini
%{php_dir}/cgi/conf.d/10-mysqlnd.ini
%{php_dir}/embed/conf.d/10-mysqlnd.ini
%{php_dir}/phpdbg/conf.d/10-mysqlnd.ini
%{php_dir}/litespeed/conf.d/10-mysqlnd.ini
%{php_dir}/apache2/conf.d/10-mysqlnd.ini
%config(noreplace) %{php_dir}/mods-available/mysqli.ini
%{php_dir}/cli/conf.d/20-mysqli.ini
%{php_dir}/fpm/conf.d/20-mysqli.ini
%{php_dir}/cgi/conf.d/20-mysqli.ini
%{php_dir}/embed/conf.d/20-mysqli.ini
%{php_dir}/phpdbg/conf.d/20-mysqli.ini
%{php_dir}/litespeed/conf.d/20-mysqli.ini
%{php_dir}/apache2/conf.d/20-mysqli.ini
%config(noreplace) %{php_dir}/mods-available/pdo_mysql.ini
%{php_dir}/cli/conf.d/20-pdo_mysql.ini
%{php_dir}/fpm/conf.d/20-pdo_mysql.ini
%{php_dir}/cgi/conf.d/20-pdo_mysql.ini
%{php_dir}/embed/conf.d/20-pdo_mysql.ini
%{php_dir}/phpdbg/conf.d/20-pdo_mysql.ini
%{php_dir}/litespeed/conf.d/20-pdo_mysql.ini
%{php_dir}/apache2/conf.d/20-pdo_mysql.ini

%files -n php%{php_fullver}-odbc
%{php_extdir}/odbc.so
%{php_extdir}/pdo_odbc.so
%config(noreplace) %{php_dir}/mods-available/odbc.ini
%{php_dir}/cli/conf.d/20-odbc.ini
%{php_dir}/fpm/conf.d/20-odbc.ini
%{php_dir}/cgi/conf.d/20-odbc.ini
%{php_dir}/embed/conf.d/20-odbc.ini
%{php_dir}/phpdbg/conf.d/20-odbc.ini
%{php_dir}/litespeed/conf.d/20-odbc.ini
%{php_dir}/apache2/conf.d/20-odbc.ini
%config(noreplace) %{php_dir}/mods-available/pdo_odbc.ini
%{php_dir}/cli/conf.d/20-pdo_odbc.ini
%{php_dir}/fpm/conf.d/20-pdo_odbc.ini
%{php_dir}/cgi/conf.d/20-pdo_odbc.ini
%{php_dir}/embed/conf.d/20-pdo_odbc.ini
%{php_dir}/phpdbg/conf.d/20-pdo_odbc.ini
%{php_dir}/litespeed/conf.d/20-pdo_odbc.ini
%{php_dir}/apache2/conf.d/20-pdo_odbc.ini

%files -n php%{php_fullver}-pgsql
%{php_extdir}/pgsql.so
%{php_extdir}/pdo_pgsql.so
%config(noreplace) %{php_dir}/mods-available/pgsql.ini
%{php_dir}/cli/conf.d/20-pgsql.ini
%{php_dir}/fpm/conf.d/20-pgsql.ini
%{php_dir}/cgi/conf.d/20-pgsql.ini
%{php_dir}/embed/conf.d/20-pgsql.ini
%{php_dir}/phpdbg/conf.d/20-pgsql.ini
%{php_dir}/litespeed/conf.d/20-pgsql.ini
%{php_dir}/apache2/conf.d/20-pgsql.ini
%config(noreplace) %{php_dir}/mods-available/pdo_pgsql.ini
%{php_dir}/cli/conf.d/20-pdo_pgsql.ini
%{php_dir}/fpm/conf.d/20-pdo_pgsql.ini
%{php_dir}/cgi/conf.d/20-pdo_pgsql.ini
%{php_dir}/embed/conf.d/20-pdo_pgsql.ini
%{php_dir}/phpdbg/conf.d/20-pdo_pgsql.ini
%{php_dir}/litespeed/conf.d/20-pdo_pgsql.ini
%{php_dir}/apache2/conf.d/20-pdo_pgsql.ini

%files -n php%{php_fullver}-readline
%{php_extdir}/readline.so
%config(noreplace) %{php_dir}/mods-available/readline.ini
%{php_dir}/cli/conf.d/20-readline.ini
%{php_dir}/fpm/conf.d/20-readline.ini
%{php_dir}/cgi/conf.d/20-readline.ini
%{php_dir}/embed/conf.d/20-readline.ini
%{php_dir}/phpdbg/conf.d/20-readline.ini
%{php_dir}/litespeed/conf.d/20-readline.ini
%{php_dir}/apache2/conf.d/20-readline.ini

%files -n php%{php_fullver}-snmp
%{php_extdir}/snmp.so
%config(noreplace) %{php_dir}/mods-available/snmp.ini
%{php_dir}/cli/conf.d/20-snmp.ini
%{php_dir}/fpm/conf.d/20-snmp.ini
%{php_dir}/cgi/conf.d/20-snmp.ini
%{php_dir}/embed/conf.d/20-snmp.ini
%{php_dir}/phpdbg/conf.d/20-snmp.ini
%{php_dir}/litespeed/conf.d/20-snmp.ini
%{php_dir}/apache2/conf.d/20-snmp.ini

%files -n php%{php_fullver}-soap
%{php_extdir}/soap.so
%config(noreplace) %{php_dir}/mods-available/soap.ini
%{php_dir}/cli/conf.d/20-soap.ini
%{php_dir}/fpm/conf.d/20-soap.ini
%{php_dir}/cgi/conf.d/20-soap.ini
%{php_dir}/embed/conf.d/20-soap.ini
%{php_dir}/phpdbg/conf.d/20-soap.ini
%{php_dir}/litespeed/conf.d/20-soap.ini
%{php_dir}/apache2/conf.d/20-soap.ini

%files -n php%{php_fullver}-sqlite3
%{php_extdir}/sqlite3.so
%{php_extdir}/pdo_sqlite.so
%config(noreplace) %{php_dir}/mods-available/sqlite3.ini
%{php_dir}/cli/conf.d/20-sqlite3.ini
%{php_dir}/fpm/conf.d/20-sqlite3.ini
%{php_dir}/cgi/conf.d/20-sqlite3.ini
%{php_dir}/embed/conf.d/20-sqlite3.ini
%{php_dir}/phpdbg/conf.d/20-sqlite3.ini
%{php_dir}/litespeed/conf.d/20-sqlite3.ini
%{php_dir}/apache2/conf.d/20-sqlite3.ini
%config(noreplace) %{php_dir}/mods-available/pdo_sqlite.ini
%{php_dir}/cli/conf.d/20-pdo_sqlite.ini
%{php_dir}/fpm/conf.d/20-pdo_sqlite.ini
%{php_dir}/cgi/conf.d/20-pdo_sqlite.ini
%{php_dir}/embed/conf.d/20-pdo_sqlite.ini
%{php_dir}/phpdbg/conf.d/20-pdo_sqlite.ini
%{php_dir}/litespeed/conf.d/20-pdo_sqlite.ini
%{php_dir}/apache2/conf.d/20-pdo_sqlite.ini

%files -n php%{php_fullver}-tidy
%{php_extdir}/tidy.so
%config(noreplace) %{php_dir}/mods-available/tidy.ini
%{php_dir}/cli/conf.d/20-tidy.ini
%{php_dir}/fpm/conf.d/20-tidy.ini
%{php_dir}/cgi/conf.d/20-tidy.ini
%{php_dir}/embed/conf.d/20-tidy.ini
%{php_dir}/phpdbg/conf.d/20-tidy.ini
%{php_dir}/litespeed/conf.d/20-tidy.ini
%{php_dir}/apache2/conf.d/20-tidy.ini

%files -n php%{php_fullver}-xml
%{php_extdir}/dom.so
%{php_extdir}/simplexml.so
%{php_extdir}/xml.so
%{php_extdir}/xmlreader.so
%{php_extdir}/xmlwriter.so
%{php_extdir}/xsl.so
%config(noreplace) %{php_dir}/mods-available/dom.ini
%{php_dir}/cli/conf.d/20-dom.ini
%{php_dir}/fpm/conf.d/20-dom.ini
%{php_dir}/cgi/conf.d/20-dom.ini
%{php_dir}/embed/conf.d/20-dom.ini
%{php_dir}/phpdbg/conf.d/20-dom.ini
%{php_dir}/litespeed/conf.d/20-dom.ini
%{php_dir}/apache2/conf.d/20-dom.ini
%config(noreplace) %{php_dir}/mods-available/simplexml.ini
%{php_dir}/cli/conf.d/20-simplexml.ini
%{php_dir}/fpm/conf.d/20-simplexml.ini
%{php_dir}/cgi/conf.d/20-simplexml.ini
%{php_dir}/embed/conf.d/20-simplexml.ini
%{php_dir}/phpdbg/conf.d/20-simplexml.ini
%{php_dir}/litespeed/conf.d/20-simplexml.ini
%{php_dir}/apache2/conf.d/20-simplexml.ini
%config(noreplace) %{php_dir}/mods-available/xml.ini
%{php_dir}/cli/conf.d/15-xml.ini
%{php_dir}/fpm/conf.d/15-xml.ini
%{php_dir}/cgi/conf.d/15-xml.ini
%{php_dir}/embed/conf.d/15-xml.ini
%{php_dir}/phpdbg/conf.d/15-xml.ini
%{php_dir}/litespeed/conf.d/15-xml.ini
%{php_dir}/apache2/conf.d/15-xml.ini
%config(noreplace) %{php_dir}/mods-available/xmlreader.ini
%{php_dir}/cli/conf.d/20-xmlreader.ini
%{php_dir}/fpm/conf.d/20-xmlreader.ini
%{php_dir}/cgi/conf.d/20-xmlreader.ini
%{php_dir}/embed/conf.d/20-xmlreader.ini
%{php_dir}/phpdbg/conf.d/20-xmlreader.ini
%{php_dir}/litespeed/conf.d/20-xmlreader.ini
%{php_dir}/apache2/conf.d/20-xmlreader.ini
%config(noreplace) %{php_dir}/mods-available/xmlwriter.ini
%{php_dir}/cli/conf.d/20-xmlwriter.ini
%{php_dir}/fpm/conf.d/20-xmlwriter.ini
%{php_dir}/cgi/conf.d/20-xmlwriter.ini
%{php_dir}/embed/conf.d/20-xmlwriter.ini
%{php_dir}/phpdbg/conf.d/20-xmlwriter.ini
%{php_dir}/litespeed/conf.d/20-xmlwriter.ini
%{php_dir}/apache2/conf.d/20-xmlwriter.ini
%config(noreplace) %{php_dir}/mods-available/xsl.ini
%{php_dir}/cli/conf.d/20-xsl.ini
%{php_dir}/fpm/conf.d/20-xsl.ini
%{php_dir}/cgi/conf.d/20-xsl.ini
%{php_dir}/embed/conf.d/20-xsl.ini
%{php_dir}/phpdbg/conf.d/20-xsl.ini
%{php_dir}/litespeed/conf.d/20-xsl.ini
%{php_dir}/apache2/conf.d/20-xsl.ini

%files -n php%{php_fullver}-zip
%{php_extdir}/zip.so
%config(noreplace) %{php_dir}/mods-available/zip.ini
%{php_dir}/cli/conf.d/20-zip.ini
%{php_dir}/fpm/conf.d/20-zip.ini
%{php_dir}/cgi/conf.d/20-zip.ini
%{php_dir}/embed/conf.d/20-zip.ini
%{php_dir}/phpdbg/conf.d/20-zip.ini
%{php_dir}/litespeed/conf.d/20-zip.ini
%{php_dir}/apache2/conf.d/20-zip.ini
%if %{with interbase}

%files -n php%{php_fullver}-interbase
%{php_extdir}/pdo_firebird.so
%config(noreplace) %{php_dir}/mods-available/pdo_firebird.ini
%{php_dir}/cli/conf.d/20-pdo_firebird.ini
%{php_dir}/fpm/conf.d/20-pdo_firebird.ini
%{php_dir}/cgi/conf.d/20-pdo_firebird.ini
%{php_dir}/embed/conf.d/20-pdo_firebird.ini
%{php_dir}/phpdbg/conf.d/20-pdo_firebird.ini
%{php_dir}/litespeed/conf.d/20-pdo_firebird.ini
%{php_dir}/apache2/conf.d/20-pdo_firebird.ini
%endif
%if %{with sybase}

%files -n php%{php_fullver}-sybase
%{php_extdir}/pdo_dblib.so
%config(noreplace) %{php_dir}/mods-available/pdo_dblib.ini
%{php_dir}/cli/conf.d/20-pdo_dblib.ini
%{php_dir}/fpm/conf.d/20-pdo_dblib.ini
%{php_dir}/cgi/conf.d/20-pdo_dblib.ini
%{php_dir}/embed/conf.d/20-pdo_dblib.ini
%{php_dir}/phpdbg/conf.d/20-pdo_dblib.ini
%{php_dir}/litespeed/conf.d/20-pdo_dblib.ini
%{php_dir}/apache2/conf.d/20-pdo_dblib.ini
%endif
%if (%{php_branch} == 83) && %{with imap}

%files -n php%{php_fullver}-imap
%{php_extdir}/imap.so
%config(noreplace) %{php_dir}/mods-available/imap.ini
%{php_dir}/cli/conf.d/20-imap.ini
%{php_dir}/fpm/conf.d/20-imap.ini
%{php_dir}/cgi/conf.d/20-imap.ini
%{php_dir}/embed/conf.d/20-imap.ini
%{php_dir}/phpdbg/conf.d/20-imap.ini
%{php_dir}/litespeed/conf.d/20-imap.ini
%{php_dir}/apache2/conf.d/20-imap.ini
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with pspell}

%files -n php%{php_fullver}-pspell
%{php_extdir}/pspell.so
%config(noreplace) %{php_dir}/mods-available/pspell.ini
%{php_dir}/cli/conf.d/20-pspell.ini
%{php_dir}/fpm/conf.d/20-pspell.ini
%{php_dir}/cgi/conf.d/20-pspell.ini
%{php_dir}/embed/conf.d/20-pspell.ini
%{php_dir}/phpdbg/conf.d/20-pspell.ini
%{php_dir}/litespeed/conf.d/20-pspell.ini
%{php_dir}/apache2/conf.d/20-pspell.ini
%endif
%if (%{php_branch} == 83 || %{php_branch} == 74) && %{with opcache}

%files -n php%{php_fullver}-opcache
%{php_extdir}/opcache.so
%config(noreplace) %{php_dir}/mods-available/opcache.ini
%{php_dir}/cli/conf.d/10-opcache.ini
%{php_dir}/fpm/conf.d/10-opcache.ini
%{php_dir}/cgi/conf.d/10-opcache.ini
%{php_dir}/embed/conf.d/10-opcache.ini
%{php_dir}/phpdbg/conf.d/10-opcache.ini
%{php_dir}/litespeed/conf.d/10-opcache.ini
%{php_dir}/apache2/conf.d/10-opcache.ini
%endif
%if (%{php_branch} == 74) && %{with json}

%files -n php%{php_fullver}-json
%{php_extdir}/json.so
%config(noreplace) %{php_dir}/mods-available/json.ini
%{php_dir}/cli/conf.d/20-json.ini
%{php_dir}/fpm/conf.d/20-json.ini
%{php_dir}/cgi/conf.d/20-json.ini
%{php_dir}/embed/conf.d/20-json.ini
%{php_dir}/phpdbg/conf.d/20-json.ini
%{php_dir}/litespeed/conf.d/20-json.ini
%{php_dir}/apache2/conf.d/20-json.ini
%endif

%pre -n php%{php_fullver}-fpm
getent group %{php_fpm_group} >/dev/null || groupadd -r %{php_fpm_group} 2>/dev/null || :
getent passwd %{php_fpm_user} >/dev/null || \
  useradd -r -g %{php_fpm_group} -d /var/lib/php -s /sbin/nologin -c "PHP FPM" %{php_fpm_user} 2>/dev/null || :

%post -n php%{php_fullver}-fpm
%systemd_post php%{php_fullver}-fpm.service
%tmpfiles_create php%{php_fullver}-fpm.conf 2>/dev/null || :

%preun -n php%{php_fullver}-fpm
%systemd_preun php%{php_fullver}-fpm.service

%postun -n php%{php_fullver}-fpm
%systemd_postun_with_restart php%{php_fullver}-fpm.service

%changelog
* Tue Dec 29 2026 Sailantis <noreply@sailantis.dev> - 4
- PHP 7.4: update Sury packaging to 7.4.33-44+debsuryorg24.04.1+1

* Thu Dec 24 2026 Sailantis <noreply@sailantis.dev> - 3
- php*-devel: install sapi/embed/php_embed.h so the embed SDK header set is complete
- Release bump so the rebuilt packages replace the existing ones

* Thu Dec 24 2026 Sailantis <noreply@sailantis.dev> - 2
- PHP 8.3: backport the fixes Ondrej Sury carries on top of 8.3.38 upstream:
  the fpm_status_export_to_zval() null dereference, the SSLv3 guards for OpenSSL 4.0,
  and drop the remote W3C validator icon from the FPM status page
- Release bump so the rebuilt packages replace the existing ones

* Wed Dec 23 2026 Sailantis <noreply@sailantis.dev> - 8.5.14-1
- Initial package
