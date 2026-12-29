#!/usr/bin/env python3
"""Bump the packaged version of volucer or volucer-php-plugin to a new upstream release tag.

Usage: bump-release.py <volucer|volucer-php-plugin> <tag> [options]

Options:
  --root DIR            repository root (default: the directory containing scripts/)
  --date YYYY-MM-DD     changelog date (default: today, UTC)
  --apk-tarball PATH    Alpine tarball to checksum (default: download the GitHub archive for the tag)
  --github-output PATH  append `changed=true|false` to this file (the Actions GITHUB_OUTPUT)

Updates every version pin in obs/packages/<name>/ (_service, spec/body.inc, debian .dsc,
debian.changelog, %changelog) and alpine/<name>/APKBUILD (pkgver, pkgrel, tag variable,
sha512sums of the source tarball). The vendored crates (vendor.tar.gz) are generated separately
by scripts/make-vendor-tarball.sh and uploaded to OBS, not committed here.

Idempotent: exits 0 with changed=false if the repo is already pinned to <tag>. Refuses to
downgrade (exits 1 when the current pin is newer than <tag>).
"""
import datetime
import hashlib
import os
import re
import sys
import urllib.request
from pathlib import Path

TAG_RE = re.compile(r'^v(\d+(?:\.\d+)+)(?:-([0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?$')
WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
          'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
MAINTAINER = 'Sailantis <noreply@sailantis.dev>'
GITHUB = 'https://github.com/sailantis'


def die(msg):
    sys.exit(f'bump-release: {msg}')


def parse_tag(tag):
    """-> (base, pre, human, debver, apkver); v0.10.0-rc.8 -> 0.10.0 / rc.8."""
    m = TAG_RE.match(tag)
    if not m:
        die(f'invalid release tag {tag!r} (expected v<major>.<minor>.<patch>[-<pre>])')
    base, pre = m.group(1), m.group(2)
    human = base + (f'-{pre}' if pre else '')
    debver = base + (f'~{pre}' if pre else '')
    apkver = base + (f'_{pre.replace(".", "")}' if pre else '')
    return base, pre, human, debver, apkver


def version_key(tag):
    base, pre, *_ = parse_tag(tag)
    parts = tuple(int(p) for p in base.split('.'))
    if not pre:
        return parts, (1,), ()
    # Pre-release sorts before the final release and rc.10 after rc.9.
    pre_parts = tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre.split('.'))
    return parts, (0,), pre_parts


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


