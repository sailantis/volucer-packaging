#!/usr/bin/env python3
"""Mirror the published home:sailantis OBS repositories into a local directory.

The OBS published API (https://api.opensuse.org/published/<project>/<repo>/...) is the
authoritative source for which files exist. It is slow (~10 s per listing) but exact, and
the file bytes are then fetched from the openSUSE CDN
(https://downloadcontent.opensuse.org/repositories/<project>/<repo>/...), which serves the
same current files at full speed; the authenticated API is the fallback download host.

Layout: OBS's repository names are build-system identifiers (xUbuntu_24.04, openSUSE_Leap_16.1,
SLE_16.0, ...); REPO_MAP turns them into the public URLs under DEST, which are lowercase,
distro-family first, then release: ubuntu/24.04, opensuse/leap/16.1, sles/16.0, el/9. Metadata
paths inside the repositories are relative, so the mapping is safe. Repositories not in
REPO_MAP (alpine, which CI publishes directly) keep their name and are not ours to sync.

Only runtime packages are mirrored: debuginfo/dbgsym, source packages, build-only packages
and OBS's own repo config files are excluded. OBS metadata still lists those, as it does on
the openSUSE mirrors (which strip debuginfo too); package managers only download the files
they actually need.

OBS rebuilds a package in place when its sources change and the version/release stays the
same, so a published RPM keeps its NEVRA file name but changes its bytes. (DEB releases get a
new version suffix on every rebuild, but the same applies to any file name that is reused.)
Local package files are therefore verified against the checksums the upstream repository
metadata publishes, instead of being assumed current by name.

Run as root (reads /etc/volucer-repo/obs-auth). Exit code is non-zero if any repository
failed to sync; files are written via temp file + rename and metadata is fetched after the
package files of a repository, so a client never sees a half-written file.
"""

import argparse
import base64
import concurrent.futures
import gzip
import hashlib
import lzma
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

API_BASE = "https://api.opensuse.org/published/{project}"
CDN_BASE = "https://downloadcontent.opensuse.org/repositories/{project}"
DEFAULT_PROJECT = "home:sailantis"
DEFAULT_DEST = "/var/srv/volucer-repo"
AUTH_FILE = "/etc/volucer-repo/obs-auth"

# OBS repository name -> public path under DEST (and so under https://repo.volucer.dev/).
# Lowercase distro family first, then release: the URL is what a user types into a repo
# config, so it reads as a path, not as an OBS project identifier. A nested value is fine:
# sync_repo() joins it onto DEST and creates the directory.
REPO_MAP = {
    "xUbuntu_22.04": "ubuntu/22.04",
    "xUbuntu_24.04": "ubuntu/24.04",
    "xUbuntu_26.04": "ubuntu/26.04",
    "Debian_12": "debian/12",
    "Debian_13": "debian/13",
    "Fedora_43": "fedora/43",
    "Fedora_44": "fedora/44",
    "openSUSE_Leap_16.0": "opensuse/leap/16.0",
    "openSUSE_Leap_16.1": "opensuse/leap/16.1",
    "openSUSE_Tumbleweed": "opensuse/tumbleweed",
    "SLE_16.0": "sles/16.0",
    "SLE_16.1": "sles/16.1",
    "EL_9": "el/9",
}

# Subdirectories that hold packages or metadata (repocache is OBS-internal, src is source).
KNOWN_DIRS = {"x86_64", "aarch64", "noarch", "amd64", "arm64", "all", "repodata", "src", "repocache"}
SKIP_DIRS = {"repocache", "src"}

# Excluded files:
#   *.mirrorlist, *.src.rpm, *.dsc, debian/orig source tarballs - source packages. The small
#   Sources[.gz] index stays: the apt Release file lists its checksum, and deb-src users need it.
#   rust-toolchain*, volucer-packaging-scripts* - build-only packages
#   home:sailantis.repo / .list - OBS-generated repo configs with OBS URLs and xUbuntu paths
#   *-debuginfo-*, *-debugsource-*, *-dbgsym_*, *.ddeb - debug symbols
SKIP_PATTERNS = [
    re.compile(p)
    for p in (
        r"\.mirrorlist$",
        r"\.src\.rpm$",
        r"\.dsc$",
        r"\.debian\.tar\.[a-z0-9]+$",
        r"\.orig\.tar\.[a-z0-9]+$",
        r"^rust-toolchain",
        r"^volucer-packaging-scripts",
        r"^home:sailantis\.(repo|list)$",
        r"-debuginfo-",
        r"-debugsource-",
        r"-dbgsym_",
        r"\.ddeb$",
    )
]

