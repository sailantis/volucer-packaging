#!/usr/bin/env python3
"""Publish https://repo.volucer.dev atomically.

The mirror is served from LIVE. Every publish builds a complete new tree beside it
(STAGING, same filesystem), verifies it, and exchanges the two directories with a single
renameat2(RENAME_EXCHANGE). A client therefore sees either the old tree or the new one,
never a mix of the two, and a publish that fails leaves the previous tree untouched.

Three properties make that safe:

* Packages are content-addressed: <repo>/pool/sha256/<xx>/<sha256>/<file>. A package that
  OBS rebuilt under the same name gets a new directory name, so a published URL never changes
  its bytes and can be cached forever.
* Metadata is generated here and signed with our own key (/etc/volucer-repo/signing) rather
  than copied from OBS: DEB Packages/Release/InRelease/by-hash, RPM repodata/repomd.xml, and
  the RPM packages themselves are re-signed with the same key.
* Two generations are kept: the files the current metadata references and those the previous
  metadata referenced, so a client that fetched metadata just before the swap can still
  download everything it lists. Anything older is dropped.

Subcommands:
  sync                   mirror the published home:sailantis OBS repositories
  alpine RELEASE ARCH    publish an APK repository uploaded by CI into INCOMING
  check                  verify the live tree

Published layout:
  <family>/<release>/               one repository (ubuntu/24.04, opensuse/leap/16.1, el/9, ...)
    pool/sha256/xx/<sha256>/<file>  packages, addressed by the sha256 of the published bytes
    Packages, Packages.gz, Release, InRelease, Release.gpg, Release.key, by-hash/...    DEB
    repodata/repomd.xml, repodata/<sha256>-primary.xml.gz, ..., .asc, .key             RPM
  alpine/<release>/<arch>/          APK repository (name-addressed: apk indexes have no path)
  alpine/alpine-keys/volucer.rsa.pub    the abuild key the APK repository is signed with
  volucer.asc                       our signing key, the same file for every repository
"""

import argparse
import base64
import concurrent.futures
import ctypes
import gzip
import hashlib
import io
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from email.utils import formatdate, parsedate_to_datetime

API_BASE = "https://api.opensuse.org/published/{project}"
CDN_BASE = "https://downloadcontent.opensuse.org/repositories/{project}"
DEFAULT_PROJECT = "home:sailantis"
AUTH_FILE = "/etc/volucer-repo/obs-auth"

# LIVE is what nginx serves; STAGING is the tree a publish is built in; INCOMING is what the
# Alpine CI uploads into (through rrsync). STAGING must be a sibling of LIVE so the exchange
# is a rename inside one filesystem.
LIVE = os.environ.get("VOLUCER_REPO_LIVE", "/var/srv/volucer-repo")
STAGING = LIVE + ".staging"
INCOMING = os.environ.get("VOLUCER_REPO_INCOMING", "/var/srv/volucer-repo.incoming")
CACHE = os.environ.get("VOLUCER_REPO_CACHE", "/var/srv/volucer-repo.cache")
LOCK_FILE = os.environ.get("VOLUCER_REPO_LOCK", "/run/volucer-repo-publish.lock")

SIGN_DIR = "/etc/volucer-repo/signing"
GNUPGHOME = os.path.join(SIGN_DIR, "gnupg")
PASSPHRASE_FILE = os.path.join(SIGN_DIR, "passphrase")
FINGERPRINT_FILE = os.path.join(SIGN_DIR, "fingerprint")
PUBKEY_PEM = os.path.join(SIGN_DIR, "volucer.asc")
PUBKEY_BIN = os.path.join(SIGN_DIR, "pubring.gpg")
RPMDB = os.path.join(SIGN_DIR, "rpmdb")
ALPINE_PUBKEY = "/etc/volucer-repo/alpine-rsa.pub"

STATE_FILE = os.path.join(CACHE, "state.json")
STATE_PENDING = os.path.join(CACHE, "state.pending")
REPOS_FILE = os.path.join(CACHE, "repos.json")
RPMSIGN_FILE = os.path.join(CACHE, "rpmsign.json")

# OBS repository name -> public path under LIVE (and so under https://repo.volucer.dev/).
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

KNOWN_DIRS = {"x86_64", "aarch64", "noarch", "amd64", "arm64", "all", "repodata", "src", "repocache"}
SKIP_DIRS = {"repocache", "src"}

# Excluded files:
#   *.mirrorlist, *.src.rpm, *.dsc, debian/orig source tarballs, Sources* - source packages
#     (we do not mirror them, and a Sources index would list files we do not hold)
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
        r"^Sources(\.gz|\.xz)?$",
    )
]

# OBS metadata, which is replaced by freshly generated and signed files of our own.
DEB_META_RE = re.compile(r"^(InRelease|Release(\.gpg|\.key)?|Packages(\.gz|\.xz|\.zst)?)$")

def log(msg):
    print(msg, flush=True)


