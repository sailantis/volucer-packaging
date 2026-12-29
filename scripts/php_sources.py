"""Shared helpers for scripts/check-php.py and scripts/bump-php.py.

Reads the PHP pins from the repository (_service files, specs, .dsc) and fetches the current
release / packaging versions from php.net and packages.sury.org.
"""
import io
import json
import lzma
import re
import sys
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

PHPNET = 'https://www.php.net/releases/index.php?json&version={}'
SURYPKG = 'https://packages.sury.org/php/dists/{suite}/main/binary-amd64/Packages.xz'
SURYPOOL = 'https://packages.sury.org/php/pool/main/p/{pkg}/{pkg}_{ver}.debian.tar.xz'
PHPSRC_RELEASES = 'https://api.github.com/repos/php/php-src/releases?per_page=50'
HEADERS = {'User-Agent': 'volucer-packaging-php-watch'}

# Sury's debian revision carries the OS version after `debsuryorg`; map it to the suite codename.
SURIES = {'22.04': 'jammy', '24.04': 'noble', '26.04': 'resolute', '12': 'bookworm', '13': 'trixie'}
# Repo suite directory names used in .dsc file names (xUbuntu_24.04, Debian_13, ...).
DSC_SUITE = {'xUbuntu_22.04': '22.04', 'xUbuntu_24.04': '24.04', 'xUbuntu_26.04': '26.04',
             'Debian_12': '12', 'Debian_13': '13'}
OS_TAG_RE = re.compile(r'debsuryorg(' +
                       '|'.join(re.escape(k) for k in sorted(SURIES, key=len, reverse=True)) +
                       r')(?:\.|\+|$)')
SERIES_SNAPSHOT = Path('obs/packages/php/sury-patch-series.json')
# The snapshot is taken from the noble (24.04) tarballs, where all tracked branches exist.
SNAPSHOT_OS_TAG = '24.04'


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_json(url):
    return json.loads(fetch(url).decode('utf-8'))


def fetch_sury_series(pkg, ver, cache):
    """Ordered patch names from debian/patches/series in a Sury .debian.tar.xz (None if gone)."""
    url = SURYPOOL.format(pkg=pkg, ver=ver)
    if url in cache:
        return cache[url]
    try:
        data = fetch(url, timeout=90)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            cache[url] = None
            return None
        raise
    series = []
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:xz') as tar:
            members = [m for m in tar.getmembers() if m.name.endswith('patches/series')]
            if members:
                text = tar.extractfile(members[0]).read().decode('utf-8', 'replace')
                for line in text.splitlines():
                    line = line.strip()
                    if line and not line.startswith('#'):
                        series.append(line.split()[0])
    except (tarfile.TarError, lzma.LZMAError):
        cache[url] = None
        return None
    cache[url] = series
    return series


def parse_services(path):
    """-> list of {param: value} for every `download_url` service in a _service file."""
    text = path.read_text(encoding='utf-8')
    services = []
    for block in re.findall(r'<service name="download_url">(.*?)</service>', text, re.DOTALL):
        services.append(dict(re.findall(r'<param name="([^"]+)">([^<]*)</param>', block)))
    return services


def strip_epoch(version):
    return re.sub(r'^\d+:', '', version)


def sury_filename(branch, sury_version):
    """Debian tarball filename staged in the OBS package for a Sury source version.

    8.5.15-1+debsuryorg24.04.1+1 -> debian.8.5-24.04.1.tar.xz
    """
    m = re.search(r'debsuryorg(\d+(?:\.\d+)*)\+', sury_version)
    if not m:
        sys.exit(f'php_sources: cannot derive the OS suffix from Sury version {sury_version!r}')
    return f'debian.{branch}-{m.group(1)}.tar.xz'


def defaults_filename(defaults_version):
    """php-defaults tarball filename staged in the php-common OBS package."""
    return f'php-defaults-{defaults_version}.tar.xz'


def collect_pins(root):
    pins = {
        'upstream': {},       # branch -> version (php.net tarball in _service)
        'upstream_file': {},  # branch -> tarball filename as staged in the OBS package
        'sury': {},           # branch -> {os_tag: sury source version}
        'sury_file': {},      # (branch, os_tag) -> debian tarball filename in the OBS package
        'defaults': None,     # sury php-defaults version from _service
        'defaults_file': None,
    }
    for params in parse_services(root / 'obs/packages/php/_service'):
        url, filename = params.get('url', ''), params.get('filename', '')
        m = re.match(r'https://www\.php\.net/distributions/php-([0-9.]+)\.tar\.xz$', url)
        if m:
            branch = '.'.join(m.group(1).split('.')[:2])
            pins['upstream'][branch] = m.group(1)
            pins['upstream_file'][branch] = filename or url.rsplit('/', 1)[-1]
            continue
        m = re.match(r'https://packages\.sury\.org/php/pool/main/p/php([0-9]+\.[0-9]+)/'
                     r'php\1_([^/]+)\.debian\.tar\.xz$', url)
        if m:
            branch, ver = m.group(1), m.group(2)
            os_m = OS_TAG_RE.search(ver)
            if not os_m:
                sys.exit(f'php_sources: cannot determine the OS tag of {url}')
            os_tag = os_m.group(1)
            pins['sury'].setdefault(branch, {})[os_tag] = ver
            pins['sury_file'][(branch, os_tag)] = filename or url.rsplit('/', 1)[-1]
            continue
        sys.exit(f'php_sources: unrecognised php _service url: {url}')
    for params in parse_services(root / 'obs/packages/php-common/_service'):
        url = params.get('url', '')
        m = re.match(r'https://packages\.sury\.org/php/pool/main/p/php-defaults/'
                     r'php-defaults_([^/]+)\.tar\.xz$', url)
        if m:
            pins['defaults'] = m.group(1)
            pins['defaults_file'] = params.get('filename', '')
    if not pins['upstream'] or not pins['sury'] or not pins['defaults']:
        sys.exit('php_sources: could not read all pins from _service files')
    return pins


def parse_sury_index(suite):
    """-> ({'php8.5': source version, 'php8.3': ..., 'php7.4': ...}, php-defaults version)."""
    raw = lzma.decompress(fetch(SURYPKG.format(suite=suite), timeout=90))
    cli = {}
    defaults = None
    for stanza in raw.decode('utf-8', 'replace').split('\n\n'):
        fields = {}
        key = None
        for line in stanza.splitlines():
            if line[:1] in (' ', '\t') and key:
                fields[key] += '\n' + line.strip()
                continue
            if ':' in line:
                key, value = line.split(':', 1)
                key, fields[key.strip()] = key.strip(), value.strip()
        pkg = fields.get('Package', '')
        source = fields.get('Source', pkg)
        m = re.match(r'^(\S+)(?:\s+\(([^)]+)\))?$', source)
        if not m:
            continue
        src, srcver = m.group(1), m.group(2)
        if pkg in ('php8.5-cli', 'php8.3-cli', 'php7.4-cli'):
            cli[src] = srcver or strip_epoch(fields.get('Version', ''))
        if src == 'php-defaults' and srcver and 'debsuryorg' in srcver:
            # The distro's own php-defaults (95+...) shares the index; keep Sury's, highest one.
            if defaults is None or defaults_key(srcver) > defaults_key(defaults):
                defaults = srcver
    return cli, defaults


def defaults_key(version):
    m = re.match(r'^(\d+)', version)
    return int(m.group(1)) if m else -1