#!/usr/bin/env python3
"""Apply an auto-eligible PHP drift plan from scripts/check-php.py to the recipes.

Usage: bump-php.py --plan PLAN.json [--root DIR] [--date YYYY-MM-DD]
                   [--php-tarball PATH] [--github-output PATH]

Updates every pin the plan marks as auto:
  - obs/packages/php/_service: php.net tarball URL/filename and each changed Sury suite URL
    (and filename, if Sury's OS suffix changed), php-common/_service for php-defaults;
  - obs/packages/php/<branch>-*.spec: %global php_version;
  - obs/packages/php/<branch>-*-*.dsc: Version (new upstream or deb revision bump),
    DEBTRANSFORM-TAR, DEBTRANSFORM-FILES-TAR;
  - body.inc: 7.4 Source1 filename, RPM Release + %changelog entry (via rpmdate),
    php-common.dsc + debian.changelog;
  - alpine/php85-zts/APKBUILD: pkgver, pkgrel=0 and the sha512sums line of the new tarball;
  - obs/packages/php/sury-patch-series.json: the new Sury version and patch series for each
    branch whose noble tarball moved.

The vendored crates do not apply to PHP (the services fetch the tarballs). Refuses to run when
the plan is not drift/auto_eligible; prints a one-line summary per change and writes
changed=true|false to --github-output.
"""
import argparse
import datetime
import hashlib
import io
import json
import lzma
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_sources import (  # noqa: E402
    DSC_SUITE, SERIES_SNAPSHOT, SNAPSHOT_OS_TAG, SURYPOOL, fetch, fetch_sury_series,
    sury_filename,
)

MAINTAINER = 'Sailantis <noreply@sailantis.dev>'
WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
          'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
PHP_TARBALL = 'https://www.php.net/distributions/php-{}.tar.xz'


def die(msg):
    sys.exit(f'bump-php: {msg}')


def replace_once(text, pattern, repl, path):
    new, n = re.subn(pattern, repl, text, count=1, flags=re.MULTILINE)
    if n != 1:
        die(f'{path}: pattern {pattern!r} matched {n} times')
    return new


def rpm_date(day):
    return f'{WEEKDAYS[day.weekday()]} {MONTHS[day.month - 1]} {day.day:02d} {day.year}'


def deb_date(day):
    return (f'{WEEKDAYS[day.weekday()]}, {day.day:02d} {MONTHS[day.month - 1]} {day.year} '
            '00:00:00 +0000')


def edit_service(text, old_url, new_url, new_filename, path):
    """Replace one download_url service's url (and filename) inside a _service file."""
    pattern = re.compile(r'(<service name="download_url">)(.*?)(</service>)', re.DOTALL)
    old_param = f'<param name="url">{old_url}</param>'
    new_param = f'<param name="url">{new_url}</param>'
    hit = [0]

    def cb(m):
        if old_param not in m.group(2):
            return m.group(0)
        hit[0] += 1
        block = m.group(2).replace(old_param, new_param)
        block, n = re.subn(r'(<param name="filename">)[^<]*(</param>)',
                           lambda mm: f'{mm.group(1)}{new_filename}{mm.group(2)}', block, count=1)
        if n != 1:
            die(f'{path}: service block for {old_url} has no filename param')
        return m.group(1) + block + m.group(3)

    out = pattern.sub(cb, text)
    if hit[0] != 1:
        die(f'{path}: download_url {old_url} matched {hit[0]} services')
    return out



