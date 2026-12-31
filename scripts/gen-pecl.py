#!/usr/bin/env python3
"""Generate the OBS package directories for the 11 PECL extension modules.

Usage: gen-pecl.py [outdir]     (run as: scripts/gen-pecl.py obs/packages)

Every extension is one OBS multibuild package with the same four flavors as the `php` package
(8.5-nts, 8.5-zts, 8.3-nts, 8.3-zts) and builds against those packages.

Per extension directory <outdir>/php-<name>/:
  _service            download_url of https://pecl.php.net/get/<name>-<ver>.tgz
  _multibuild         the four flavors
  <flavor>.dsc        deb recipe: Source php<v>[-zts]-<name>, DEBTRANSFORM-TAR
  build.script        deb recipe hook: picks the flavor from ../SOURCES.DEB/*.dsc, rewrites
                      debian/control and debian/changelog for that flavor, runs
                      dpkg-buildpackage
  debian.control      shared flat debian/control (placeholder php<v>[-zts]-<name>)
  debian.rules        shared dh rules: phpize<v>, ./configure --with-php-config=...
  debian.changelog    shared one-entry changelog
  <flavor>.spec       rpm recipe (%include body.inc)
  body.inc            shared rpm body

The deb and rpm binary package is php<v>[-zts]-<name> in the Ondrej Sury layout:
  /usr/lib/php/<api>[-zts]/<ext>.so
  /etc/php/<v>[-zts]/mods-available/<ext>.ini + conf.d symlinks in all seven SAPIs
"""
import os
import sys

OUTDIR = sys.argv[1] if len(sys.argv) > 1 else '/tmp/pecl-out'

FLAVORS = [
    # flavor, php_ver, php_api, zts
    ('8.5-nts', '8.5', '20250925', False),
    ('8.5-zts', '8.5', '20250925', True),
    ('8.3-nts', '8.3', '20230831', False),
    ('8.3-zts', '8.3', '20230831', True),
]
SAPIS = ['cli', 'fpm', 'cgi', 'embed', 'phpdbg', 'litespeed', 'apache2']

# Runtime package dependencies between extensions. A module whose `zend_module_dep` names
# another module refuses to load into an interpreter that does not have it:
#   swoole -> curl   ("Cannot load module \"swoole\" because required module \"curl\" is not loaded")
# Upstream (ondrej) declares php8.5-curl for swoole for the same reason.
RUNTIME_DEPS = {
    'swoole': ['curl'],
}

# Package release per extension (the -<rel> suffix, and the Debian changelog version).
# Bump it whenever a recipe change has to reach installed systems: a rebuild with the same
# version and release is never delivered as an upgrade.
RELEASES = {
    'swoole': 2,
}