METADATA_RE = re.compile(r"^(InRelease|Release|Release\.gpg|Release\.key|Packages|Packages\.gz|Packages\.xz|Sources|Sources\.gz|Sources\.xz)$")


def log(msg):
    print(msg, flush=True)


def read_auth(path):
    user = pw = None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            key, sep, value = line.strip().partition("=")
            if not sep:
                continue
            if key == "user":
                user = value
            elif key == "pass":
                pw = value
    if not user or not pw:
        raise SystemExit(f"{path}: expected user= and pass= lines")
    return user, pw


def fetch(url, headers, method="GET", timeout=120):
    req = urllib.request.Request(url, headers=headers, method=method)
    return urllib.request.urlopen(req, timeout=timeout)


def list_dir(url, headers, timeout=60, attempts=4):
    for attempt in range(1, attempts + 1):
        try:
            with fetch(url, headers, timeout=timeout) as resp:
                data = resp.read()
            break
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            # The OBS published API answers 401/5xx transiently under load; retry with backoff.
            retryable = isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 429, 500, 502, 503, 504)
            if not retryable or attempt == attempts:
                raise
            time.sleep(2 ** attempt)
    root = ET.fromstring(data)
    if root.tag != "directory":
        raise RuntimeError(f"unexpected response for {url}: <{root.tag}>")
    return [entry.get("name") for entry in root.findall("entry") if entry.get("name")]


def skipped(name):
    return any(p.search(name) for p in SKIP_PATTERNS)


def discover(repo_api_url, headers, workers):
    """Return the list of published files (paths relative to the repository root)."""
    files = []
    root_entries = list_dir(repo_api_url, headers)
    subdirs = [e for e in root_entries if e in KNOWN_DIRS and e not in SKIP_DIRS]
    for name in root_entries:
        if name in KNOWN_DIRS or skipped(name):
            continue
        files.append(name)
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        futures = {d: pool.submit(list_dir, f"{repo_api_url}/{d}", headers) for d in subdirs}
    for d, fut in futures.items():
        try:
            entries = fut.result()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise
        for name in entries:
            if not skipped(name):
                files.append(f"{d}/{name}")
    return files


def head(url, timeout=30):
    """Return (size, mtime) from a HEAD request, or None if unavailable."""
    try:
        with fetch(url, {}, method="HEAD", timeout=timeout) as resp:
            size = int(resp.headers.get("Content-Length", "-1"))
            lm = resp.headers.get("Last-Modified")
            mtime = int(parsedate_to_datetime(lm).timestamp()) if lm else None
            return size, mtime
    except Exception:
        return None


