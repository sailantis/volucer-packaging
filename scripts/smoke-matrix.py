#!/usr/bin/env python3
"""Derive the smoke-test job matrix from targets.yml.

Usage: smoke-matrix.py [targets.yml]

Prints GitHub Actions step outputs (`include=<json>` and `count=<n>`) for a job that runs
scripts/test-repo.sh in every target's container, on each architecture the target builds for.

Per target, `smoke_repo` (repository path below repo.volucer.dev) and `smoke_image` (container
image) are either a template expanded with {family} and {release}, or a mapping keyed by
release for families whose names do not follow one template (openSUSE's Leap_16.0 is
opensuse/leap/16.0, Tumbleweed is opensuse/tumbleweed). The arch and runner columns are derived
from the target's `architectures` (falling back to the top-level list).
"""
import json
import sys

import yaml

# OBS architecture name -> (Docker platform arch, GitHub-hosted runner label). The runner's own
# architecture matches, so the container runs natively and no emulation is involved.
ARCHES = {
    'x86_64': ('amd64', 'ubuntu-latest'),
    'aarch64': ('arm64', 'ubuntu-24.04-arm'),
}


def expand(spec, key, family, release):
    if isinstance(spec, dict):
        if release not in spec:
            sys.exit(f'missing {key} for release {release!r}')
        spec = spec[release]
    if not isinstance(spec, str):
        sys.exit(f'{key} must be a template string or a per-release mapping')
    return spec.format(family=family, release=release)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else 'targets.yml'
    with open(path, encoding='utf-8') as f:
        cfg = yaml.safe_load(f)

    include = []
    for target in cfg['targets']:
        family = target['family']
        for key in ('smoke_repo', 'smoke_image'):
            if key not in target:
                sys.exit(f'target {family}: missing {key}')
            if isinstance(target[key], dict):
                unknown = set(target[key]) - set(target['releases'])
                if unknown:
                    sys.exit(f'target {family}: {key} has releases not in releases: {sorted(unknown)}')
        for release in target['releases']:
            repo = expand(target['smoke_repo'], 'smoke_repo', family, release)
            image = expand(target['smoke_image'], 'smoke_image', family, release)
            for obs_arch in target.get('architectures', cfg['architectures']):
                if obs_arch not in ARCHES:
                    sys.exit(f'target {family}: unknown architecture {obs_arch!r}')
                arch, runner = ARCHES[obs_arch]
                include.append({'repo': repo, 'image': image, 'arch': arch, 'runner': runner})

    if not include:
        sys.exit(f'no smoke-test entries derived from {path}')

    # One line each: step outputs are parsed as key=value.
    print('include=' + json.dumps(include, separators=(',', ':')))
    print(f'count={len(include)}')


if __name__ == '__main__':
    main()