PECLS = [
    dict(name='redis', ver='6.4.0', directive='extension',
         debs=['liblz4-dev', 'libzstd-dev'],
         rpms={'fedora': ['lz4-devel', 'libzstd-devel'],
               'suse': ['liblz4-devel', 'libzstd-devel'],
               'rhel': ['lz4-devel', 'libzstd-devel']},
         opts=['--enable-redis', '--enable-redis-json', '--enable-redis-zstd',
               '--with-libzstd', '--enable-redis-lz4', '--with-liblz4',
               '--enable-redis-lzf'],
         summary='PHP extension for interfacing with key-value stores',
         mods=['redis']),
    dict(name='apcu', ver='5.2.0', directive='extension', debs=[],
         rpms={'fedora': [], 'suse': [], 'rhel': []},
         opts=['--enable-apcu'], summary='APC User Cache', mods=['apcu']),
    # 3.2.17RC1 is the first release that compiles on PHP 8.5 (php_smart_string.h ->
    # zend_smart_string.h); 3.2.16 fails with "ext/standard/php_smart_string.h: No such
    # file or directory" on the 8.5 flavors.
    dict(name='igbinary', ver='3.2.17RC1', directive='extension', debs=[],
         rpms={'fedora': [], 'suse': [], 'rhel': []},
         opts=['--enable-igbinary'], summary='igbinary serializer for PHP',
         mods=['igbinary']),
    dict(name='msgpack', ver='3.0.1', directive='extension', debs=[],
         rpms={'fedora': [], 'suse': [], 'rhel': []},
         opts=['--with-msgpack'], summary='MessagePack serializer for PHP',
         mods=['msgpack']),
    dict(name='mongodb', ver='2.6.0', directive='extension',
         debs=['libssl-dev', 'libsasl2-dev', 'zlib1g-dev', 'libzstd-dev',
               'libsnappy-dev', 'libicu-dev'],
         rpms={'fedora': ['openssl-devel', 'cyrus-sasl-devel', 'zlib-devel',
                          'libzstd-devel', 'snappy-devel', 'libicu-devel'],
               'suse': ['libopenssl-devel', 'cyrus-sasl-devel', 'zlib-devel',
                        'libzstd-devel', 'snappy-devel', 'libicu-devel'],
               'rhel': ['openssl-devel', 'cyrus-sasl-devel', 'zlib-devel',
                        'libzstd-devel', 'snappy-devel', 'libicu-devel']},
         opts=['--enable-mongodb'], summary='MongoDB driver for PHP',
         mods=['mongodb']),
    dict(name='imagick', ver='3.8.1', directive='extension',
         debs=['libmagickcore-dev', 'libmagickwand-dev'],
         rpms={'fedora': ['ImageMagick-devel'], 'suse': ['ImageMagick-devel'],
               'rhel': ['ImageMagick-devel']},
         opts=['--with-imagick'], summary='ImageMagick wrapper for PHP',
         mods=['imagick']),
    dict(name='xdebug', ver='3.5.3', directive='zend_extension', debs=[],
         rpms={'fedora': [], 'suse': [], 'rhel': []},
         opts=['--enable-xdebug'], summary='Xdebug debugger and profiler for PHP',
         mods=['xdebug']),
    dict(name='uuid', ver='1.3.0', directive='extension',
         debs=['uuid-dev'],
         rpms={'fedora': ['libuuid-devel'], 'suse': ['libuuid-devel'],
               'rhel': ['libuuid-devel']},
         opts=['--with-uuid'], summary='UUID extension for PHP',
         mods=['uuid']),
    dict(name='yaml', ver='2.3.0', directive='extension',
         debs=['libyaml-dev'],
         rpms={'fedora': ['libyaml-devel'], 'suse': ['libyaml-devel'],
               'rhel': ['libyaml-devel']},
         opts=['--with-yaml'], summary='YAML parser and emitter for PHP',
         mods=['yaml']),
    dict(name='memcached', ver='3.4.0', directive='extension',
         debs=['libmemcached-dev | libmemcached-awesome-dev', 'zlib1g-dev', 'libsasl2-dev'],
         rpms={'fedora': ['libmemcached-awesome-devel', 'zlib-devel', 'cyrus-sasl-devel'],
               'suse': ['libmemcached-devel', 'zlib-devel', 'cyrus-sasl-devel'],
               'rhel': ['libmemcached-awesome-devel', 'zlib-devel', 'cyrus-sasl-devel']},
         opts=['--enable-memcached'], summary='memcached extension for PHP',
         mods=['memcached']),
    dict(name='swoole', ver='6.3.2', directive='extension',
         debs=['libssl-dev', 'libcurl4-openssl-dev | libcurl-dev', 'zlib1g-dev',
               'libc-ares-dev', 'libbrotli-dev', 'libzstd-dev'],
         rpms={'fedora': ['openssl-devel', 'libcurl-devel', 'zlib-devel',
                          'c-ares-devel', 'brotli-devel', 'libzstd-devel'],
               'suse': ['libopenssl-devel', 'libcurl-devel', 'zlib-devel',
                        'c-ares-devel', 'libbrotli-devel', 'libzstd-devel'],
               'rhel': ['openssl-devel', 'libcurl-devel', 'zlib-devel',
                        'c-ares-devel', 'brotli-devel', 'libzstd-devel']},
         opts=['--enable-swoole', '--enable-swoole-curl', '--enable-cares',
               '--enable-brotli', '--enable-zstd'],
         summary='Swoole coroutine and async programming framework for PHP',
         mods=['swoole']),
]


# Architectures to exclude, keyed by extension name: list of (repository, arch).
# EL_9 aarch64: OBS's download-on-demand index for Fedora:EPEL:9 aarch64 is frozen at
# ImageMagick 6.9.13.56 (upstream now serves 6.9.13.63), so imagick's ImageMagick-devel
# BuildRequires can never be downloaded and every flavor stays "blocked". Excluding the arch
# makes OBS report the flavor as excluded instead; EL_9 x86_64 and all other repositories
# still build imagick.
ARCH_EXCLUSIONS = {
    'imagick': [('EL_9', 'aarch64')],
}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='\n') as fh:
        fh.write(text)


