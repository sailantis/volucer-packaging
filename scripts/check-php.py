#!/usr/bin/env python3
"""Check the PHP pins in this repository against php.net and Ondrej Sury's repository.

Usage: check-php.py [--root DIR] [--report PATH] [--github-output PATH]

Compares, per tracked PHP branch:
  - the pinned upstream tarball version (obs/packages/php/_service) with the latest release in
    php.net's release JSON API,
  - the pinned Debian/Ubuntu debian.tar.xz version per suite with the source version in
    packages.sury.org's binary Packages index,
  - the pinned php-defaults tarball with the current php-defaults source version,
  - alpine/php85-zts's pkgver with the pinned 8.5 upstream version,
  - the version pins inside the .spec/.dsc files with _service (internal consistency).

Sury removes superseded source tarballs from the pool, so patch-series drift is measured
against the committed snapshot obs/packages/php/sury-patch-series.json: a newly published
tarball's debian/patches/series is diffed against it (new fixes the RPM build may need for
8.3, or new patches the 7.4 RPM build will apply).

Writes a Markdown report to --report (default stdout), `drift=true|false` to --github-output,
and exits 0 whenever the checks completed (drift is a report, not an error). Network or parse
failures exit 1.
"""
import argparse
import datetime
import io
import json
import lzma
import os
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
                sys.exit(f'check-php: cannot determine the OS tag of {url}')
            os_tag = os_m.group(1)
            pins['sury'].setdefault(branch, {})[os_tag] = ver
            pins['sury_file'][(branch, os_tag)] = filename or url.rsplit('/', 1)[-1]
            continue
        sys.exit(f'check-php: unrecognised php _service url: {url}')
    for params in parse_services(root / 'obs/packages/php-common/_service'):
        url = params.get('url', '')
        m = re.match(r'https://packages\.sury\.org/php/pool/main/p/php-defaults/'
                     r'php-defaults_([^/]+)\.tar\.xz$', url)
        if m:
            pins['defaults'] = m.group(1)
            pins['defaults_file'] = params.get('filename', '')
    if not pins['upstream'] or not pins['sury'] or not pins['defaults']:
        sys.exit('check-php: could not read all pins from _service files')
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