def fetch_sury_control(pkg, ver, cache):
    """-> (Build-Depends, Build-Conflicts) field bodies from debian/control.in, or None."""
    key = (pkg, ver)
    if key in cache:
        return cache[key]
    try:
        data = fetch(SURYPOOL.format(pkg=pkg, ver=ver), timeout=90)
    except Exception:
        cache[key] = None
        return None
    text = None
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:xz') as tar:
            members = [m for m in tar.getmembers() if m.name.endswith('debian/control.in')]
            if members:
                text = tar.extractfile(members[0]).read().decode('utf-8', 'replace')
    except (tarfile.TarError, lzma.LZMAError):
        text = None
    if text is None:
        cache[key] = None
        return None
    def field(name):
        m = re.search(rf'^{name}:(.*?)(?=^[A-Z][\w-]*:)', text, re.MULTILINE | re.DOTALL)
        return m.group(1) if m else None
    res = (field('Build-Depends'), field('Build-Conflicts'))
    cache[key] = res
    return res


def field_items(body):
    """Split a Debian relation field on top-level commas -> normalized clauses."""
    items, cur, depth = [], '', 0
    for ch in body:
        if ch in '([':
            depth += 1
        elif ch in ')]':
            depth -= 1
        if ch == ',' and depth == 0:
            if cur.strip():
                items.append(' '.join(cur.split()))
            cur = ''
        else:
            cur += ch
    if cur.strip():
        items.append(' '.join(cur.split()))
    return items


def format_field(name, items):
    pad = ' ' * (len(name) + 2)
    lines = [f'{name}: {items[0]},' if len(items) > 1 else f'{name}: {items[0]}']
    for i, item in enumerate(items[1:], start=1):
        lines.append(f'{pad}{item}' + (',' if i < len(items) - 1 else ''))
    return lines


def replace_field(text, name, next_names, new_lines, path):
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith(name + ':')), None)
    if start is None:
        die(f'{path}: no {name} field')
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if any(lines[j].startswith(n + ':') for n in next_names):
            end = j
            break
    return '\n'.join(lines[:start] + new_lines + lines[end:]) + ('\n' if text.endswith('\n') else '')


def sync_dsc_build_deps(text, path, branch, suite_dir, sury_ver, control_cache):
    """Rewrite Build-Depends/Build-Conflicts from Sury's control.in for this branch/suite."""
    pkg = 'php' + branch
    res = fetch_sury_control(pkg, sury_ver, control_cache)
    if res is None:
        die(f'{path}: could not fetch Sury control.in for {pkg} {sury_ver}')
    bd_body, bc_body = res
    if bd_body is None:
        die(f'{path}: Sury control.in has no Build-Depends')
    items = field_items(bd_body)
    # Debian 13 removed uw-imap: libc-client-dev cannot be installed there and build.script
    # disables the imap extension; keep it out of the 8.3 trixie recipe.
    if branch == '8.3' and suite_dir == 'Debian_13':
        items = [i for i in items if i != 'libc-client-dev']
    text = replace_field(text, 'Build-Depends', ('Build-Conflicts', 'DEBTRANSFORM-TAR'),
                         format_field('Build-Depends', items), path)
    if bc_body is not None and bc_body.strip():
        bc_items = field_items(bc_body)
        if bc_items:
            text = replace_field(text, 'Build-Conflicts', ('DEBTRANSFORM-TAR',),
                                 format_field('Build-Conflicts', bc_items), path)
    return text

class Tree:
    def __init__(self, root):
        self.root = root
        self.original = {}

    def read(self, rel):
        path = self.root / rel
        if rel not in self.original:
            with path.open(encoding='utf-8', newline='') as f:
                self.original[rel] = f.read().replace('\r\n', '\n')
        return self.original[rel]

    def write(self, rel, text):
        with (self.root / rel).open('w', encoding='utf-8', newline='') as f:
            f.write(text)

    def changed(self):
        out = []
        for rel in self.original:
            with (self.root / rel).open(encoding='utf-8', newline='') as f:
                if f.read().replace('\r\n', '\n') != self.original[rel]:
                    out.append(rel)
        return out