def apk_sha512(repo, tag, tarball):
    if tarball:
        return hashlib.sha512(Path(tarball).read_bytes()).hexdigest()
    url = f'{GITHUB}/{repo}/archive/{tag}.tar.gz'
    print(f'bump-release: checksumming {url}')
    h = hashlib.sha512()
    req = urllib.request.Request(url, headers={'User-Agent': 'volucer-packaging'})
    with urllib.request.urlopen(req) as resp:
        for chunk in iter(lambda: resp.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def current_tag(pkg_dir):
    m = re.search(r'<param name="revision">([^<]+)</param>', (pkg_dir / '_service').read_text())
    if not m:
        die(f'{pkg_dir}/_service: no tar_scm revision')
    return m.group(1)


class Tree:
    """Track files rewritten in the repository, writing back only what actually changed."""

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


def bump_volucer(tree, tag, day, tarball):
    _, _, human, debver, apkver = parse_tag(tag)
    obs = 'obs/packages/volucer'
    rdate, ddate = rpm_date(day), deb_date(day)

    t = tree.read(f'{obs}/_service')
    t = replace_once(t, r'(<param name="revision">)[^<]*(</param>)', rf'\g<1>{tag}\g<2>', '_service')
    t = replace_once(t, r'(<param name="version">)[^<]*(</param>)', rf'\g<1>{debver}\g<2>', '_service')
    tree.write(f'{obs}/_service', t)

    t = tree.read(f'{obs}/volucer.spec')
    t = replace_once(t, r'^(Version:\s+)\S+', rf'\g<1>{debver}', 'volucer.spec')
    t = replace_once(t, r'^%changelog\n',
                     f'%changelog\n* {rdate} {MAINTAINER} - {debver}-1\n- Update to {human}\n\n',
                     'volucer.spec')
    tree.write(f'{obs}/volucer.spec', t)

    t = tree.read(f'{obs}/volucer.dsc')
    t = replace_once(t, r'^Version: .*$', f'Version: {debver}-1', 'volucer.dsc')
    t = replace_once(t, r'^DEBTRANSFORM-TAR: .*$', f'DEBTRANSFORM-TAR: volucer-{debver}.tar.gz',
                     'volucer.dsc')
    tree.write(f'{obs}/volucer.dsc', t)

    entry = (f'volucer ({debver}-1) unstable; urgency=medium\n\n'
             f'  * Update to {human}.\n\n'
             f' -- {MAINTAINER}  {ddate}\n\n')
    tree.write(f'{obs}/debian.changelog', entry + tree.read(f'{obs}/debian.changelog'))

    bump_apk(tree, 'alpine/volucer/APKBUILD', '_volucer_tag', 'volucer', tag, apkver, tarball)


def bump_plugin(tree, tag, day, tarball):
    _, _, human, debver, apkver = parse_tag(tag)
    obs = 'obs/packages/volucer-php-plugin'
    rdate, ddate = rpm_date(day), deb_date(day)

    t = tree.read(f'{obs}/_service')
    t = replace_once(t, r'(<param name="revision">)[^<]*(</param>)', rf'\g<1>{tag}\g<2>', '_service')
    t = replace_once(t, r'(<param name="version">)[^<]*(</param>)', rf'\g<1>{debver}\g<2>', '_service')
    tree.write(f'{obs}/_service', t)

    t = tree.read(f'{obs}/body.inc')
    t = replace_once(t, r'^(Version:\s+)\S+', rf'\g<1>{debver}', 'body.inc')
    t = replace_once(t, r'^%changelog\n',
                     f'%changelog\n* {rdate} {MAINTAINER} - 1:{debver}-1\n- Update to {human}\n\n',
                     'body.inc')
    tree.write(f'{obs}/body.inc', t)

    for flavour in ('8.3-nts', '8.3-zts', '8.5-nts', '8.5-zts'):
        rel = f'{obs}/{flavour}.dsc'
        t = tree.read(rel)
        t = replace_once(t, r'^Version: 1:.*$', f'Version: 1:{debver}-1', rel)
        t = replace_once(t, r'^DEBTRANSFORM-TAR: .*$',
                         f'DEBTRANSFORM-TAR: volucer-php-plugin-{debver}.tar.gz', rel)
        tree.write(rel, t)

    entry = (f'volucer-php-plugin (1:{debver}-1) unstable; urgency=medium\n\n'
             f'  * Update to {human}.\n\n'
             f' -- {MAINTAINER}  {ddate}\n\n')
    tree.write(f'{obs}/debian.changelog', entry + tree.read(f'{obs}/debian.changelog'))

    bump_apk(tree, 'alpine/volucer-php-plugin/APKBUILD', '_plugin_tag', 'volucer-php-plugin',
             tag, apkver, tarball)


def bump_apk(tree, rel, tag_var, repo, tag, apkver, tarball):
    t = tree.read(rel)
    t = replace_once(t, r'^pkgver=.*$', f'pkgver={apkver}', rel)
    t = replace_once(t, r'^pkgrel=.*$', 'pkgrel=0', rel)
    t = replace_once(t, rf'^{tag_var}=.*$', f'{tag_var}={tag}', rel)
    sha = apk_sha512(repo, tag, tarball)
    t = replace_once(t, rf'^[0-9a-f]{{128}}  {re.escape(repo)}-.*\.tar\.gz$',
                     f'{sha}  {repo}-{apkver}.tar.gz', rel)
    tree.write(rel, t)


BUMPS = {
    'volucer': bump_volucer,
    'volucer-php-plugin': bump_plugin,
}


def main():
    args = sys.argv[1:]
    if len(args) < 2 or args[0] in ('-h', '--help'):
        die('usage: bump-release.py <volucer|volucer-php-plugin> <tag> '
            '[--root DIR] [--date YYYY-MM-DD] [--apk-tarball PATH] [--github-output PATH]')
    repo, tag = args[0], args[1]
    if repo not in BUMPS:
        die(f'unknown repository {repo!r} (expected one of {", ".join(BUMPS)})')

    root = Path(__file__).resolve().parent.parent
    day = datetime.datetime.now(datetime.timezone.utc).date()
    tarball = None
    github_output = None
    it = iter(args[2:])
    for opt in it:
        try:
            if opt == '--root':
                root = Path(next(it)).resolve()
            elif opt == '--date':
                day = datetime.date.fromisoformat(next(it))
            elif opt == '--apk-tarball':
                tarball = next(it)
            elif opt == '--github-output':
                github_output = next(it)
            else:
                die(f'unknown option {opt!r}')
        except StopIteration:
            die(f'{opt} needs a value')

    def finish(changed):
        if github_output:
            with open(github_output, 'a', encoding='utf-8') as f:
                f.write(f'changed={"true" if changed else "false"}\n')

    pkg_dir = root / 'obs/packages' / repo
    pinned = current_tag(pkg_dir)
    if pinned == tag:
        print(f'{repo}: already pinned to {tag}')
        finish(False)
        return
    if version_key(tag) < version_key(pinned):
        die(f'{repo}: refusing to downgrade {pinned} -> {tag}')

    tree = Tree(root)
    BUMPS[repo](tree, tag, day, tarball)
    changed = tree.changed()
    if not changed:
        die(f'{repo}: bump to {tag} changed no files')
    for rel in changed:
        print(f'updated {rel}')
    print(f'{repo}: bumped {pinned} -> {tag}')
    finish(True)


if __name__ == '__main__':
    main()
