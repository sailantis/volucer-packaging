#!/usr/bin/env python3
"""Tests for the packaging and mirror scripts. No network; stdlib only.

    python3 tests/test_packaging.py
"""
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------------------
# obs/mirror/volucer-repo-publish.py


def load_mirror(base):
    os.environ['VOLUCER_REPO_LIVE'] = str(base / 'live')
    os.environ['VOLUCER_REPO_INCOMING'] = str(base / 'incoming')
    os.environ['VOLUCER_REPO_CACHE'] = str(base / 'cache')
    os.environ['VOLUCER_REPO_LOCK'] = str(base / 'lock')
    m = load_module('mirror_publish', 'obs/mirror/volucer-repo-publish.py')
    m.PUBKEY_PEM = str(base / 'volucer.asc')
    m.ALPINE_PUBKEY = str(base / 'alpine.pub')
    m.fix_ownership = lambda root: None
    return m


class MirrorTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        (self.base / 'live/alpine/alpine-keys').mkdir(parents=True)
        (self.base / 'cache').mkdir()
        (self.base / 'volucer.asc').write_bytes(b'PUBKEY\n')
        (self.base / 'alpine.pub').write_bytes(b'ALPINEKEY\n')
        (self.base / 'live/volucer.asc').write_bytes(b'PUBKEY\n')
        (self.base / 'live/alpine/alpine-keys/volucer.rsa.pub').write_bytes(b'ALPINEKEY\n')
        (self.base / 'live/index.html').write_bytes(b'<html>\n')
        (self.base / 'live/old.txt').write_bytes(b'old\n')
        self.m = load_mirror(self.base)

    def stage_all(self, state):
        self.m.prepare_staging()
        cur = set()
        self.m.carry_static(cur)
        self.m.carry_live(state, cur)
        return cur

    def test_unchanged_publish_skips_the_swap(self):
        m = self.m
        state = m.load_state()
        cur = self.stage_all(state)
        self.assertEqual(m.tree_identity(m.STAGING), m.tree_identity(m.LIVE))
        m.finish_publish(cur, state)
        self.assertFalse(os.path.exists(m.STAGING))
        self.assertFalse(os.path.exists(m.STATE_FILE))

    @unittest.skipUnless(sys.platform.startswith('linux'), 'needs renameat2 on Linux')
    def test_changed_publish_swaps_and_keeps_previous_generation(self):
        m = self.m
        state = m.load_state()
        cur = self.stage_all(state)
        Path(m.stage_path('new.txt')).write_bytes(b'new\n')
        cur.add('new.txt')
        m.finish_publish(cur, state)
        self.assertFalse(os.path.exists(m.STAGING))
        self.assertFalse(os.path.exists(m.STATE_PENDING))
        saved = json.loads(Path(m.STATE_FILE).read_text())
        self.assertEqual(saved['generation'], 1)
        self.assertIn('new.txt', saved['current'])
        self.assertEqual(Path(m.LIVE, 'new.txt').read_bytes(), b'new\n')
        self.assertEqual(Path(m.LIVE, 'old.txt').read_bytes(), b'old\n')
        # the next unchanged run reuses the saved state and does not swap again
        state = m.load_state()
        cur = self.stage_all(state)
        m.finish_publish(cur, state)
        self.assertEqual(json.loads(Path(m.STATE_FILE).read_text())['generation'], 1)

    def test_pending_state_recovery(self):
        m = self.m
        saved = {'generation': 1, 'current': ['x.txt']}
        m.write_json(m.STATE_FILE, saved)
        self.assertEqual(m.load_state(), saved)

        rt = os.stat(m.LIVE)
        pending = {'live_root': [rt.st_dev, rt.st_ino],
                   'state': {'generation': 2, 'current': ['y.txt']}}
        m.write_json(m.STATE_PENDING, pending)
        self.assertEqual(m.load_state(), pending['state'])
        self.assertFalse(os.path.exists(m.STATE_PENDING))

        # a swap that never ran leaves the old state in charge
        m.write_json(m.STATE_PENDING,
                     {'live_root': [rt.st_dev, rt.st_ino + 12345], 'state': {'generation': 9}})
        self.assertEqual(m.load_state(), saved)
        self.assertFalse(os.path.exists(m.STATE_PENDING))

    def test_download_package_retries_5xx_then_falls_back_on_404(self):
        m = self.m
        m.time.sleep = lambda s: None
        tmp = str(self.base / 'dl')
        digest = hashlib.sha256(b'abc').hexdigest()

        calls = []

        def throttled(url, headers, method='GET', timeout=120):
            calls.append(url)
            if len(calls) < 3:
                raise urllib.error.HTTPError(url, 429, 'slow down', {}, io.BytesIO(b''))

            class Resp(io.BytesIO):
                headers = {'Content-Length': '3'}

            return Resp(b'abc')

        m.fetch = throttled
        m.download_package('x.deb', 'https://cdn', 'https://api', {}, tmp, ('sha256', digest))
        self.assertEqual(calls, ['https://cdn/x.deb'] * 3)

        calls.clear()

        def missing(url, headers, method='GET', timeout=120):
            calls.append(url)
            if url.startswith('https://cdn'):
                raise urllib.error.HTTPError(url, 404, 'not found', {}, io.BytesIO(b''))

            class Resp(io.BytesIO):
                headers = {'Content-Length': '3'}

            return Resp(b'abc')

        m.fetch = missing
        m.download_package('x.deb', 'https://cdn', 'https://api', {}, tmp, ('sha256', digest))
        self.assertEqual(calls, ['https://cdn/x.deb', 'https://api/x.deb'])

        calls.clear()

        def bad(url, headers, method='GET', timeout=120):
            calls.append(url)
            raise urllib.error.HTTPError(url, 400, 'bad', {}, io.BytesIO(b''))

        m.fetch = bad
        with self.assertRaises(m.RepoError):
            m.download_package('x.deb', 'https://cdn', 'https://api', {}, tmp, ('sha256', digest))
        self.assertEqual(calls, ['https://cdn/x.deb'])

    def test_parse_release_and_sort_stanzas(self):
        m = self.m
        release = (b'Suite: 24.04\n'
                   b'SHA256:\n'
                   b' abcdef 12 Packages\n'
                   b'SHA512:\n'
                   b' 123456 34 Packages\n')
        self.assertEqual(list(m.parse_release(release)), [
            ('SHA256', 'sha256', 'abcdef', 12, 'Packages'),
            ('SHA512', 'sha512', '123456', 34, 'Packages'),
        ])
        a = b'Package: a\nArchitecture: amd64\nVersion: 1\nFilename: pool/a'
        b = b'Package: b\nArchitecture: all\nVersion: 1\nFilename: pool/b'
        self.assertEqual(m.sort_stanzas(b + b'\n\n' + a), m.sort_stanzas(a + b'\n\n' + b))