def release(p):
    return RELEASES.get(p['name'], 1)


def fullver(ver, zts):
    return ver + ('-zts' if zts else '')


def pkgname(ver, zts, name):
    return 'php%s-%s' % (fullver(ver, zts), name)


def gen_service(p):
    return (
        '<services>\n'
        '  <service name="download_url">\n'
        '    <param name="url">https://pecl.php.net/get/%s-%s.tgz</param>\n'
        '    <param name="filename">%s-%s.tgz</param>\n'
        '  </service>\n'
        '</services>\n' % (p['name'], p['ver'], p['name'], p['ver']))


def gen_multibuild():
    # buildemptyflavor is an attribute of <multibuild>; with it set to false the
    # master package is excluded and only the four flavor packages build.
    out = ['<multibuild buildemptyflavor="false">\n']
    for f, _, _, _ in FLAVORS:
        out.append('  <flavor>%s</flavor>\n' % f)
    out.append('</multibuild>\n')
    return ''.join(out)


def gen_dsc(p, ver, zts):
    fv = fullver(ver, zts)
    deps = ['debhelper (>= 10~)']
    deps.extend(p['debs'])
    deps.append('php%s-cli' % fv)
    deps.append('php%s-dev' % fv)
    return (
        'Format: 3.0 (quilt)\n'
        'Source: %s\n'
        'Architecture: any\n'
        'Version: %s-%s\n'
        'Maintainer: Sailantis <noreply@sailantis.dev>\n'
        'Build-Depends: %s\n'
        'DEBTRANSFORM-TAR: %s-%s.tgz\n'
        'OBS-DCH-RELEASE: %s\n'
        % (pkgname(ver, zts, p['name']), p['ver'], release(p),
           ',\n               '.join(deps), p['name'], p['ver'], release(p)))


def gen_deb_control(p):
    # Flavor-neutral: build.script rewrites @PHP_FULLVER@ / @PHP_NAME@ / @DEPS@ per flavor.
    # The binary package is named php<v>[-zts]-<name>, the source package likewise.
    deps = ['debhelper-compat (= 13)', 'php@PHP_FULLVER@-cli', 'php@PHP_FULLVER@-dev']
    deps.extend(p['debs'])
    out = []
    out.append('Source: php@PHP_FULLVER@-%s\n' % p['name'])
    out.append('Section: php\n')
    out.append('Priority: optional\n')
    out.append('Maintainer: Sailantis <noreply@sailantis.dev>\n')
    out.append('Build-Depends: %s\n' % ',\n               '.join(deps))
    out.append('Standards-Version: 4.6.2\n')
    out.append('Homepage: https://pecl.php.net/package/%s\n' % p['name'])
    out.append('\n')
    out.append('Package: php@PHP_FULLVER@-%s\n' % p['name'])
    out.append('Architecture: amd64 arm64\n')
    out.append('Depends: ${shlibs:Depends}, ${misc:Depends}, php@PHP_FULLVER@-common%s\n'
               % ''.join(', php@PHP_FULLVER@-%s' % dep for dep in RUNTIME_DEPS.get(p['name'], [])))
    out.append('Provides: php-%s, php@PHP_FULLVER@-%s\n' % (p['name'], p['name']))
    out.append('Description: %s\n' % p['summary'])
    out.append(' The %s PECL extension for PHP @PHP_FULLVER@.\n' % p['name'])
    return ''.join(out)