def php_tarball_sha512(version, path):
    if path:
        return hashlib.sha512(Path(path).read_bytes()).hexdigest()
    url = PHP_TARBALL.format(version)
    req = urllib.request.Request(url, headers={'User-Agent': 'volucer-packaging-php-watch'})
    h = hashlib.sha512()
    with urllib.request.urlopen(req, timeout=300) as resp:
        for chunk in iter(lambda: resp.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--plan', required=True)
    ap.add_argument('--root', default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument('--date', help='changelog date (default: today, UTC)')
    ap.add_argument('--php-tarball', help='local php-8.5.x.tar.xz for the Alpine checksum')
    ap.add_argument('--github-output', help='append changed=true|false')
    args = ap.parse_args()

    root = Path(args.root).resolve()
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    if not plan.get('drift'):
        print('bump-php: no drift, nothing to bump')
        if args.github_output:
            with open(args.github_output, 'a', encoding='utf-8') as f:
                f.write('changed=false\n')
        return 0
    if not plan.get('auto_eligible'):
        die('plan is not auto-eligible: ' + '; '.join(plan.get('review_reasons', ['unknown'])))

    day = datetime.date.fromisoformat(args.date) if args.date else \
        datetime.datetime.now(datetime.timezone.utc).date()
    rdate, ddate = rpm_date(day), deb_date(day)
    tree = Tree(root)
    summary = []
    php_dir = 'obs/packages/php'

    up85 = plan['upstream'].get('8.5')
    up85_auto = bool(up85 and up85['changed'] and up85['auto'])
    sury_changed = {b: {os_tag: e for os_tag, e in rows.items() if e['changed'] and e['auto']}
                    for b, rows in plan['sury'].items()}

    # --- obs/packages/php/_service ---
    t = tree.read(f'{php_dir}/_service')
    for branch, up in plan['upstream'].items():
        if not (up['changed'] and up['auto']):
            continue
        old_file = f'php-{up["pinned"]}.tar.xz'
        new_file = f'php-{up["latest"]}.tar.xz'
        t = edit_service(t, f'https://www.php.net/distributions/{old_file}',
                         f'https://www.php.net/distributions/{new_file}', new_file,
                         f'{php_dir}/_service')
        summary.append(f'PHP {branch}: upstream {up["pinned"]} -> {up["latest"]}')
    for branch, rows in sury_changed.items():
        for os_tag, e in rows.items():
            pkg = 'php' + branch
            old_url = SURYPOOL.format(pkg=pkg, ver=e['pinned'])
            new_url = SURYPOOL.format(pkg=pkg, ver=e['available'])
            new_file = e.get('filename') or sury_filename(branch, e['available'])
            t = edit_service(t, old_url, new_url, new_file, f'{php_dir}/_service')
    tree.write(f'{php_dir}/_service', t)

    # --- thin specs ---
    for branch, up in plan['upstream'].items():
        if not (up['changed'] and up['auto']):
            continue
        specs = sorted(p for p in (root / php_dir).glob('*.spec')
                       if p.name.startswith(branch + '-'))
        if not specs:
            die(f'no spec file for branch {branch}')
        for spec in specs:
            rel = f'{php_dir}/{spec.name}'
            text = tree.read(rel)
            text = replace_once(text, r'^(%global php_version\s+)\S+',
                                rf'\g<1>{up["latest"]}', rel)
            tree.write(rel, text)

    # --- .dsc files ---
    control_cache = {}
    for dsc in sorted((root / php_dir).glob('*.dsc')):
        parts = dsc.name[:-len('.dsc')].split('-')
        branch, suite_dir = parts[0], parts[-1]
        os_tag = DSC_SUITE.get(suite_dir)
        if not os_tag:
            continue
        rel = f'{php_dir}/{dsc.name}'
        up = plan['upstream'].get(branch, {})
        changed_up = bool(up.get('changed') and up.get('auto'))
        row = sury_changed.get(branch, {}).get(os_tag)
        if not changed_up and not row:
            continue
        text = tree.read(rel)
        ver_m = re.search(r'^Version:\s*(\S+)', text, re.MULTILINE)
        if not ver_m:
            die(f'{rel}: no Version line')
        cur = re.sub(r'^\d+:', '', ver_m.group(1))
        if changed_up:
            new_ver = f'{up["latest"]}-1'
            base = up['latest']
        else:
            m = re.match(r'^(.+)-(\d+)$', cur)
            if not m:
                die(f'{rel}: cannot bump debian revision of {cur!r}')
            base, rev = m.group(1), int(m.group(2))
            new_ver = f'{base}-{rev + 1}'
        text = replace_once(text, r'^Version:\s*\S+', f'Version: {new_ver}', rel)
        text = replace_once(text, r'^DEBTRANSFORM-TAR:\s*.*$',
                            f'DEBTRANSFORM-TAR: php-{base}.tar.xz', rel)
        if row:
            text = replace_once(text, r'^DEBTRANSFORM-FILES-TAR:\s*.*$',
                                f'DEBTRANSFORM-FILES-TAR: {row["filename"]}', rel)
        # Sury's packaging revisions sometimes change build dependencies; OBS expands the
        # Build-Depends from this .dsc, so keep the two in step.
        sury_ver = row['available'] if row else \
            plan['sury'][branch][os_tag]['available']
        text = sync_dsc_build_deps(text, rel, branch, suite_dir, sury_ver, control_cache)
        tree.write(rel, text)
    for branch, rows in sury_changed.items():
        if rows and not plan['upstream'][branch]['changed']:
            summary.append(f'PHP {branch}: Sury packaging -> '
                           + ', '.join(sorted({e['available'] for e in rows.values()})))

    # --- body.inc (RPM spec body): 7.4 Source1, Release + changelog ---
    rpm_messages = []
    if up85_auto:
        rpm_messages.append(f'Update PHP 8.5 to {up85["latest"]}')
    body_rel = f'{php_dir}/body.inc'
    body = tree.read(body_rel)
    if '7.4' in sury_changed and '24.04' in sury_changed['7.4']:
        row74 = sury_changed['7.4']['24.04']
        body = replace_once(body, r'^(Source1:\s+)debian\.7\.4-\S+$',
                            rf'\g<1>{row74["filename"]}', body_rel)
        rpm_messages.append(f'PHP 7.4: update Sury packaging to {row74["available"]}')
    if rpm_messages:
        rel_m = re.search(r'^Release:\s*(\d+)%\{\?dist\}', body, re.MULTILINE)
        if not rel_m:
            die(f'{body_rel}: no Release line to bump')
        new_rel = int(rel_m.group(1)) + 1
        body = replace_once(body, r'^Release:\s*\d+(%\{\?dist\})', rf'Release:        {new_rel}\g<1>',
                            body_rel)
        entry = f'* {rdate} {MAINTAINER} - {new_rel}\n' + \
                ''.join(f'- {msg}\n' for msg in rpm_messages) + '\n'
        body = replace_once(body, r'^%changelog\n', '%changelog\n' + entry, body_rel)
    tree.write(body_rel, body)

    # --- Alpine php85-zts ---
    if plan.get('alpine') and plan['alpine']['changed'] and plan['alpine']['auto']:
        apk = 'alpine/php85-zts/APKBUILD'
        old_ver, new_ver = plan['alpine']['pinned'], plan['alpine']['target']
        text = tree.read(apk)
        text = replace_once(text, r'^pkgver=\S+$', f'pkgver={new_ver}', apk)
        text = replace_once(text, r'^pkgrel=\S+$', 'pkgrel=0', apk)
        sha = php_tarball_sha512(new_ver, args.php_tarball)
        text = replace_once(text, rf'^[0-9a-f]{{128}}  php-{re.escape(old_ver)}\.tar\.xz$',
                            f'{sha}  php-{new_ver}.tar.xz', apk)
        tree.write(apk, text)
        summary.append(f'Alpine php85-zts: {old_ver} -> {new_ver}')

    # --- php-common (php-defaults) ---
    d = plan['defaults']
    if d and d['changed'] and d['auto']:
        old_base = d['pinned'].split('+')[0]
        new_base = d['available'].split('+')[0]
        old_url = ('https://packages.sury.org/php/pool/main/p/php-defaults/'
                   f'php-defaults_{d["pinned"]}.tar.xz')
        new_url = ('https://packages.sury.org/php/pool/main/p/php-defaults/'
                   f'php-defaults_{d["available"]}.tar.xz')
        t = tree.read('obs/packages/php-common/_service')
        t = edit_service(t, old_url, new_url, d['filename'], 'obs/packages/php-common/_service')
        tree.write('obs/packages/php-common/_service', t)

        rel = 'obs/packages/php-common/php-common.dsc'
        text = tree.read(rel)
        ver_m = re.search(r'^Version:\s*2:\d+\+volucer1-(\d+)$', text, re.MULTILINE)
        if not ver_m:
            die(f'{rel}: unexpected Version line')
        rev = int(ver_m.group(1))
        # A Sury packaging revision with the same upstream part still needs a newer package
        # version, or apt would keep the installed one.
        if new_base == old_base:
            rev += 1
        new_ver = f'2:{new_base}+volucer1-{rev}'
        text = replace_once(text, r'^Version:\s*\S+$', f'Version: {new_ver}', rel)
        text = replace_once(text, r'^DEBTRANSFORM-TAR:\s*.*$',
                            f'DEBTRANSFORM-TAR: {d["filename"]}', rel)
        tree.write(rel, text)

        rel = 'obs/packages/php-common/debian.changelog'
        entry = (f'php-common ({new_ver}) unstable; urgency=medium\n\n'
                 f'  * php-common from Ondrej Sury\'s php-defaults ({d["available"]}), rebuilt by '
                 f'Sailantis.\n\n'
                 f' -- {MAINTAINER}  {ddate}\n\n')
        tree.write(rel, entry + tree.read(rel))
        summary.append(f'php-common: php-defaults {d["pinned"]} -> {d["available"]}')

    # --- snapshot: follow the Sury tarballs that moved ---
    snap_path = root / SERIES_SNAPSHOT
    snap_original = snap_path.read_text(encoding='utf-8') if snap_path.exists() else None
    snapshot = json.loads(snap_original) if snap_original is not None else {}
    snapshot.setdefault('_comment',
                        "Snapshot of debian/patches/series from Sury's php8.5/php8.3/php7.4 "
                        "noble (24.04) source tarballs. scripts/check-php.py diffs newly "
                        "published tarballs against it; after reviewing a change, bump the "
                        "version and series entry to the new one.")
    cache = {}
    for branch, rows in sury_changed.items():
        row = rows.get(SNAPSHOT_OS_TAG)
        if not row:
            continue
        avail = row['available']
        entry = snapshot.get(branch)
        if entry and entry.get('version') == avail:
            continue
        new_series = fetch_sury_series('php' + branch, avail, cache)
        if new_series is None:
            print(f'bump-php: warning: could not fetch patch series for {branch} {avail}; '
                  'snapshot left unchanged')
            continue
        snapshot[branch] = {'version': avail, 'series': new_series}
    snap_changed = False
    if snapshot:
        new_snap_text = json.dumps(snapshot, indent=2) + '\n'
        if new_snap_text != snap_original:
            with snap_path.open('w', encoding='utf-8', newline='\n') as f:
                f.write(new_snap_text)
            snap_changed = True

    changed = bool(tree.changed()) or snap_changed
    if not changed:
        die('plan claimed drift but no file changed')
    print('bump-php: done')
    for line in summary:
        print(f'  {line}')
    if args.github_output:
        with open(args.github_output, 'a', encoding='utf-8') as f:
            f.write('changed=true\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())