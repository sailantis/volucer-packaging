#!/usr/bin/env python3
"""Check the PHP pins in this repository against php.net and Ondrej Sury's repository.

Usage: check-php.py [--root DIR] [--report PATH] [--plan PATH] [--github-output PATH]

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
tarball's debian/patches/series is diffed against it.

Every change is classified as either mechanical ("auto": e.g. a Sury packaging revision with
an unchanged patch series, a php-defaults bump, a 7.4 Sury revision, or an 8.5 point release
Sury has packaged for all suites) or as needing review (8.3 upstream release because the RPM
build copies Sury's patches, a changed patch series for 8.3/8.5, a new minor branch, ...).
The classification is written to --plan as JSON (read by scripts/bump-php.py); --report is
the Markdown report; --github-output gets `drift=true|false` and `auto=true|false`.
Exits 0 whenever the checks completed; network or parse failures exit 1.
"""
import argparse
import datetime
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_sources import (  # noqa: E402
    DSC_SUITE, PHPNET, PHPSRC_RELEASES, SERIES_SNAPSHOT, SNAPSHOT_OS_TAG, SURIES, SURYPKG,
    collect_pins, defaults_filename, fetch, fetch_json, fetch_sury_series, parse_sury_index,
    strip_epoch, sury_filename,
)

HEADERS = {'User-Agent': 'volucer-packaging-php-watch'}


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
            v = re.sub(r'-\d+$', '', strip_epoch(ver.group(1)))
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


def series_state(branch, snapshot, sury_cli, cache):
    """Compare the noble tarball's patch series with the snapshot entry for a branch."""
    avail = sury_cli.get(SNAPSHOT_OS_TAG, {}).get('php' + branch)
    entry = snapshot.get(branch) if snapshot else None
    if not avail:
        return {'available': None, 'snapshot': entry.get('version') if entry else None,
                'changed': None, 'added': [], 'dropped': [], 'note': 'no Sury version published'}
    if not entry:
        return {'available': avail, 'snapshot': None, 'changed': None, 'added': [], 'dropped': [],
                'note': 'no snapshot entry'}
    if avail == entry.get('version'):
        return {'available': avail, 'snapshot': entry['version'], 'changed': False,
                'added': [], 'dropped': []}
    new = fetch_sury_series('php' + branch, avail, cache)
    if new is None:
        return {'available': avail, 'snapshot': entry['version'], 'changed': None,
                'added': [], 'dropped': [], 'note': 'new tarball not found in the pool'}
    old = entry.get('series', [])
    added = [p for p in new if p not in old]
    dropped = [p for p in old if p not in new]
    return {'available': avail, 'snapshot': entry['version'], 'changed': bool(added or dropped),
            'added': added, 'dropped': dropped, 'note': '', 'new_series': new}