def check_internal(root, pins):
    """Checks that the thin specs, .dsc files and body.inc agree with _service."""
    issues = []
    php_dir = root / 'obs/packages/php'
    for spec in sorted(php_dir.glob('*.spec')):
        branch = spec.name.split('-')[0]
        text = spec.read_text(encoding='utf-8')
        m = re.search(r'^%global php_version\s+(\S+)', text, re.MULTILINE)
        want = pins['upstream'].get(branch)
        if not m or not want:
            issues.append(f'`{spec.name}`: no readable php_version (or no upstream pin for {branch})')
        elif m.group(1) != want:
            issues.append(f'`{spec.name}`: php_version `{m.group(1)}` != upstream pin `{want}`')
    for dsc in sorted(php_dir.glob('*.dsc')):
        parts = dsc.name[:-len('.dsc')].split('-')
        branch, suite_dir = parts[0], parts[-1]
        text = dsc.read_text(encoding='utf-8')
        ver = re.search(r'^Version:\s*(\S+)', text, re.MULTILINE)
        if ver:
            v = re.sub(r'-1$', '', strip_epoch(ver.group(1)))
            want_up = pins['upstream'].get(branch)
            if want_up and v != want_up:
                issues.append(f'`{dsc.name}`: Version `{v}` != upstream pin `{want_up}`')
        tar = re.search(r'^DEBTRANSFORM-TAR:\s*(\S+)', text, re.MULTILINE)
        if tar and pins['upstream_file'].get(branch) and tar.group(1) != pins['upstream_file'][branch]:
            issues.append(f'`{dsc.name}`: DEBTRANSFORM-TAR `{tar.group(1)}` != '
                          f'`{pins["upstream_file"][branch]}`')
        files_tar = re.search(r'^DEBTRANSFORM-FILES-TAR:\s*(\S+)', text, re.MULTILINE)
        os_tag = DSC_SUITE.get(suite_dir)
        want_file = pins['sury_file'].get((branch, os_tag)) if os_tag else None
        if files_tar and want_file and files_tar.group(1) != want_file:
            issues.append(f'`{dsc.name}`: DEBTRANSFORM-FILES-TAR `{files_tar.group(1)}` != `{want_file}`')
    # 7.4's RPM Source1 name must match the _service filename.
    body = (php_dir / 'body.inc').read_text(encoding='utf-8')
    m = re.search(r'^Source1:\s*(debian\.7\.4-[^\s]+)$', body, re.MULTILINE)
    os_tag = next(iter(pins['sury'].get('7.4', {})), None)
    want_file = pins['sury_file'].get(('7.4', os_tag)) if os_tag else None
    if m and want_file and m.group(1) != want_file:
        issues.append(f'`body.inc`: Source1 `{m.group(1)}` != `{want_file}`')
    # php-common's .dsc must name the pinned php-defaults tarball.
    common_dsc = root / 'obs/packages/php-common/php-common.dsc'
    m = re.search(r'^DEBTRANSFORM-TAR:\s*(\S+)', common_dsc.read_text(encoding='utf-8'), re.MULTILINE)
    if m and pins['defaults_file'] and m.group(1) != pins['defaults_file']:
        issues.append(f'`php-common.dsc`: DEBTRANSFORM-TAR `{m.group(1)}` != `{pins["defaults_file"]}`')
    return issues


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument('--report', help='write the Markdown report here (default: stdout)')
    ap.add_argument('--github-output', help='append drift=true|false for GitHub Actions')
    args = ap.parse_args()
    root = Path(args.root).resolve()

    pins = collect_pins(root)
    tracked = sorted(pins['upstream'])
    drift = False

    # --- upstream (php.net) ---
    upstream = {branch: fetch_json(PHPNET.format(branch)) for branch in tracked}
    upstream_drift = []
    for branch in tracked:
        info = upstream[branch]
        latest, pinned = info.get('version', ''), pins['upstream'][branch]
        if latest != pinned:
            drift = True
            upstream_drift.append((branch, pinned, latest, info.get('date', ''),
                                   ','.join(info.get('tags', []))))

    # --- untracked minor branches on php-src releases (informational) ---
    untracked = []
    try:
        headers = dict(HEADERS)
        if os.environ.get('GITHUB_TOKEN'):
            headers['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
        req = urllib.request.Request(PHPSRC_RELEASES, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            releases = json.load(resp)
        minors = set()
        for rel in releases:
            m = re.match(r'^php-(\d+)\.(\d+)\.\d+$', rel.get('tag_name', ''))
            if m:
                minors.add(f'{m.group(1)}.{m.group(2)}')
        untracked = sorted(minors - set(tracked))
    except Exception as e:  # informational only; never fail the run for it
        untracked = [f'(could not query php-src releases: {e})']

    # --- Sury per suite ---
    sury_drift = []
    sury_cli = {}
    sury_defaults = {}
    for os_tag, suite in SURIES.items():
        cli, defaults = parse_sury_index(suite)
        sury_cli[os_tag] = cli
        sury_defaults[os_tag] = defaults
        for branch in tracked:
            if os_tag not in pins['sury'].get(branch, {}):
                continue
            pinned = pins['sury'][branch][os_tag]
            available = cli.get('php' + branch)
            if available and available != pinned:
                drift = True
                sury_drift.append((branch, suite, pinned, available))

    # Sury removes superseded source tarballs from the pool, so the series of the pinned version
    # cannot be fetched later; compare newly published tarballs against the committed snapshot.
    series_diffs = []
    snap_path = root / SERIES_SNAPSHOT
    if snap_path.exists():
        snapshot = json.loads(snap_path.read_text(encoding='utf-8'))
        for branch in tracked:
            avail = sury_cli.get(SNAPSHOT_OS_TAG, {}).get('php' + branch)
            entry = snapshot.get(branch)
            if not avail or not entry or avail == entry.get('version'):
                continue
            new = fetch_sury_series('php' + branch, avail, {})
            if new is None:
                series_diffs.append((branch, entry.get('version', '?'), avail, None, None,
                                     'new tarball not found in the pool'))
                continue
            old = entry.get('series', [])
            added = [p for p in new if p not in old]
            dropped = [p for p in old if p not in new]
            if added or dropped:
                series_diffs.append((branch, entry.get('version', '?'), avail, added, dropped, ''))
    else:
        series_diffs.append(('all', '?', '?', None, None,
                             f'{SERIES_SNAPSHOT} snapshot missing'))

    # php-defaults: one tarball (the Debian 13 one) serves every suite; compare the base version.
    defaults_drift = []
    seen_defaults = set()
    for os_tag, defaults in sury_defaults.items():
        if not defaults:
            continue
        base = defaults.split('+')[0]
        pinned_base = pins['defaults'].split('+')[0]
        if base != pinned_base and (SURIES[os_tag], base) not in seen_defaults:
            seen_defaults.add((SURIES[os_tag], base))
            drift = True
            defaults_drift.append((SURIES[os_tag], pinned_base, base, defaults))

    # --- Alpine ZTS pin vs upstream 8.5 ---
    alpine_issue = None
    alpine_apk = root / 'alpine/php85-zts/APKBUILD'
    if alpine_apk.exists() and '8.5' in pins['upstream']:
        m = re.search(r'^pkgver=(\S+)', alpine_apk.read_text(encoding='utf-8'), re.MULTILINE)
        if m and m.group(1) != pins['upstream']['8.5']:
            drift = True
            alpine_issue = (m.group(1), pins['upstream']['8.5'], upstream['8.5'].get('version', ''))

    internal = check_internal(root, pins)
    if internal:
        drift = True

    # --- report ---
    out = ['## PHP packaging drift report', '',
           f'Generated {datetime.datetime.now(datetime.timezone.utc):%Y-%m-%d %H:%M UTC} '
           'by `scripts/check-php.py`.', '']
    if not drift:
        out += ['All PHP pins match php.net and packages.sury.org. Nothing to do.', '']

    out += ['### Upstream (php.net)', '']
    if upstream_drift:
        out += ['| Branch | Pinned | Latest | Released | Tags |', '|---|---|---|---|---|']
        for branch, pinned, latest, date, tags in upstream_drift:
            out.append(f'| {branch} | {pinned} | **{latest}** | {date} | {tags} |')
        out += ['', 'Bump `obs/packages/php/_service` (upstream tarball URLs), the `%global '
                'php_version` in the matching `.spec` files and the `.dsc` files (`Version:`, '
                '`DEBTRANSFORM-TAR:`).']
    else:
        out.append('All tracked branches are current: ' +
                   ', '.join(f'{b} {pins["upstream"][b]}' for b in tracked) + '.')
    if untracked:
        out += ['', 'Newer php-src release branches not packaged here (informational): ' +
                ', '.join(untracked) + '. A new minor branch needs a flavor, `php_api` and plugin work.']
    if alpine_issue:
        out += ['', f'**Alpine ZTS:** `alpine/php85-zts/APKBUILD` is at {alpine_issue[0]}, '
                    f'upstream 8.5 is {alpine_issue[2]} (pinned {alpine_issue[1]} here); bump '
                    '`pkgver` and its `sha512sums` entry.']

    out += ['', '### Sury packaging (packages.sury.org/php)', '']
    if sury_drift:
        out += ['| Branch | Suite | Pinned | Available |', '|---|---|---|---|']
        for branch, suite, pinned, available in sury_drift:
            out.append(f'| {branch} | {suite} | {pinned} | **{available}** |')
        out += ['', 'Bump `obs/packages/php/_service` URLs and filenames and the matching `.dsc` '
                '`DEBTRANSFORM-FILES-TAR` names.']
        if any(b == '7.4' for b, _, _, _ in sury_drift):
            out += ['', 'For **7.4** also update `Source1` / `debian.7.4-<os>.tar.xz` in `body.inc`; '
                    'the RPM spec applies the whole Sury patch series.']
    else:
        out.append('All pinned Sury tarballs are current for their suites.')
    if defaults_drift:
        out += ['', '**php-defaults (`php-common`):** pinned ' + pins['defaults'] + '; available: ' +
                ', '.join(f'{suite} {ver}' for suite, _, _, ver in defaults_drift) +
                '. Bump `obs/packages/php-common/_service` and `php-common.dsc`.']

    if series_diffs:
        out += ['', '### Sury patch series changes (`debian/patches/series`)', '']
        seen = set()
        for branch, old_ver, new_ver, added, dropped, note in series_diffs:
            key = (branch, old_ver, new_ver, tuple(added or ()), tuple(dropped or ()), note)
            if key in seen:
                continue
            seen.add(key)
            if note:
                out.append(f'- **{branch}**: {note}.')
                continue
            parts = []
            if added:
                parts.append('added: ' + ', '.join(f'`{p}`' for p in added))
            if dropped:
                parts.append('dropped: ' + ', '.join(f'`{p}`' for p in dropped))
            hint = ''
            if branch == '8.3':
                hint = (' - copy the fixes the RPM build needs into `obs/packages/php/` '
                        '(renamed to the new upstream version), or drop them if now upstream.')
            elif branch == '7.4':
                hint = (' - the 7.4 RPM spec applies the whole series; check our two extra '
                        'patches still apply.')
            out.append(f'- **{branch}** ({old_ver} -> {new_ver}): ' + '; '.join(parts) + hint)
        out += ['', 'After reviewing, update `obs/packages/php/sury-patch-series.json` to the new '
                'version and series list.']

    if internal:
        out += ['', '### Pin inconsistencies inside the repository', '']
        out += [f'- {i}' for i in internal]

    report = '\n'.join(out) + '\n'
    if args.report:
        Path(args.report).write_text(report, encoding='utf-8')
    else:
        sys.stdout.write(report)
    if args.github_output:
        with open(args.github_output, 'a', encoding='utf-8') as f:
            f.write(f'drift={"true" if drift else "false"}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())