def gen_deb_rules(p):
    opts = ' '.join(p['opts'])
    # PECL tarballs unpack into a second-level directory (<name>-<ver>/...); build there.
    # @PHP_FULLVER@ and @PHP_EXTDIR@ are substituted by build.script for the flavor.
    return (
        '#!/usr/bin/make -f\n'
        '%%:\n'
        '\tdh $@\n'
        '\n'
        'PECL_SRC := $(firstword $(wildcard %(name)s-*))\n'
        '\n'
        '# Same flags the php package builds the engine with (php body.inc): the\n'
        '# compiler takes the last -O, so -O3 overrides the dpkg -O2.\n'
        'DPKG_EXPORT_BUILDFLAGS = 1\n'
        'DEB_CFLAGS_MAINT_APPEND += -O3 -fno-plt -fno-semantic-interposition\n'
        'DEB_CXXFLAGS_MAINT_APPEND += -O3 -fno-plt -fno-semantic-interposition\n'
        'export DEB_CFLAGS_MAINT_APPEND DEB_CXXFLAGS_MAINT_APPEND\n'
        'include /usr/share/dpkg/default.mk\n'
        '\n'
        'override_dh_auto_configure:\n'
        '\tcd $(PECL_SRC) && phpize@PHP_FULLVER@ && ./configure --with-php-config=/usr/bin/php-config@PHP_FULLVER@ %(opts)s\n'
        '\n'
        'override_dh_auto_build:\n'
        '\t$(MAKE) -C $(PECL_SRC)\n'
        '\n'
        'override_dh_auto_test:\n'
        '\n'
        'override_dh_auto_install:\n'
        '\td=debian/php@PHP_FULLVER@-%(name)s; \\\n'
        '\tinstall -Dm755 $(PECL_SRC)/modules/%(ext)s.so $$d@PHP_EXTDIR@/%(ext)s.so; \\\n'
        '\tinstall -d $$d/etc/php/@PHP_FULLVER@/mods-available; \\\n'
        '\tprintf "; configuration for php %(ext)s module\\n; priority=20\\n%(directive)s=%(ext)s.so\\n" > $$d/etc/php/@PHP_FULLVER@/mods-available/%(ext)s.ini; \\\n'
        '\tfor s in %(sapis)s; do \\\n'
        '\t  install -d $$d/etc/php/@PHP_FULLVER@/$$s/conf.d; \\\n'
        '\t  ln -s ../../mods-available/%(ext)s.ini $$d/etc/php/@PHP_FULLVER@/$$s/conf.d/20-%(ext)s.ini; \\\n'
        '\tdone\n'
        '\n'
        'override_dh_auto_clean:\n'
        '\trm -rf $(PECL_SRC)/modules $(PECL_SRC)/build\n'
        '\tfind $(PECL_SRC) -name .libs -prune -exec rm -rf {} +\n'
        '\trm -f $(PECL_SRC)/configure $(PECL_SRC)/config.status $(PECL_SRC)/config.h\n'
        '\trm -f $(PECL_SRC)/libtool $(PECL_SRC)/Makefile $(PECL_SRC)/Makefile.fragments\n'
        '\trm -f $(PECL_SRC)/Makefile.objects $(PECL_SRC)/Makefile.global\n'
        '\trm -f $(PECL_SRC)/aclocal.m4 $(PECL_SRC)/buildconf $(PECL_SRC)/run-tests.php\n'
        '\tfind $(PECL_SRC) -name "*.lo" -o -name "*.o" -o -name "*.la" -o -name "*.dep" | xargs rm -f\n'
        '\tfind $(PECL_SRC) -name "*.gcno" -o -name "*.gcda" | xargs rm -f\n'
        % dict(name=p['name'], ext=p['mods'][0], opts=opts,
               directive=p['directive'], sapis=' '.join(SAPIS)))

def gen_deb_changelog(p):
    entry = '  * Initial package.\n'
    if release(p) > 1:
        deps = RUNTIME_DEPS.get(p['name'], [])
        if deps:
            entry = ('  * Depend on %s: the module lists it in zend_module_dep, so PHP\n'
                     '    refuses to load the extension into an interpreter without it.\n'
                     % ', '.join('php@PHP_FULLVER@-%s' % d for d in deps))
    return (
        'php@PHP_FULLVER@-%s (@PECL_DEBVER@) unstable; urgency=medium\n'
        '\n'
        '%s'
        '\n'
        ' -- Sailantis <noreply@sailantis.dev>  %s 00:00:00 +0000\n'
        % (p['name'], entry,
           'Mon, 28 Dec 2026' if release(p) > 1 else 'Wed, 23 Dec 2026'))


def gen_rpm_changelog(p):
    """The RPM changelog body for the current release (rpmlint wants version-release here)."""
    deps = RUNTIME_DEPS.get(p['name'], [])
    if release(p) > 1 and deps:
        return ('- Depend on %s: the module lists it in zend_module_dep, so PHP refuses to\n'
                '  load the extension into an interpreter without it\n'
                % ', '.join('php<v>-%s' % d for d in deps))
    return '- Initial package\n'


def changelog_date(p):
    """The changelog date: the initial packaging date until a release bump says otherwise."""
    return 'Mon Dec 28 2026' if release(p) > 1 else 'Wed Dec 23 2026'


