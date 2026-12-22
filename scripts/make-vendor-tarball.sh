#!/usr/bin/env bash
# Vendor a Rust workspace's crates into vendor.tar.gz for the OBS packages.
#
#   scripts/make-vendor-tarball.sh <repo-url-or-checkout> <git-tag-or-revision> [output]
#
# The public OBS has no cargo_vendor source service, so volucer and volucer-php-plugin commit
# a vendor.tar.gz beside their spec and Debian recipe. Regenerate it whenever the source tag
# or Cargo.lock changes and upload it with `osc add vendor.tar.gz`.
set -euo pipefail

REPO=${1:?usage: $0 <repo-url-or-checkout> <revision> [output]}
REVISION=${2:?usage: $0 <repo-url-or-checkout> <revision> [output]}
OUTPUT=${3:-vendor.tar.gz}

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

if [ -d "$REPO" ]; then
    git clone -q --no-local "$REPO" "$work/src"
else
    git clone -q "$REPO" "$work/src"
fi
git -C "$work/src" checkout -q "$REVISION"

(
    cd "$work/src"
    cargo vendor --locked vendor >/dev/null
    tar -czf "$OUTPUT" vendor
)
echo "wrote $OUTPUT"