# ---------------------------------------------------------------------------------------
# scripts/check-php.py


class CheckPhpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cp = load_module('check_php', 'scripts/check-php.py')
        cp = cls.cp
        cls.pins = cp.collect_pins(ROOT)
        cls.tracked = sorted(cls.pins['upstream'])
        cls.upstream = {b: {'version': cls.pins['upstream'][b]} for b in cls.tracked}
        cls.sury = {t: {'php' + b: cls.pins['sury'][b][t] for b in cls.tracked
                        if t in cls.pins['sury'].get(b, {})} for t in cp.SURIES}
        cls.defaults = {t: cls.pins['defaults'] for t in cp.SURIES}
        cls.series = {b: {'available': cls.pins['sury'][b]['24.04'],
                          'snapshot': cls.pins['sury'][b]['24.04'],
                          'changed': False, 'added': [], 'dropped': []} for b in cls.tracked}

    def classify(self, upstream=None, sury=None, defaults=None, series=None, alpine='8.5.14',
                 internal=None):
        cp = self.cp
        return cp.classify(self.pins, self.tracked, upstream or self.upstream,
                           sury or self.sury, defaults or self.defaults,
                           series or self.series, alpine, internal or [])

    def test_no_drift(self):
        plan = self.classify()
        self.assertFalse(plan['drift'])
        self.assertFalse(plan['auto_eligible'])

    def test_php_defaults_packaging_revision_is_drift(self):
        defaults = dict(self.defaults)
        defaults['13'] = '109+debsuryorg13.1+2'
        plan = self.classify(defaults=defaults)
        self.assertTrue(plan['defaults']['changed'])
        self.assertTrue(plan['drift'])
        self.assertTrue(plan['auto_eligible'])

    def test_8_5_series_that_cannot_be_compared_is_review(self):
        upstream = dict(self.upstream, **{'8.5': {'version': '8.5.15'}})
        sury = {t: dict(rows) for t, rows in self.sury.items()}
        for t in sury:
            sury[t]['php8.5'] = '8.5.15-1+debsuryorg%s.1+1' % t
        series = dict(self.series)
        series['8.5'] = {'available': '8.5.15-1+debsuryorg24.04.1+1',
                         'snapshot': '8.5.14-2+debsuryorg24.04.1+1',
                         'changed': None, 'added': [], 'dropped': [],
                         'note': 'new tarball not found in the pool'}
        plan = self.classify(upstream=upstream, sury=sury, series=series)
        self.assertFalse(plan['auto_eligible'])
        self.assertTrue(any('could not be compared' in r and 'new tarball not found' in r
                            for r in plan['review_reasons']), plan['review_reasons'])

    def test_8_3_sury_revision_with_unchanged_series_is_auto(self):
        sury = {t: dict(rows) for t, rows in self.sury.items()}
        for t in sury:
            sury[t]['php8.3'] = '8.3.38-3+debsuryorg%s.1+1' % t
        series = dict(self.series)
        series['8.3'] = {'available': '8.3.38-3+debsuryorg24.04.1+1',
                         'snapshot': '8.3.38-2+debsuryorg24.04.1+1',
                         'changed': False, 'added': [], 'dropped': []}
        plan = self.classify(sury=sury, series=series)
        self.assertTrue(plan['drift'])
        self.assertTrue(plan['auto_eligible'])