def gen_build_script(p):
    # Modelled on the php package's build.script: OBS sources this instead of running
    # dpkg-buildpackage directly. The flavor is derived from ../SOURCES.DEB/*.dsc, whose
    # Source field is php<fullver>-<name>.
    return (
        '# OBS deb recipe for the PECL package %(name)s: OBS sources this file after\n'
        '# `dpkg-source -x` and runs it instead of a plain dpkg-buildpackage. It must\n'
        '# end in dpkg-buildpackage; OBS appends its own options (e.g. --host-type) via\n'
        '# "$@".\n'
        '#\n'
        '# The recipe file name (and with it the multibuild flavor) is not visible here,\n'
        '# but ../SOURCES.DEB/*.dsc is debtransform\'s output for this very flavor.\n'
        '\n'
        'set -e\n'
        '\n'
        'dsc=\n'
        'for f in ../SOURCES.DEB/*.dsc; do dsc="$f"; done\n'
        'test -n "$dsc" || { echo "build.script: no .dsc in ../SOURCES.DEB" >&2; exit 1; }\n'
        '\n'
        'src=$(sed -n "s/^Source: //p" "$dsc")\n'
        'case "$src" in\n'
        '  php8.5-zts-*) fullver=8.5-zts; api=20250925-zts ;;\n'
        '  php8.5-*)     fullver=8.5;     api=20250925 ;;\n'
        '  php8.3-zts-*) fullver=8.3-zts; api=20230831-zts ;;\n'
        '  php8.3-*)     fullver=8.3;     api=20230831 ;;\n'
        '  *) echo "build.script: unknown source package $src" >&2; exit 1 ;;\n'
        'esac\n'
        'extdir="/usr/lib/php/$api"\n'
        'echo "build.script: flavor $fullver (api $api, source $src)"\n'
        '\n'
        'sed -i \\\n'
        '  -e "s|@PHP_FULLVER@|$fullver|g" \\\n'
        '  -e "s|@PHP_EXTDIR@|$extdir|g" \\\n'
        '  -e "s|@PECL_DEBVER@|%(ver)s-%(rel)s|g" \\\n'
        '  debian/control debian/rules debian/changelog\n'
        '\n'
        'exec dpkg-buildpackage -us -uc "$@"\n'
        % dict(name=p['name'], ver=p['ver'], rel=release(p)))

def gen_rpm_excludearch(p):
    # OBS prepends "%define _repository <repository name>" to the build configuration for the
    # repository being built, so the guard scopes the exclusion to the named repository.
    out = ''
    for repo, arch in ARCH_EXCLUSIONS.get(p['name'], []):
        out += ('%%if 0%%{?rhel} && "%%_repository" == "%s"\n'
                'ExcludeArch: %s\n'
                '%%endif\n' % (repo, arch))
    return out