def classify(pins, tracked, upstream, sury_cli, sury_defaults, series, alpine_pkgver, internal):
    plan = {
        'drift': False,
        'auto_eligible': False,
        'review_reasons': [],
        'upstream': {},
        'sury': {},
        'defaults': None,
        'alpine': None,
        'series': series,
        'internal': internal,
    }
    review = plan['review_reasons']

    for branch in tracked:
        pinned = pins['upstream'][branch]
        latest = upstream[branch].get('version')
        plan['upstream'][branch] = {'pinned': pinned, 'latest': latest,
                                    'changed': latest != pinned, 'auto': False}
    for branch in tracked:
        rows = {}
        for os_tag, suite in SURIES.items():
            if os_tag not in pins['sury'].get(branch, {}):
                continue
            pinned = pins['sury'][branch][os_tag]
            avail = sury_cli[os_tag].get('php' + branch)
            rows[os_tag] = {'suite': suite, 'pinned': pinned, 'available': avail,
                            'changed': bool(avail and avail != pinned), 'auto': False,
                            'filename': sury_filename(branch, avail) if avail else None}
        plan['sury'][branch] = rows

    # php-common stages the Debian 13 (trixie) php-defaults tarball; the other suites differ
    # only in the top-level directory name (see php-common/_service). Compare the full version
    # with the trixie one, so a Sury packaging revision (+1 -> +2) is a change too.
    avail_defaults = sury_defaults.get('13')
    plan['defaults'] = {
        'pinned': pins['defaults'],
        'available': avail_defaults,
        'changed': bool(avail_defaults and avail_defaults != pins['defaults']),
        'auto': False,
        'filename': defaults_filename(avail_defaults) if avail_defaults else None,
    }

    # 8.5 upstream release: auto when Sury packaged the same version for every suite and his
    # patch series did not change; the RPM build has no 8.5 patches of its own to reconcile.
    up85 = plan['upstream'].get('8.5')
    if up85 and up85['changed']:
        suites = plan['sury'].get('8.5', {})
        packaged = bool(suites) and all(
            e['changed'] and (e['available'] or '').startswith(up85['latest'] + '-')
            for e in suites.values())
        s85 = series.get('8.5', {})
        series_ok = s85.get('changed') is False
        if packaged and series_ok:
            up85['auto'] = True
            for e in suites.values():
                e['auto'] = True
        elif not packaged:
            review.append(f'8.5: php.net has {up85["latest"]}, but Sury has not published it '
                          'for all five suites yet')
        elif s85.get('changed') is None:
            review.append(f'8.5: Sury\'s patch series for {s85.get("available", "?")} could not '
                          f'be compared ({s85.get("note", "no snapshot")})')
        else:
            review.append(f'8.5: Sury\'s patch series changed for {s85.get("available", "?")} — '
                          'check whether the fixes are upstream or need copying like 8.3')

    # Other upstream releases all need review.
    for branch, up in plan['upstream'].items():
        if branch == '8.5' or not up['changed']:
            continue
        if branch == '7.4':
            review.append(f'7.4: unexpected upstream change to {up["latest"]} (EOL branch) — '
                          'manual review')
        else:
            review.append(f'{branch}: php.net has {up["latest"]}; the RPM build copies Sury\'s '
                          f'patches for {branch} (obs/packages/php/php-{branch}.*-*.patch) — '
                          'review/rename them and bump that branch by hand')

    # Sury packaging updates when upstream did not change for the branch.
    for branch in tracked:
        up = plan['upstream'][branch]
        entries = plan['sury'][branch]
        changed = [e for e in entries.values() if e['changed']]
        if not changed or up['changed']:
            # With an upstream change, the supy entries were settled above (auto for 8.5, review
            # for the rest); do not bump DEB packages to a new upstream Sury version independently.
            continue
        if branch == '7.4':
            for e in changed:
                e['auto'] = True
        else:
            st = series.get(branch, {})
            if st.get('changed') is False:
                for e in changed:
                    e['auto'] = True
            elif st.get('changed') is None:
                review.append(f'{branch}: Sury published {st.get("available", "?")} but its '
                              f'patch series could not be compared ({st.get("note", "no snapshot")})')
            else:
                review.append(f'{branch}: Sury\'s patch series changed for {st.get("available")} '
                              '— review the added/dropped patches (see report)')

    if plan['defaults']['changed']:
        plan['defaults']['auto'] = True

    if alpine_pkgver is not None and '8.5' in pins['upstream']:
        up85_auto = bool(up85 and up85['changed'] and up85['auto'])
        target = up85['latest'] if up85_auto else pins['upstream']['8.5']
        changed = alpine_pkgver != target
        plan['alpine'] = {'pinned': alpine_pkgver, 'target': target, 'changed': changed,
                          'auto': bool(up85_auto and changed)}
        if changed and not plan['alpine']['auto']:
            review.append(f'alpine/php85-zts: pkgver {alpine_pkgver} != pinned 8.5 {target}')

    if internal:
        review.append('inconsistent pins inside the repository (see report)')

    changed_sury = any(e['changed'] for rows in plan['sury'].values() for e in rows.values())
    changed_up = any(up['changed'] for up in plan['upstream'].values())
    changed_alpine = bool(plan['alpine'] and plan['alpine']['changed'])
    plan['drift'] = (changed_up or changed_sury or plan['defaults']['changed'] or
                     changed_alpine or bool(internal))
    auto_actions = (
        any(up['changed'] and up['auto'] for up in plan['upstream'].values()) or
        any(e['changed'] and e['auto'] for rows in plan['sury'].values() for e in rows.values()) or
        (plan['defaults']['changed'] and plan['defaults']['auto']) or
        (plan['alpine'] and plan['alpine']['changed'] and plan['alpine']['auto']))
    plan['auto_eligible'] = bool(plan['drift'] and not review and auto_actions)
    return plan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument('--report', help='write the Markdown report here (default: stdout)')
    ap.add_argument('--plan', help='write the machine-readable plan JSON here')
    ap.add_argument('--github-output', help='append drift=true|false and auto=true|false')
    args = ap.parse_args()
    root = Path(args.root).resolve()

    pins = collect_pins(root)
    tracked = sorted(pins['upstream'])

    # --- upstream (php.net) ---
    upstream = {branch: fetch_json(PHPNET.format(branch)) for branch in tracked}
    upstream_drift = []
    for branch in tracked:
        info = upstream[branch]
        latest, pinned = info.get('version', ''), pins['upstream'][branch]
        if latest != pinned:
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
                sury_drift.append((branch, suite, pinned, available))

    # --- patch-series state against the snapshot ---
    series_cache = {}
    snapshot = None
    snap_path = root / SERIES_SNAPSHOT
    if snap_path.exists():
        snapshot = json.loads(snap_path.read_text(encoding='utf-8'))
    series = {branch: series_state(branch, snapshot, sury_cli, series_cache) for branch in tracked}

    # --- php-defaults (one tarball serves every suite) ---
    # The trixie tarball is the one php-common stages, so it is compared on the full version;
    # the other suites differ only in the OS suffix and are compared on the upstream part.
    defaults_drift = []
    for os_tag, defaults in sury_defaults.items():
        if not defaults:
            continue
        if os_tag == '13':
            differs = defaults != pins['defaults']
        else:
            differs = defaults.split('+')[0] != pins['defaults'].split('+')[0]
        if differs:
            defaults_drift.append((SURIES[os_tag], defaults))

    # --- Alpine ZTS pin ---
    alpine_pkgver = None
    alpine_apk = root / 'alpine/php85-zts/APKBUILD'
    if alpine_apk.exists():
        m = re.search(r'^pkgver=(\S+)', alpine_apk.read_text(encoding='utf-8'), re.MULTILINE)
        if m:
            alpine_pkgver = m.group(1)
    alpine_issue = None
    if alpine_pkgver and '8.5' in pins['upstream'] and alpine_pkgver != pins['upstream']['8.5']:
        alpine_issue = (alpine_pkgver, pins['upstream']['8.5'], upstream['8.5'].get('version', ''))

    internal = check_internal(root, pins)

    plan = classify(pins, tracked, upstream, sury_cli, sury_defaults, series, alpine_pkgver, internal)
    drift = plan['drift']
    auto = plan['auto_eligible']

    # --- report ---
    out = ['## PHP packaging drift report', '',
           f'Generated {datetime.datetime.now(datetime.timezone.utc):%Y-%m-%d %H:%M UTC} '
           'by `scripts/check-php.py`.', '']
    if not drift:
        out += ['All PHP pins match php.net and packages.sury.org. Nothing to do.', '']
    elif auto:
        out += ['Classification: **auto-bump eligible** — `php-release.yml` is dispatched to '
                'update the pins and rebuild.', '']
    else:
        out += ['Classification: **needs review** — nothing is bumped automatically.', '']
        out += [f'- {reason}' for reason in plan['review_reasons']]
        out.append('')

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
                    f'upstream 8.5 is {alpine_issue[2]} (pinned {alpine_issue[1]} here); '
                    '`pkgver` and its `sha512sums` entry need the new version.']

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
                ', '.join(f'{suite} {ver}' for suite, ver in defaults_drift) +
                '. Bump `obs/packages/php-common/_service` and `php-common.dsc`.']

    shown = []
    for branch in tracked:
        st = series.get(branch, {})
        if st.get('changed') is None and st.get('note') and st.get('available'):
            shown.append(f'- **{branch}**: {st["note"]}.')
        elif st.get('changed'):
            parts = []
            if st.get('added'):
                parts.append('added: ' + ', '.join(f'`{p}`' for p in st['added']))
            if st.get('dropped'):
                parts.append('dropped: ' + ', '.join(f'`{p}`' for p in st['dropped']))
            hint = ''
            if branch == '8.3':
                hint = (' - copy the fixes the RPM build needs into `obs/packages/php/` '
                        '(renamed to the new upstream version), or drop them if now upstream.')
            elif branch == '7.4':
                hint = (' - the 7.4 RPM spec applies the whole series; check our two extra '
                        'patches still apply.')
            shown.append(f'- **{branch}** ({st["snapshot"]} -> {st["available"]}): ' +
                         '; '.join(parts) + hint)
    if shown:
        out += ['', '### Sury patch series changes (`debian/patches/series`)', ''] + shown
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
    if args.plan:
        # Drop the verbose per-patch series lists except the diff, keep the plan compact.
        plan_out = dict(plan)
        plan_out['untracked'] = untracked
        plan_out['series'] = {
            b: {k: v for k, v in st.items() if k != 'new_series'} for b, st in series.items()
        }
        Path(args.plan).write_text(json.dumps(plan_out, indent=2) + '\n', encoding='utf-8')
    if args.github_output:
        with open(args.github_output, 'a', encoding='utf-8') as f:
            f.write(f'drift={"true" if drift else "false"}\n')
            f.write(f'auto={"true" if auto else "false"}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())