def die(msg):
    print(f"error: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(2)


# ---------------------------------------------------------------------------------------
# files, hashes, small helpers


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_file(algo, path):
    h = hashlib.new(algo)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def write_file(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Unlink first: the path may be a hardlink to a live file (from link_from_live), and
    # writing through it would change what nginx is serving right now.
    if os.path.exists(path):
        os.unlink(path)
    with open(path, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(path, mode)


# ---------------------------------------------------------------------------------------
# locking, staging, swap


class PublishLock:
    """The one lock every publish takes, so the OBS sync and an Alpine upload never overlap."""

    def __enter__(self):
        import fcntl

        self.fh = open(LOCK_FILE, "a+")
        deadline = time.time() + 1800
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.time() > deadline:
                    die("another publish has held the lock for 30 minutes")
                time.sleep(1)

    def __exit__(self, *exc):
        import fcntl

        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def prepare_staging():
    if os.path.exists(STAGING):
        shutil.rmtree(STAGING)
    os.makedirs(STAGING)
    os.chmod(STAGING, 0o755)
    os.makedirs(os.path.join(STAGING, ".tmp"))


def discard_staging():
    shutil.rmtree(STAGING, ignore_errors=True)


def link_from_live(rel):
    """Hardlink LIVE/rel into STAGING/rel. The linked file must never be modified afterwards."""
    dst = os.path.join(STAGING, rel)
    if os.path.exists(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.link(os.path.join(LIVE, rel), dst)


def stage_path(rel):
    return os.path.join(STAGING, rel)


def exchange_live_and_staging():
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    libc.renameat2.restype = ctypes.c_int
    AT_FDCWD = -100
    RENAME_EXCHANGE = 2
    if libc.renameat2(AT_FDCWD, os.fsencode(STAGING), AT_FDCWD, os.fsencode(LIVE), RENAME_EXCHANGE) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))
    # STAGING now holds the tree that was live a moment ago; the caller records the new
    # generation and then removes it.


# ---------------------------------------------------------------------------------------
# generations: which files belong to the current and the previous one


def walk_files(root):
    out = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            out.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/"))
    return out


def load_state():
    state = read_json(STATE_FILE, None)
    pending = read_json(STATE_PENDING, None)
    if pending is not None:
        # finish_publish wrote the next state before swapping the trees. If LIVE still has the
        # staged root's inode the swap happened and only the state.json rename was interrupted;
        # otherwise the swap never ran and the old state is still the right one.
        try:
            st = os.stat(LIVE)
        except FileNotFoundError:
            st = None
        if st is not None and [st.st_dev, st.st_ino] == pending.get("live_root"):
            state = pending["state"]
        os.unlink(STATE_PENDING)
    if state is None:
        # First publish of the atomic layout: everything live now is the current generation,
        # so nothing a client may still be using is dropped by the first swap.
        state = {"generation": 0, "current": sorted(walk_files(LIVE)) if os.path.isdir(LIVE) else []}
    return state


# ---------------------------------------------------------------------------------------
# signing


def key_fingerprint():
    with open(FINGERPRINT_FILE, encoding="utf-8") as fh:
        return fh.read().strip()


# Every signature spawns gpg (RSA 4096) or rpm -> gpg. The host has 8 GB and the pool is
# downloaded by up to workers * repo-workers threads, so signing is capped separately: gpg
# fails with "not enough memory" long before the downloads are through.
SIGNING_SLOTS = threading.BoundedSemaphore(int(os.environ.get("VOLUCER_REPO_SIGN_SLOTS", "4")))


def key_created():
    out = subprocess.run(
        ["gpg", "--homedir", GNUPGHOME, "--with-colons", "--list-keys", key_fingerprint()],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for line in out.splitlines():
        if line.startswith("pub:"):
            return int(line.split(":")[5])
    die("signing key not found in " + GNUPGHOME)


def gpg_sign(src, dst, mode, epoch=None):
    """Clearsign or detached-sign a file. epoch pins the signature timestamp for reproducible
    output; without it the current time is used."""
    cmd = [
        "gpg", "--batch", "--yes", "--no-tty", "--pinentry-mode", "loopback",
        "--passphrase-file", PASSPHRASE_FILE, "--no-secmem-warning",
        "--digest-algo", "sha256", "-u", key_fingerprint(),
    ]
    if epoch is not None:
        cmd += ["--faked-system-time", f"{max(epoch, KEY_CREATED_EPOCH)}!"]
    if mode == "clear":
        cmd += ["--clearsign", "-o", dst, src]
    else:
        cmd += ["--armor", "--detach-sign", "-o", dst, src]
    with SIGNING_SLOTS:
        r = subprocess.run(cmd, env=dict(os.environ, GNUPGHOME=GNUPGHOME), capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"gpg signing {os.path.basename(src)} failed: {r.stderr.strip()}")


def gpg_verify(*args):
    r = subprocess.run(["gpgv", "--keyring", PUBKEY_BIN, *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("signature check failed: " + (r.stderr or r.stdout).strip().replace("\n", " "))


def rpm_addsign(path):
    """Replace an RPM's signature with ours, in place.

    The signature timestamp is fixed (the key's creation time) so that signing the same bytes
    always produces the same file: whether the package was downloaded now, downloaded last
    week or adopted from the pre-pool tree, its content-addressed URL is the same.
    """
    home = tempfile.mkdtemp(dir=os.path.join(STAGING, ".tmp"), prefix="rpmhome-")
    try:
        sign_cmd = (
            "%{__gpg} --batch --no-verbose --no-armor --pinentry-mode loopback"
            f" --passphrase-file {PASSPHRASE_FILE} --no-secmem-warning"
            f' --faked-system-time {KEY_CREATED_EPOCH}! -u "%{{_gpg_name}}"'
            " -sbo %{__signature_filename} --digest-algo sha256 %{__plaintext_filename}"
        )
        cmd = [
            "rpm",
            "--define", f"_gpg_name {key_fingerprint()}",
            "--define", "__gpg /usr/bin/gpg",
            "--define", f"__gpg_sign_cmd {sign_cmd}",
            "--addsign", path,
        ]
        with SIGNING_SLOTS:
            r = subprocess.run(cmd, env=dict(os.environ, HOME=home, GNUPGHOME=GNUPGHOME),
                               capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"rpm --addsign {os.path.basename(path)} failed: {r.stderr.strip()}")
    finally:
        shutil.rmtree(home, ignore_errors=True)
    r = subprocess.run(["rpmkeys", "--dbpath", RPMDB, "--checksig", path], capture_output=True, text=True)
    if r.returncode != 0 or "signatures OK" not in (r.stdout + r.stderr):
        raise RuntimeError(f"our signature does not verify on {os.path.basename(path)}: {r.stdout.strip()}")


# ---------------------------------------------------------------------------------------
# OBS published API: listings and the package checksums OBS publishes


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


def fetch_bytes(rel, repo_cdn_url, repo_api_url, headers, timeout=120):
    """Download a published file from the CDN, falling back to the authenticated API."""
    quoted = urllib.parse.quote(rel, safe="/~:+")
    for url, hdrs in ((f"{repo_cdn_url}/{quoted}", {}), (f"{repo_api_url}/{quoted}", headers)):
        for attempt in range(1, 4):
            try:
                with fetch(url, hdrs, timeout=timeout) as resp:
                    return resp.read()
            except urllib.error.HTTPError as exc:
                # The CDN answers 429/5xx under load; a retry is cheaper than failing the
                # whole repository (its metadata is the only checksum source we have).
                if attempt == 3 or exc.code not in (401, 429, 500, 502, 503, 504):
                    break
                time.sleep(2 ** attempt)
            except Exception:
                if attempt == 3:
                    break
                time.sleep(2 ** attempt)
    return None


def published_checksums(repo_cdn_url, repo_api_url, headers, files, kind):
    """Map published package files to the (algorithm, hexdigest) their upstream metadata
    lists for them.

    The upstream metadata is read rather than our own, so a rebuild OBS republished is noticed
    even when no file name changed and only the metadata did. The algorithm differs per
    project (OBS uses sha256 on some repositories and sha512 on the openSUSE ones), so the
    digest is stored with its name.
    """
    out = {}
    if kind == "rpm":
        repomd = next((f for f in files if f.endswith("repodata/repomd.xml")), None)
        if repomd is None:
            return out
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
        for block in re.findall(r"<package\b.*?</package>", pri_blob.decode("utf-8", "replace"), re.S):
            loc = re.search(r'<location href="([^"]+)"', block)
            cs = re.search(r'<checksum type="(sha256|sha512)"[^>]*>([0-9a-fA-F]+)</checksum>', block)
            if loc and cs:
                out[loc.group(1)] = (cs.group(1).lower(), cs.group(2).lower())
        return out

    packages = next((f for f in files if os.path.basename(f) == "Packages"), None)
    if packages is None:
        return out
    blob = fetch_bytes(packages, repo_cdn_url, repo_api_url, headers)
    if blob is None:
        return out
    for block in blob.decode("utf-8", "replace").split("\n\n"):
        loc = re.search(r"^Filename:\s*(\S+)", block, re.M)
        if not loc:
            continue
        for field, algo in (("SHA256", "sha256"), ("SHA512", "sha512")):
            cs = re.search(rf"^{field}:\s*([0-9a-fA-F]+)", block, re.M)
            if cs:
                out[loc.group(1)] = (algo, cs.group(1).lower())
                break
    return out


# ---------------------------------------------------------------------------------------
# DEB metadata: generated and signed here


def sort_stanzas(packages):
    """Order Packages stanzas so the same packages always produce the same bytes."""

    def key(stanza):
        fields = []
        for line in stanza.split(b"\n"):
            name, _, value = line.partition(b":")
            fields.append(value.strip() if name in (b"Package", b"Architecture", b"Version", b"Filename") else b"")
        return tuple(fields)

    return b"\n\n".join(sorted((s for s in packages.split(b"\n\n") if s.strip()), key=key)) + b"\n\n"


def gzip_bytes(data):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as gz:
        gz.write(data)
    return buf.getvalue()


DEB_HASHES = (("MD5Sum", "md5"), ("SHA1", "sha1"), ("SHA256", "sha256"), ("SHA512", "sha512"))
DEB_BY_HASH = ("SHA256", "SHA512")


def parse_release(data):
    """Yield (field, algorithm, digest, size, name) for every checksum line of a Release file."""
    algos = dict(DEB_HASHES)
    field = None
    for line in data.decode().splitlines():
        if not line.startswith(" ") and line.endswith(":"):
            field = line[:-1]
            continue
        if field in algos:
            m = re.match(r"^ (\S+) +(\d+) (.+)$", line)
            if m:
                yield field, algos[field], m.group(1), int(m.group(2)), m.group(3)


def write_deb_metadata(repo_rel, packages):
    """Write Packages, Release, by-hash and their signatures; return the files written."""
    repo_dir = stage_path(repo_rel)
    written = []

    def put(name, data):
        write_file(os.path.join(repo_dir, name), data)
        written.append(f"{repo_rel}/{name}")

    index = {"Packages": packages, "Packages.gz": gzip_bytes(packages)}
    for name, data in index.items():
        put(name, data)

    archs = sorted({m.decode() for m in re.findall(rb"^Architecture: (\S+)", packages, re.M)} - {"all"})
    lines = [
        "Origin: Volucer",
        "Label: Volucer",
        f"Suite: {repo_rel.rsplit('/', 1)[-1]}",
        f"Codename: {repo_rel.rsplit('/', 1)[-1]}",
        f"Architectures: {' '.join(archs) or 'amd64 arm64'}",
        f"Date: {formatdate(usegmt=True)}",
        "Acquire-By-Hash: yes",
        f"Description: Volucer packages for {repo_rel}",
    ]
    for field, algo in DEB_HASHES:
        lines.append(f"{field}:")
        for name, data in index.items():
            lines.append(f" {hashlib.new(algo, data).hexdigest()} {len(data)} {name}")
    put("Release", ("\n".join(lines) + "\n").encode())

    for field in DEB_BY_HASH:
        algo = dict(DEB_HASHES)[field]
        for data in index.values():
            put(f"by-hash/{field}/{hashlib.new(algo, data).hexdigest()}", data)

    release_path = os.path.join(repo_dir, "Release")
    gpg_sign(release_path, os.path.join(repo_dir, "InRelease"), "clear")
    gpg_sign(release_path, os.path.join(repo_dir, "Release.gpg"), "detach")
    written += [f"{repo_rel}/InRelease", f"{repo_rel}/Release.gpg"]
    put("Release.key", read_bytes(PUBKEY_PEM))
    return written


def live_deb_metadata(repo_rel):
    """The metadata files the live Release refers to (current generation only)."""
    release = os.path.join(LIVE, repo_rel, "Release")
    if not os.path.exists(release):
        return None
    files = ["Release", "InRelease", "Release.gpg", "Release.key", "Packages", "Packages.gz"]
    for field, _algo, digest, _size, name in parse_release(read_bytes(release)):
        if name not in files:
            files.append(name)
        if field in DEB_BY_HASH:
            files.append(f"by-hash/{field}/{digest}")
    return [f"{repo_rel}/{name}" for name in files]


def verify_deb(root, repo_rel):
    repo_dir = os.path.join(root, repo_rel)
    gpg_verify(os.path.join(repo_dir, "InRelease"))
    gpg_verify(os.path.join(repo_dir, "Release.gpg"), os.path.join(repo_dir, "Release"))
    release = read_bytes(os.path.join(repo_dir, "Release"))
    entries = list(parse_release(release))
    if not entries:
        raise RuntimeError("Release lists no files")
    if b"Acquire-By-Hash: yes" not in release:
        raise RuntimeError("Release does not enable Acquire-By-Hash")
    for field, algo, digest, size, name in entries:
        path = os.path.join(repo_dir, name)
        if not os.path.exists(path):
            raise RuntimeError(f"Release lists {name}, which is missing")
        if os.path.getsize(path) != size or hash_file(algo, path) != digest:
            raise RuntimeError(f"{name}: does not match the {algo} in Release")
        if field in DEB_BY_HASH:
            bh = os.path.join(repo_dir, "by-hash", field, digest)
            if not os.path.exists(bh) or hash_file(algo, bh) != digest:
                raise RuntimeError(f"by-hash/{field}/{digest} is missing or wrong")
    if read_bytes(os.path.join(repo_dir, "Release.key")) != read_bytes(PUBKEY_PEM):
        raise RuntimeError("Release.key is not our signing key")
    packages = read_bytes(os.path.join(repo_dir, "Packages"))
    count = 0
    for stanza in packages.split(b"\n\n"):
        if not stanza.strip():
            continue
        count += 1
        fields = {}
        for line in stanza.split(b"\n"):
            if line[:1] == b" ":
                continue
            name, _, value = line.partition(b":")
            fields[name.strip()] = value.strip()
        filename = fields.get(b"Filename", b"").decode()
        if not filename.startswith("pool/sha256/"):
            raise RuntimeError(f"{fields.get(b'Package', b'?')!r} is not in the content-addressed pool")
        path = os.path.join(repo_dir, filename)
        if not os.path.exists(path):
            raise RuntimeError(f"Packages lists {filename}, which is missing")
        if os.path.getsize(path) != int(fields[b"Size"]) or sha256_file(path) != fields[b"SHA256"].decode():
            raise RuntimeError(f"{filename}: does not match Packages")
    if count == 0:
        raise RuntimeError("Packages lists no packages")


def build_deb_repo(public_name, cached):
    """Build the DEB metadata for one repository in STAGING.

    If the package set is byte-identical to what the live metadata describes, the live
    metadata (with its signatures) is reused, so an unchanged repository does not get a new
    InRelease every fifteen minutes.
    """
    repo_dir = stage_path(public_name)
    r = subprocess.run(["apt-ftparchive", "packages", "pool"], cwd=repo_dir, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("apt-ftparchive packages failed: " + r.stderr.decode(errors="replace").strip()[:300])
    packages = sort_stanzas(r.stdout)
    fingerprint = hashlib.sha256(packages).hexdigest()

    if cached.get("fingerprint") == fingerprint:
        live = live_deb_metadata(public_name)
        if live:
            try:
                for rel in live:
                    link_from_live(rel)
                verify_deb(STAGING, public_name)
                return None, live
            except Exception as exc:
                log(f"{public_name}: live metadata not reused ({exc}); regenerating")
                for rel in live:
                    path = stage_path(rel)
                    if os.path.exists(path):
                        os.unlink(path)

    return fingerprint, write_deb_metadata(public_name, packages)


# ---------------------------------------------------------------------------------------
# RPM metadata: generated with createrepo_c, signed here


def write_rpm_metadata(repo_rel, pkg_rel_paths, out_dir):
    """Run createrepo_c over the staged packages into out_dir and sign repomd.xml.

    The revision is the newest package mtime rather than the clock, and the signature
    timestamp follows it, so an unchanged package set produces byte-identical repodata and
    repomd.xml.asc.
    """
    repo_dir = stage_path(repo_rel)
    listing = os.path.join(STAGING, ".tmp", f"pkgs-{threading.get_ident()}.txt")
    with open(listing, "w", encoding="utf-8") as fh:
        fh.write("\n".join(sorted(pkg_rel_paths)) + "\n")
    os.makedirs(out_dir, exist_ok=True)
    revision = max(int(os.path.getmtime(os.path.join(repo_dir, rel))) for rel in pkg_rel_paths)
    cmd = [
        "createrepo_c", "--no-database", "--checksum", "sha256", "--unique-md-filenames",
        "--general-compress-type", "gz", "--revision", str(revision), "--set-timestamp-to-revision",
        "--pkglist", listing, "-o", out_dir, ".",
    ]
    r = subprocess.run(cmd, cwd=repo_dir, capture_output=True, text=True)
    os.unlink(listing)
    if r.returncode != 0:
        raise RuntimeError("createrepo_c failed: " + (r.stderr or r.stdout).strip()[:300])
    repodata = os.path.join(out_dir, "repodata")
    gpg_sign(os.path.join(repodata, "repomd.xml"), os.path.join(repodata, "repomd.xml.asc"),
             "detach", epoch=revision)
    write_file(os.path.join(repodata, "repomd.xml.key"), read_bytes(PUBKEY_PEM))
    return repodata


def live_rpm_metadata(repo_rel):
    """The metadata files the live repomd.xml refers to (current generation only)."""
    repomd = os.path.join(LIVE, repo_rel, "repodata", "repomd.xml")
    if not os.path.exists(repomd):
        return None
    try:
        root = ET.parse(repomd).getroot()
    except ET.ParseError:
        return None
    names = ["repodata/repomd.xml", "repodata/repomd.xml.asc", "repodata/repomd.xml.key"]
    for data in root.findall("{*}data"):
        loc = data.find("{*}location")
        if loc is None:
            return None
        names.append(loc.get("href"))
    return [f"{repo_rel}/{name}" for name in names]


def verify_rpm(root, repo_rel):
    repo_dir = os.path.join(root, repo_rel)
    repodata = os.path.join(repo_dir, "repodata")
    gpg_verify(os.path.join(repodata, "repomd.xml.asc"), os.path.join(repodata, "repomd.xml"))
    if read_bytes(os.path.join(repodata, "repomd.xml.key")) != read_bytes(PUBKEY_PEM):
        raise RuntimeError("repomd.xml.key is not our signing key")
    primary_href = None
    for data in ET.parse(os.path.join(repodata, "repomd.xml")).getroot().findall("{*}data"):
        loc = data.find("{*}location").get("href")
        path = os.path.join(repo_dir, loc)
        if not os.path.exists(path):
            raise RuntimeError(f"repomd.xml lists {loc}, which is missing")
        if os.path.getsize(path) != int(data.find("{*}size").text):
            raise RuntimeError(f"{loc}: size does not match repomd.xml")
        if sha256_file(path) != data.find("{*}checksum").text:
            raise RuntimeError(f"{loc}: sha256 does not match repomd.xml")
        if data.get("type") == "primary":
            primary_href = loc
    if primary_href is None:
        raise RuntimeError("repomd.xml has no primary index")
    with gzip.open(os.path.join(repo_dir, primary_href)) as gz:
        primary = gz.read()
    count = 0
    for block in re.findall(rb"<package\b.*?</package>", primary, re.S):
        count += 1
        loc = re.search(rb'<location href="([^"]+)"', block).group(1).decode()
        checksum = re.search(rb'<checksum type="sha256"[^>]*>([0-9a-f]+)</checksum>', block).group(1).decode()
        size = int(re.search(rb'<size package="(\d+)"', block).group(1))
        if not loc.startswith("pool/sha256/"):
            raise RuntimeError(f"primary lists {loc}, which is not in the content-addressed pool")
        path = os.path.join(repo_dir, loc)
        if not os.path.exists(path):
            raise RuntimeError(f"primary lists {loc}, which is missing")
        if os.path.getsize(path) != size or sha256_file(path) != checksum:
            raise RuntimeError(f"{loc}: does not match primary.xml")
    if count == 0:
        raise RuntimeError("primary.xml lists no packages")


def build_rpm_repo(public_name, pkg_rel_paths, cached):
    """Build the RPM metadata for one repository in STAGING.

    createrepo_c is fast, so it always runs; the result then decides whether anything changed.
    An unchanged result reuses the live repodata (and its signature), so a repository nobody
    touched gets no new files.
    """
    work = os.path.join(STAGING, ".tmp", f"cr-{public_name.replace('/', '-')}")
    target = stage_path(f"{public_name}/repodata")
    shutil.rmtree(work, ignore_errors=True)
    try:
        repodata = write_rpm_metadata(public_name, pkg_rel_paths, work)
        files = sorted(os.listdir(repodata))
        fingerprint = hashlib.sha256(
            "\n".join(f"{n} {sha256_file(os.path.join(repodata, n))}" for n in files).encode()
        ).hexdigest()
        live = live_rpm_metadata(public_name) if cached.get("fingerprint") == fingerprint else None
        shutil.rmtree(target, ignore_errors=True)
        if live:
            try:
                for rel in live:
                    link_from_live(rel)
                verify_rpm(STAGING, public_name)
                return None, live
            except Exception as exc:
                log(f"{public_name}: live metadata not reused ({exc}); regenerating")
                shutil.rmtree(target, ignore_errors=True)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copytree(repodata, target)
        return fingerprint, [f"{public_name}/repodata/{n}" for n in files]
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------------------
# syncing one OBS repository into the staged tree


class RepoError(Exception):
    pass


def is_metadata_file(rel, kind):
    if kind == "rpm":
        return rel.startswith("repodata/")
    return DEB_META_RE.match(rel) is not None


_tmp_counter = 0
_tmp_lock = threading.Lock()


def tmp_path(tag):
    """A unique name inside STAGING/.tmp (never served: the tree is only swapped after .tmp
    has been removed)."""
    global _tmp_counter
    with _tmp_lock:
        _tmp_counter += 1
        n = _tmp_counter
    return os.path.join(STAGING, ".tmp", f"{tag}-{os.getpid()}-{n}")


def download_package(rel, cdn_url, api_url, headers, tmp_path, want):
    """Download one published package to tmp_path, verified against its published digest."""
    algo, digest = want
    quoted = urllib.parse.quote(rel, safe="/~:+")
    last = None
    for url, hdrs in ((f"{cdn_url}/{quoted}", {}), (f"{api_url}/{quoted}", headers)):
        for attempt in range(1, 4):
            try:
                with fetch(url, hdrs, timeout=300) as resp:
                    length = resp.headers.get("Content-Length")
                    expected = int(length) if length and length.isdigit() else None
                    with open(tmp_path, "wb") as fh:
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
                    if hash_file(algo, tmp_path) != digest:
                        raise RuntimeError(f"downloaded bytes do not match the published {algo}")
                    lm = resp.headers.get("Last-Modified")
                    if lm:
                        ts = parsedate_to_datetime(lm).timestamp()
                        os.utime(tmp_path, (ts, ts))
                    return
            except urllib.error.HTTPError as exc:
                last = f"HTTP {exc.code} from {url}"
                # 403/404: try the other source (CDN vs API) rather than retrying this one.
                if exc.code in (403, 404):
                    break
                # 429/5xx: the CDN answers these under load, so retry like fetch_bytes().
                if exc.code not in (401, 429, 500, 502, 503, 504):
                    raise RepoError(f"{rel}: {last}")
            except Exception as exc:
                last = f"{exc} from {url}"
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            if attempt < 3:
                time.sleep(2 ** attempt)
    raise RepoError(f"{rel}: not found on CDN or API ({last})")


def legacy_index(public_name):
    """Existing package files of a repository from before the content-addressed pool.

    Their bytes are the packages OBS published, so a file whose digest matches what upstream
    publishes is adopted into the pool instead of being downloaded again. Empty once the
    repository has been published in the pool layout. Keyed by "algo:digest" because OBS
    repositories publish either sha256 or sha512.
    """
    root = os.path.join(LIVE, public_name)
    out = {}
    if not os.path.isdir(root):
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ("pool", "repodata", "by-hash")]
        for name in filenames:
            if name.endswith((".deb", ".rpm")):
                full = os.path.join(dirpath, name)
                for algo in ("sha256", "sha512"):
                    out.setdefault(f"{algo}:{hash_file(algo, full)}", full)
    return out


def sync_repo(repo, api_base, cdn_base, headers, public_name, workers, cached, rpmsign):
    """Stage one OBS repository. Returns (files, cache entry); the entry is None if unchanged."""
    api_url = f"{api_base}/{repo}"
    cdn_url = f"{cdn_base}/{repo}"
    files = discover(api_url, headers, workers)
    kind = "rpm" if any(f.endswith("repodata/repomd.xml") for f in files) else "deb"
    published = published_checksums(cdn_url, api_url, headers, files, kind)
    if not published:
        # Without the published checksums there is no way to tell a rebuilt package from an
        # unchanged one; failing keeps the live copy rather than publishing stale bytes.
        raise RepoError(f"could not read the published {kind} metadata checksums")
    os.makedirs(stage_path(public_name), exist_ok=True)
    legacy = legacy_index(public_name) if not os.path.isdir(os.path.join(LIVE, public_name, "pool")) else {}

    def place(rel):
        """Put one published package into the staged pool; return its pool-relative path.

        The pool is keyed by the sha256 of the bytes we serve, so the same package always
        lands in the same place and a URL never changes its content. Upstream's digest is
        what decides whether a file we already have is still the current build.
        """
        want = published.get(rel)
        if want is None:
            raise RepoError(f"{rel}: no published checksum")
        key = f"{want[0]}:{want[1]}"
        base = os.path.basename(rel)

        if kind == "deb" and want[0] == "sha256":
            # DEBs are published byte for byte, so upstream's sha256 is the pool address.
            target = f"pool/sha256/{want[1][:2]}/{want[1]}/{base}"
            if os.path.exists(os.path.join(LIVE, public_name, target)):
                link_from_live(f"{public_name}/{target}")
                return target

        if kind == "rpm":
            # OBS's signature is replaced by ours, so sign first (cached by upstream digest),
            # then address the signed bytes.
            signed = rpmsign.get(key)
            if signed:
                target = f"pool/sha256/{signed[:2]}/{signed}/{base}"
                if os.path.exists(os.path.join(LIVE, public_name, target)):
                    link_from_live(f"{public_name}/{target}")
                    return target

        tmp = tmp_path("dl")
        src = legacy.get(key)
        if src:
            shutil.copyfile(src, tmp)
        else:
            download_package(rel, cdn_url, api_url, headers, tmp, want)
        os.chmod(tmp, 0o644)
        if kind == "rpm":
            rpm_addsign(tmp)
        digest = sha256_file(tmp)
        target = f"pool/sha256/{digest[:2]}/{digest}/{base}"
        final = stage_path(f"{public_name}/{target}")
        os.makedirs(os.path.dirname(final), exist_ok=True)
        os.replace(tmp, final)
        if kind == "rpm":
            rpmsign[key] = digest
        return target

    pkg_files = [f for f in files if not is_metadata_file(f, kind) and f.split("/", 1)[0] in KNOWN_DIRS]
    errors = []
    staged = []

    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        futures = {f: pool.submit(place, f) for f in pkg_files}
    for f, fut in futures.items():
        try:
            staged.append(fut.result())
        except Exception as exc:
            errors.append(f"{f}: {exc}")
    if errors:
        raise RepoError("; ".join(errors[:5]) + (f" (+{len(errors) - 5} more)" if len(errors) > 5 else ""))

    # The build_* helpers verify the reused live metadata themselves (to fall back to
    # regeneration); only freshly generated metadata still needs checking here.
    if kind == "deb":
        fingerprint, meta_files = build_deb_repo(public_name, cached)
        if fingerprint is not None:
            verify_deb(STAGING, public_name)
    else:
        fingerprint, meta_files = build_rpm_repo(public_name, staged, cached)
        if fingerprint is not None:
            verify_rpm(STAGING, public_name)

    current = [f"{public_name}/{rel}" for rel in staged] + meta_files
    entry = cached if fingerprint is None else {"fingerprint": fingerprint}
    log(f"{public_name}: {len(staged)} packages, metadata {'unchanged' if fingerprint is None else 'updated'}")
    return current, entry


# ---------------------------------------------------------------------------------------
# Alpine: uploaded by CI and signed with the abuild key; the host verifies, never signs


def apk_members(blob):
    """Split an APK/APKINDEX into its gzip members: [(compressed, uncompressed)]."""
    out = []
    rest = blob
    while rest:
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        data = d.decompress(rest)
        consumed = len(rest) - len(d.unused_data)
        out.append((rest[:consumed], data))
        rest = d.unused_data
    return out


def tar_member(data, name=None):
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        return tf.extractfile(name or tf.getnames()[0]).read()


def openssl_verify(signature, data):
    """Verify an abuild RSA/SHA1 signature (the only algorithm abuild-sign emits)."""
    with tempfile.TemporaryDirectory() as td:
        sp = os.path.join(td, "sig")
        dp = os.path.join(td, "data")
        write_file(sp, signature)
        write_file(dp, data)
        r = subprocess.run(
            ["openssl", "dgst", "-sha1", "-verify", ALPINE_PUBKEY, "-signature", sp, dp], capture_output=True
        )
        return r.returncode == 0


def parse_apkindex(text):
    entries = []
    for block in text.split("\n\n"):
        if not re.search(r"^P:", block, re.M):
            continue
        entry = {}
        for line in block.splitlines():
            key, sep, value = line.partition(":")
            if sep and len(key) == 1:
                entry[key] = value
        entries.append(entry)
    return entries


def verify_apk_file(path, entry):
    name = os.path.basename(path)
    if entry.get("P", "") + "-" + entry.get("V", "") + ".apk" != name:
        raise RuntimeError(f"{name}: name does not match APKINDEX P/V")
    blob = read_bytes(path)
    if len(blob) != int(entry["S"]):
        raise RuntimeError(f"{name}: size {len(blob)} != {entry['S']} in APKINDEX")
    members = apk_members(blob)
    if len(members) < 3:
        raise RuntimeError(f"{name}: expected signature, control and data members")
    # The package signature covers the compressed control member; apk's C checksum does too,
    # as "Q1" (sha1) + base64(sha1 of those bytes).
    if not openssl_verify(tar_member(members[0][1]), members[1][0]):
        raise RuntimeError(f"{name}: package signature does not verify with the abuild key")
    checksum = "Q1" + base64.b64encode(hashlib.sha1(members[1][0]).digest()).decode()
    if checksum != entry.get("C"):
        raise RuntimeError(f"{name}: control checksum does not match APKINDEX C")
    info = tar_member(members[1][1], ".PKGINFO").decode(errors="replace")
    m = re.search(r"^datahash = ([0-9a-f]+)", info, re.M)
    if m and m.group(1) != hashlib.sha256(members[2][0]).hexdigest():
        raise RuntimeError(f"{name}: datahash does not match the data member")


def verify_apkindex(path):
    """Verify APKINDEX.tar.gz and return its entries."""
    blob = read_bytes(path)
    members = apk_members(blob)
    if len(members) != 2:
        raise RuntimeError("APKINDEX.tar.gz is not a signed two-member archive")
    # The signature covers everything after the signature member: the raw gzip bytes.
    if not openssl_verify(tar_member(members[0][1]), blob[len(members[0][0]):]):
        raise RuntimeError("APKINDEX.tar.gz: signature does not verify with the abuild key")
    return parse_apkindex(tar_member(members[1][1], "APKINDEX").decode())


def verify_alpine_arch(root, release, arch):
    arch_dir = os.path.join(root, "alpine", release, arch)
    entries = verify_apkindex(os.path.join(arch_dir, "APKINDEX.tar.gz"))
    if not entries:
        raise RuntimeError(f"alpine/{release}/{arch}: APKINDEX lists no packages")
    for entry in entries:
        path = os.path.join(arch_dir, f"{entry['P']}-{entry['V']}.apk")
        if not os.path.exists(path):
            raise RuntimeError(f"alpine/{release}/{arch}: APKINDEX lists {os.path.basename(path)}, which is missing")
        verify_apk_file(path, entry)
    return entries


def validate_alpine_upload(work_dir):
    """Check an uploaded APK repository; return (entries, {file name: source path})."""
    index = os.path.join(work_dir, "APKINDEX.tar.gz")
    if not os.path.exists(index):
        raise RuntimeError("upload has no APKINDEX.tar.gz")
    entries = verify_apkindex(index)
    if not entries:
        raise RuntimeError("uploaded APKINDEX lists no packages")
    uploaded_key = os.path.join(work_dir, "volucer.rsa.pub")
    if os.path.exists(uploaded_key) and read_bytes(uploaded_key).strip() != read_bytes(ALPINE_PUBKEY).strip():
        raise RuntimeError("uploaded volucer.rsa.pub is not the repository's abuild key")
    wanted = {"APKINDEX.tar.gz": index}
    for entry in entries:
        name = f"{entry['P']}-{entry['V']}.apk"
        path = os.path.join(work_dir, name)
        if not os.path.exists(path):
            raise RuntimeError(f"APKINDEX lists {name}, which was not uploaded")
        verify_apk_file(path, entry)
        wanted[name] = path
    extra = sorted(set(os.listdir(work_dir)) - set(wanted) - {"volucer.rsa.pub"})
    if extra:
        log(f"ignoring files APKINDEX does not list: {' '.join(extra[:5])}")
    return entries, wanted


def publish_alpine(release, arch):
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)*", release):
        die(f"bad Alpine release {release!r}")
    if arch not in ("x86_64", "aarch64"):
        die(f"bad arch {arch!r}")
    uploaded_dir = os.path.join(INCOMING, "alpine", release, arch)
    if not os.path.isdir(uploaded_dir):
        die(f"{uploaded_dir}: nothing uploaded")
    with PublishLock():
        # Take the upload out of INCOMING first: a concurrent rsync of the next build then
        # creates a fresh directory instead of writing into the one being published.
        os.makedirs(CACHE, exist_ok=True)
        work_dir = tempfile.mkdtemp(dir=CACHE, prefix=f"alpine-{release}-{arch}-")
        os.rmdir(work_dir)
        os.rename(uploaded_dir, work_dir)
        try:
            entries, wanted = validate_alpine_upload(work_dir)
        except Exception:
            os.rename(work_dir, uploaded_dir)
            raise
        try:
            state = load_state()
            prepare_staging()
            cur = set()
            carry_static(cur)
            prefix = f"alpine/{release}/{arch}/"
            carry_live(state, cur, skip=(prefix,))
            for name, src in sorted(wanted.items()):
                rel = prefix + name
                old = os.path.join(LIVE, rel)
                if os.path.exists(old) and old_matches(old, src):
                    link_from_live(rel)
                else:
                    if os.path.exists(old) and name.endswith(".apk"):
                        log(f"alpine/{release}/{arch}: WARNING: {name} changed bytes under the same"
                            " name; bump pkgrel, apk clients keep the file they already downloaded")
                    tmp = os.path.join(STAGING, ".tmp", f"apk-{name}")
                    shutil.copyfile(src, tmp)
                    os.chmod(tmp, 0o644)
                    os.utime(tmp, (int(os.path.getmtime(src)), int(os.path.getmtime(src))))
                    os.makedirs(os.path.dirname(stage_path(rel)), exist_ok=True)
                    os.replace(tmp, stage_path(rel))
                cur.add(rel)
            verify_alpine_arch(STAGING, release, arch)
            finish_publish(cur, state)
            log(f"alpine/{release}/{arch}: {len(entries)} packages published")
        except BaseException:
            # Keep the upload: putting it back means nothing has to be transferred again, and
            # the next attempt (or a manual run) can publish it without a rebuild.
            if not os.path.exists(uploaded_dir):
                os.makedirs(os.path.dirname(uploaded_dir), exist_ok=True)
                os.rename(work_dir, uploaded_dir)
            discard_staging()
            raise
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)


def old_matches(old, src):
    """True when an already-published file has the same bytes as the uploaded one."""
    if os.path.getsize(old) != os.path.getsize(src):
        return False
    return sha256_file(old) == sha256_file(src)


# ---------------------------------------------------------------------------------------
# what every tree carries, the retention rule and the swap itself


def put_static(rel, data):
    """Stage a file every tree carries, hardlinking the live copy when it already has the same
    bytes: a fresh inode would make finish_publish see a change and swap an unchanged tree."""
    live = os.path.join(LIVE, rel)
    if os.path.exists(live) and read_bytes(live) == data:
        link_from_live(rel)
    else:
        write_file(stage_path(rel), data)


def write_alpine_pubkey(cur):
    put_static("alpine/alpine-keys/volucer.rsa.pub", read_bytes(ALPINE_PUBKEY))
    cur.add("alpine/alpine-keys/volucer.rsa.pub")


def carry_static(cur):
    """Files every tree carries: the landing page and the two public keys."""
    if os.path.exists(os.path.join(LIVE, "index.html")):
        link_from_live("index.html")
        cur.add("index.html")
    else:
        log("WARNING: the live tree has no index.html")
    put_static("volucer.asc", read_bytes(PUBKEY_PEM))
    cur.add("volucer.asc")
    write_alpine_pubkey(cur)


def carry_live(state, cur, skip=()):
    """Carry the live copy of every current-generation file outside the skipped prefixes."""
    for rel in state["current"]:
        if any(rel.startswith(prefix) for prefix in skip):
            continue
        try:
            link_from_live(rel)
            cur.add(rel)
        except FileNotFoundError:
            pass


def relink_live_subtree(prefix, cur, state):
    """Make the staged tree contain exactly the live current generation under prefix.

    Used for a repository that failed: whatever the attempt downloaded is discarded and the
    live copy is carried over as it is.
    """
    shutil.rmtree(stage_path(prefix), ignore_errors=True)
    for rel in state["current"]:
        if rel.startswith(prefix + "/"):
            try:
                link_from_live(rel)
                cur.add(rel)
            except FileNotFoundError:
                pass


def tree_identity(root):
    """Map relative path -> (device, inode) for every file under root."""
    out = {}
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            st = os.lstat(full)
            out[os.path.relpath(full, root).replace(os.sep, "/")] = (st.st_dev, st.st_ino)
    return out


def fix_ownership(root):
    """Make new files and directories of the staged tree nginx-owned.

    Everything the publish runs as is root, but the tree nginx serves belongs to www-data.
    Files hardlinked from the live tree keep their owner (touching them would change the live
    inode too), so only entries that exist solely in the staging tree are changed: those are
    exactly the files with a single link and all directories.
    """
    try:
        import pwd

        uid = pwd.getpwnam("www-data").pw_uid
        gid = pwd.getpwnam("www-data").pw_gid
    except (ImportError, KeyError):
        return
    os.chown(root, uid, gid)
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in [""] + filenames:
            path = os.path.join(dirpath, name) if name else dirpath
            if not name or os.lstat(path).st_nlink == 1:
                os.chown(path, uid, gid)


def finish_publish(cur, state):
    """Add the previous generation, then swap the trees and record the new generation.

    The new tree holds the files this publish's metadata references (cur) plus those the
    previous publish's metadata referenced (state["current"]), so a client that resolved
    metadata just before the swap can still download every file it listed. The tree from one
    publish before that is dropped here.

    Whether anything changed is decided by inode, not by name: metadata keeps its path but
    gets a new inode when its content changes, and unchanged files are hardlinks with the
    live inode. Skipping the swap keeps mtimes (and so conditional requests) untouched.
    """
    for rel in state["current"]:
        if rel not in cur:
            try:
                link_from_live(rel)
            except FileNotFoundError:
                continue
    desired = cur | set(state["current"])
    if tree_identity(STAGING) == tree_identity(LIVE):
        discard_staging()
        log("nothing changed; live tree left untouched")
        return
    shutil.rmtree(os.path.join(STAGING, ".tmp"))
    fix_ownership(STAGING)
    new_state = {"generation": state["generation"] + 1, "current": sorted(cur)}
    root = os.stat(STAGING)
    write_json(STATE_PENDING, {"live_root": [root.st_dev, root.st_ino], "state": new_state})
    exchange_live_and_staging()
    # Record the new generation, then drop the old tree. A crash in between leaves
    # state.pending for load_state to recover from.
    write_json(STATE_FILE, new_state)
    os.unlink(STATE_PENDING)
    shutil.rmtree(STAGING, ignore_errors=True)
    log(f"published generation {new_state['generation']}: {len(cur)} files (+ {len(desired) - len(cur)} previous)")


def publish_obs(args):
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

    os.makedirs(CACHE, exist_ok=True)
    started = time.time()
    with PublishLock():
        state = load_state()
        repos_cache = read_json(REPOS_FILE, {})
        rpmsign = read_json(RPMSIGN_FILE, {})
        prepare_staging()
        cur = set()
        carry_static(cur)
        selected = {REPO_MAP.get(r, r) for r in repos}
        # Everything not rebuilt in this run (Alpine, repositories outside --repo) is carried
        # over from the live tree unchanged.
        carry_live(state, cur, skip=tuple(p + "/" for p in selected))

        all_errors = []

        def run(repo):
            public_name = REPO_MAP.get(repo, repo)
            try:
                files, entry = sync_repo(
                    repo, api_base, cdn_base, headers, public_name, args.workers,
                    repos_cache.get(public_name, {}), rpmsign,
                )
                return public_name, files, entry, None
            except Exception as exc:
                return public_name, None, None, str(exc)

        with concurrent.futures.ThreadPoolExecutor(args.repo_workers) as pool:
            for public_name, files, entry, error in pool.map(run, repos):
                if error:
                    all_errors.append(f"{public_name}: {error}")
                    log(f"{public_name}: FAILED: {error}")
                    # A failed repository stays exactly as it is live.
                    relink_live_subtree(public_name, cur, state)
                    continue
                cur.update(files)
                if entry is not None:
                    repos_cache[public_name] = entry

        write_json(RPMSIGN_FILE, rpmsign)
        write_json(REPOS_FILE, repos_cache)
        finish_publish(cur, state)
        log(f"publish finished in {time.time() - started:.0f}s, {len(all_errors)} errors")
        for err in all_errors[:50]:
            log(f"  {err}")
        return 1 if all_errors else 0


def check_live():
    errors = []
    for family in ("ubuntu", "debian", "fedora", "opensuse", "sles", "el"):
        base = os.path.join(LIVE, family)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in ("pool", "repodata", "by-hash", "src", "repocache")]
            rel = os.path.relpath(dirpath, LIVE).replace(os.sep, "/")
            if "repodata" in os.listdir(dirpath):
                verify, name = verify_rpm, f"{rel} (rpm)"
            elif "Release" in filenames:
                verify, name = verify_deb, f"{rel} (deb)"
            else:
                continue
            try:
                verify(LIVE, rel)
                log(f"{name}: ok")
            except Exception as exc:
                errors.append(f"{name}: {exc}")
    alpine = os.path.join(LIVE, "alpine")
    if os.path.isdir(alpine):
        for release in sorted(os.listdir(alpine)):
            if release == "alpine-keys":
                continue
            for arch in sorted(os.listdir(os.path.join(alpine, release))):
                try:
                    entries = verify_alpine_arch(LIVE, release, arch)
                    log(f"alpine/{release}/{arch}: ok ({len(entries)} packages)")
                except Exception as exc:
                    errors.append(f"alpine/{release}/{arch}: {exc}")
    for err in errors:
        log(f"FAIL {err}")
    return 1 if errors else 0


def main():
    global KEY_CREATED_EPOCH

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    p_sync = sub.add_parser("sync", help="mirror the published home:sailantis OBS repositories")
    p_sync.add_argument("--project", default=DEFAULT_PROJECT)
    p_sync.add_argument("--auth-file", default=AUTH_FILE)
    p_sync.add_argument("--repo", action="append", help="sync only this OBS repository (repeatable)")
    p_sync.add_argument("--workers", type=int, default=4, help="parallel file operations per repository")
    p_sync.add_argument("--repo-workers", type=int, default=3, help="repositories synced in parallel")
    p_sync.add_argument("--dry-run", action="store_true", help="list what would be synced and exit")

    p_alpine = sub.add_parser("alpine", help="publish an APK repository uploaded to the incoming dir")
    p_alpine.add_argument("release")
    p_alpine.add_argument("arch")

    sub.add_parser("check", help="verify the live tree")

    args = ap.parse_args()
    os.umask(0o022)

    if args.command == "check":
        return check_live()

    KEY_CREATED_EPOCH = key_created()

    if args.command == "sync":
        return publish_obs(args)
    publish_alpine(args.release, args.arch)
    return 0


KEY_CREATED_EPOCH = None

if __name__ == "__main__":
    sys.exit(main())