def gen_rpm_body(p):
    mods = ' '.join(p['mods'])
    opts = ' '.join(p['opts'])
    br_fedora = ' '.join(p['rpms']['fedora'])
    br_suse = ' '.join(p['rpms']['suse'])
    br_rhel = ' '.join(p['rpms']['rhel'])
    br = {}
    for k, v in (('fedora', br_fedora), ('suse', br_suse), ('rhel', br_rhel)):
        br[k] = ('BuildRequires:  ' + v + '\n') if v else ''
    return r'''# Shared RPM spec body for the Volucer PECL package %(name)s.
#
# The including <flavor>.spec defines:
#   php_ver        8.5 / 8.3
#   php_branch_api 20250925 / 20230831
#   php_zts        1 on the thread-safe flavors
#
# Builds against php%%{php_fullver}-devel / php%%{php_fullver}-common from this project.

%%global php_fullver  %%{php_ver}%%{?php_zts:-zts}
%%global php_apiver   %%{php_branch_api}%%{?php_zts:-zts}
%%global php_libdir   /usr/lib/php
%%global php_extdir   %%{php_libdir}/%%{php_apiver}
%%global php_dir      /etc/php/%%{php_fullver}

%%global _lto_cflags %%{nil}

Name:           php%%{php_fullver}-%(name)s
Version:        %(ver)s
Release:        %(rel)s%%{?dist}
Summary:        %(summary)s

License:        PHP-3.01 and MIT and BSD-3-Clause
URL:            https://pecl.php.net/package/%(name)s
Source0:        %(name)s-%(ver)s.tgz

BuildRequires:  gcc gcc-c++ make autoconf pkgconf-pkg-config
BuildRequires:  php%%{php_fullver}-devel
BuildRequires:  php%%{php_fullver}-common
%(runtime_requires)s%(excludearch)s%%if 0%%{?fedora}
%(br_fedora)s%%endif
%%if 0%%{?rhel}
%(br_rhel)s%%endif
%%if 0%%{?suse_version}
%(br_suse)s%%endif

%%description
%(summary)s, built for PHP %%{php_fullver} in the Ondrej Sury layout.

%%prep
%%autosetup -n %(name)s-%(ver)s

%%build
export EXTENSION_DIR=%%{php_extdir}
# Same flags the php package builds the engine with (see the php package's body.inc);
# the compiler's last -O wins. SUSE does not export CFLAGS to %%build, hence %%{optflags}.
CFLAGS="${CFLAGS:-%%{optflags}} -O3 -fno-plt -fno-semantic-interposition"
CXXFLAGS="${CXXFLAGS:-%%{optflags}} -O3 -fno-plt -fno-semantic-interposition"
export CFLAGS CXXFLAGS
phpize%%{php_fullver}
./configure --with-php-config=%%{_bindir}/php-config%%{php_fullver} %(opts)s
make %%{?_smp_mflags}

%%install
install -d %%{buildroot}%%{php_extdir}
install -Dm755 modules/*.so %%{buildroot}%%{php_extdir}/
install -d %%{buildroot}%%{php_dir}/mods-available
for sapi in %(sapis)s; do
  install -d %%{buildroot}%%{php_dir}/$sapi/conf.d
done
for so in %%{buildroot}%%{php_extdir}/*.so; do
  mod=$(basename "$so" .so)
  ini=%%{buildroot}%%{php_dir}/mods-available/${mod}.ini
  printf '; configuration for php %%s module\n; priority=20\n%(directive)s=%%s.so\n' \
    "$mod" "$mod" > "$ini"
  for sapi in %(sapis)s; do
    ln -s ../../mods-available/${mod}.ini %%{buildroot}%%{php_dir}/$sapi/conf.d/20-${mod}.ini
  done
done

%%check
for m in %(mods)s; do
  test -f %%{buildroot}%%{php_extdir}/$m.so
  ! ldd %%{buildroot}%%{php_extdir}/$m.so | grep -q 'not found'
done
%%files
%%{php_extdir}/*.so
%%config(noreplace) %%{php_dir}/mods-available/*.ini
%(conffiles)s

%%changelog
* %(changelog_date)s Sailantis <noreply@sailantis.dev> - %(ver)s-%(rel)s
%(rpm_changelog)s''' % dict(name=p['name'], ver=p['ver'], summary=p['summary'], opts=opts,
           sapis=' '.join(SAPIS), mods=mods, directive=p['directive'],
           rel=release(p), rpm_changelog=gen_rpm_changelog(p),
           changelog_date=changelog_date(p),
           br_fedora=br['fedora'], br_suse=br['suse'], br_rhel=br['rhel'],
           runtime_requires=''.join('Requires:       php%%{php_fullver}-%s\n' % dep
                                    for dep in RUNTIME_DEPS.get(p['name'], [])),
           excludearch=gen_rpm_excludearch(p),
           conffiles='\n'.join('%%{php_dir}/%s/conf.d/*' % s for s in SAPIS))


def gen_thin_spec(p, ver, api, zts):
    out = '%%global php_ver        %s\n' % ver
    out += '%%global php_branch_api %s\n' % api
    if zts:
        out += '%global php_zts        1\n'
    out += '%include %{_sourcedir}/body.inc\n'
    return out


def main():
    for p in PECLS:
        d = os.path.join(OUTDIR, 'php-' + p['name'])
        write(os.path.join(d, '_service'), gen_service(p))
        write(os.path.join(d, '_multibuild'), gen_multibuild())
        write(os.path.join(d, 'body.inc'), gen_rpm_body(p))
        write(os.path.join(d, 'build.script'), gen_build_script(p))
        write(os.path.join(d, 'debian.control'), gen_deb_control(p))
        write(os.path.join(d, 'debian.rules'), gen_deb_rules(p))
        write(os.path.join(d, 'debian.changelog'), gen_deb_changelog(p))
        for flavor, ver, api, zts in FLAVORS:
            write(os.path.join(d, flavor + '.dsc'), gen_dsc(p, ver, zts))
            write(os.path.join(d, flavor + '.spec'), gen_thin_spec(p, ver, api, zts))
    print('wrote %d PECL packages to %s' % (len(PECLS), OUTDIR))


if __name__ == '__main__':
    main()