def download(url, headers, dest_path, timeout=300, want=None):
    """Fetch url into dest_path via a temp file, so readers never see a partial file.

    When want=(algorithm, hexdigest) is given, the downloaded bytes are checked before the
    file is moved into place; a mismatch raises and leaves the previous file untouched.
    """
    tmp = f"{dest_path}.tmp.{os.getpid()}"
    try:
        with fetch(url, headers, timeout=timeout) as resp:
            length = resp.headers.get("Content-Length")
            expected = int(length) if length and length.isdigit() else None
            with open(tmp, "wb") as fh:
                n = 0
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
                    n += len(chunk)
                fh.flush()
                os.fsync(fh.fileno())
            if expected is not None and n != expected:
                raise RuntimeError(f"short download: {n} != {expected}")
            if want is not None and not matches(tmp, want):
                raise RuntimeError("downloaded bytes do not match the published metadata checksum")
            lm = resp.headers.get("Last-Modified")
            if lm:
                ts = parsedate_to_datetime(lm).timestamp()
                os.utime(tmp, (ts, ts))
        os.replace(tmp, dest_path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# Files that carry the per-package checksums: RPM uses the primary index referenced by
# repodata/repomd.xml, DEB uses Packages (OBS writes it uncompressed; .gz/.xz are derived).
def _rpm_checksums(blob):
    """Yield (location, (algorithm, hexdigest)) for an RPM primary.xml document."""
    for block in re.findall(r"<package\b.*?</package>", blob, re.S):
        loc = re.search(r'<location href="([^"]+)"', block)
        cs = re.search(r'<checksum type="(sha256|sha512|sha1)"[^>]*>([0-9a-fA-F]+)</checksum>', block)
        if loc and cs:
            yield loc.group(1), (cs.group(1).lower(), cs.group(2).lower())


def _deb_checksums(blob):
    """Yield (location, (algorithm, hexdigest)) for a DEB Packages document."""
    for block in blob.split("\n\n"):
        loc = re.search(r"^Filename:\s*(\S+)", block, re.M)
        if not loc:
            continue
        for field, algo in (("SHA256", "sha256"), ("SHA512", "sha512"), ("SHA1", "sha1"), ("MD5sum", "md5")):
            cs = re.search(rf"^{field}:\s*([0-9a-fA-F]+)", block, re.M)
            if cs:
                yield loc.group(1), (algo, cs.group(1).lower())
                break


def fetch_bytes(rel, repo_cdn_url, repo_api_url, headers, timeout=120):
    """Download a published file from the CDN, falling back to the authenticated API."""
    quoted = urllib.parse.quote(rel, safe="/~:+")
    for url, hdrs in ((f"{repo_cdn_url}/{quoted}", {}), (f"{repo_api_url}/{quoted}", headers)):
        try:
            with fetch(url, hdrs, timeout=timeout) as resp:
                return resp.read()
        except Exception:
            continue
    return None


def published_checksums(repo_cdn_url, repo_api_url, headers, files):
    """Map published package files to the checksum their repository metadata lists.

    The metadata is fetched from upstream rather than read from the local mirror, so a rebuild
    that OBS republished is noticed even when no file name changed and only the metadata did.
    """
    out = {}
    repomd = next((f for f in files if f == "repodata/repomd.xml" or f.endswith("/repodata/repomd.xml")), None)
    if repomd is not None:
        blob = fetch_bytes(repomd, repo_cdn_url, repo_api_url, headers)
        if blob is None:
            return out
        pri = re.search(rb'href="([^"]*primary[^"]*)"', blob)
        if pri is None:
            return out
        pri_rel = pri.group(1).decode()
        pri_blob = fetch_bytes(pri_rel, repo_cdn_url, repo_api_url, headers)
        if pri_blob is None:
            return out
        if pri_rel.endswith(".gz"):
            pri_blob = gzip.decompress(pri_blob)
        elif pri_rel.endswith(".xz"):
            pri_blob = lzma.decompress(pri_blob)
        out.update(_rpm_checksums(pri_blob.decode("utf-8", "replace")))
        return out

    packages = next((f for f in files if os.path.basename(f) == "Packages"), None)
    if packages is not None:
        blob = fetch_bytes(packages, repo_cdn_url, repo_api_url, headers)
        if blob is not None:
            out.update(_deb_checksums(blob.decode("utf-8", "replace")))
    return out


def matches(path, want):
    algo, digest = want
    h = hashlib.new(algo)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().lower() == digest


def sync_repo(repo_api_url, repo_cdn_url, headers, public_name, dest, workers):
    files = discover(repo_api_url, headers, workers)
    repo_dest = os.path.join(dest, public_name)
    os.makedirs(repo_dest, exist_ok=True)

    # Package files first, metadata last, so metadata is never ahead of the files it lists.
    meta_files = [f for f in files if METADATA_RE.search(os.path.basename(f)) or f.startswith("repodata/")]
    meta_set = set(meta_files)
    pkg_files = [f for f in files if f not in meta_set]

    # OBS rebuilds a package in place: the file name keeps its NEVRA and the bytes change. A
    # local copy is therefore only current if it matches the checksum the metadata publishes.
    published = published_checksums(repo_cdn_url, repo_api_url, headers, files)
    if not published:
        log(f"{public_name}: WARNING: no checksums found in the published metadata; "
            "existing package files are kept by name and republished changes will be missed")

    def cdn_url(rel):
        return f"{repo_cdn_url}/{urllib.parse.quote(rel, safe='/~:+')}"

    def api_url(rel):
        return f"{repo_api_url}/{urllib.parse.quote(rel, safe='/~:+')}"

    def handle(rel):
        target = os.path.join(repo_dest, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        want = published.get(rel)
        if os.path.exists(target):
            if rel not in meta_set:
                if want is None or matches(target, want):
                    return ("skip", rel)
                # The file was republished under the same name; download it again.
            else:
                info = head(cdn_url(rel))
                if info is not None and info[0] == os.path.getsize(target):
                    if info[1] is None or abs(info[1] - int(os.path.getmtime(target))) <= 2:
                        return ("skip", rel)
        for url, hdrs in ((cdn_url(rel), {}), (api_url(rel), headers)):
            try:
                download(url, hdrs, target, want=want)
                return ("get", rel)
            except urllib.error.HTTPError as exc:
                if exc.code in (403, 404):
                    continue
                return ("err", f"{rel}: HTTP {exc.code} from {url}")
            except Exception as exc:
                return ("err", f"{rel}: {exc} from {url}")
        return ("err", f"{rel}: not found on CDN or API")

    downloaded = unchanged = 0
    errors = []

    def run(batch):
        nonlocal downloaded, unchanged
        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            for kind, rel in pool.map(handle, batch):
                if kind == "get":
                    downloaded += 1
                elif kind == "skip":
                    unchanged += 1
                else:
                    errors.append(rel)

    run(pkg_files)
    # Metadata last, and only when every package file it references is in place: a client must
    # never see an index that points at bytes the mirror does not hold yet.
    if errors:
        log(f"{public_name}: {len(errors)} package file errors; metadata left at its previous version")
    else:
        run(meta_files)

    # Remove files OBS no longer publishes, then empty directories.
    expected = set(files)
    for root, _dirnames, filenames in os.walk(repo_dest, topdown=False):
        for name in filenames:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, repo_dest).replace(os.sep, "/")
            if rel not in expected:
                os.unlink(full)
        for name in os.listdir(root):
            full = os.path.join(root, name)
            if os.path.isdir(full) and not os.listdir(full):
                os.rmdir(full)

    log(f"{public_name}: {len(files)} files, {downloaded} downloaded, {unchanged} unchanged, {len(errors)} errors")
    return errors


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", default=DEFAULT_PROJECT)
    ap.add_argument("--dest", default=DEFAULT_DEST)
    ap.add_argument("--auth-file", default=AUTH_FILE)
    ap.add_argument("--repo", action="append", help="sync only this OBS repository (repeatable)")
    ap.add_argument("--workers", type=int, default=4, help="parallel file operations per repository")
    ap.add_argument("--repo-workers", type=int, default=3, help="repositories synced in parallel")
    ap.add_argument("--dry-run", action="store_true", help="list what would be synced and exit")
    args = ap.parse_args()

    user, pw = read_auth(args.auth_file)
    headers = {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}
    project = urllib.parse.quote(args.project, safe=":/")
    api_base = API_BASE.format(project=project)
    cdn_base = CDN_BASE.format(project=project)

    repos = list_dir(api_base, headers)
    if args.repo:
        repos = [r for r in repos if r in args.repo]
    if args.dry_run:
        for repo in repos:
            files = discover(f"{api_base}/{repo}", headers, args.workers)
            log(f"{repo} -> {REPO_MAP.get(repo, repo)}: {len(files)} files")
        return 0

    os.makedirs(args.dest, exist_ok=True)
    lock_fh = open("/run/volucer-repo-sync.lock", "w")
    try:
        import fcntl

        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("another sync is running; exiting")
        return 0

    started = time.time()
    all_errors = []

    def run(repo):
        public_name = REPO_MAP.get(repo, repo)
        try:
            errors = sync_repo(f"{api_base}/{repo}", f"{cdn_base}/{repo}", headers, public_name, args.dest, args.workers)
        except Exception as exc:
            log(f"{public_name}: FAILED: {exc}")
            return [f"{public_name}: {exc}"]
        return [f"{public_name}/{e}" for e in errors]

    # The published API needs ~10 s per listing, so repositories are synced in parallel.
    with concurrent.futures.ThreadPoolExecutor(args.repo_workers) as pool:
        for errors in pool.map(run, repos):
            all_errors.extend(errors)

    log(f"sync finished in {time.time() - started:.0f}s, {len(all_errors)} errors")
    for err in all_errors[:50]:
        log(f"  {err}")
    return 1 if all_errors else 0


if __name__ == "__main__":
    sys.exit(main())