# ---------------------------------------------------------------------------------------
# scripts/bump-release.py


class BumpReleaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.br = load_module('bump_release', 'scripts/bump-release.py')

    def test_parse_tag_and_version_order(self):
        br = self.br
        self.assertEqual(br.parse_tag('v0.10.0-rc.8'),
                         ('0.10.0', 'rc.8', '0.10.0-rc.8', '0.10.0~rc.8', '0.10.0_rc8'))
        self.assertEqual(br.parse_tag('v0.10.0'), ('0.10.0', None, '0.10.0', '0.10.0', '0.10.0'))
        self.assertLess(br.version_key('v0.10.0-rc.9'), br.version_key('v0.10.0-rc.10'))
        self.assertLess(br.version_key('v0.10.0-rc.10'), br.version_key('v0.10.0'))
        self.assertLess(br.version_key('v0.10.0'), br.version_key('v0.10.1'))
        with self.assertRaises(SystemExit):
            br.parse_tag('0.10.0')

    def test_bump_is_idempotent_and_refuses_downgrade(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        root = tmp / 'repo'
        for rel in ('obs/packages/volucer/_service', 'obs/packages/volucer/volucer.spec',
                    'obs/packages/volucer/volucer.dsc', 'obs/packages/volucer/debian.changelog',
                    'alpine/volucer/APKBUILD'):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, root / rel)
        fake = tmp / 'fake.tgz'
        fake.write_bytes(b'fake tarball')
        out = tmp / 'gh'

        def run(tag):
            return subprocess.run(
                [sys.executable, str(ROOT / 'scripts/bump-release.py'), 'volucer', tag,
                 '--root', str(root), '--apk-tarball', str(fake), '--date', '2026-12-31',
                 '--github-output', str(out)], capture_output=True, text=True)

        # Ahead of whatever the repository currently pins, so the test does not
        # turn into a downgrade check each time the packaging is bumped.
        self.assertEqual(run('v99.0.0').returncode, 0)
        self.assertIn('>v99.0.0<', (root / 'obs/packages/volucer/_service').read_text())
        self.assertIn('Version:        99.0.0', (root / 'obs/packages/volucer/volucer.spec').read_text())
        self.assertIn('pkgver=99.0.0', (root / 'alpine/volucer/APKBUILD').read_text())
        self.assertIn('  volucer-99.0.0.tar.gz', (root / 'alpine/volucer/APKBUILD').read_text())
        self.assertIn('changed=true', out.read_text())

        out.unlink()
        self.assertEqual(run('v99.0.0').returncode, 0)  # already pinned
        self.assertIn('changed=false', out.read_text())

        self.assertNotEqual(run('v0.10.0').returncode, 0)  # downgrade refused


if __name__ == '__main__':
    unittest.main()
