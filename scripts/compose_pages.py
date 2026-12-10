"""Compose a Pages site from one tested artifact and the other live channel."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
import urllib.error
import urllib.request
from uuid import uuid4

SITE = "https://kozttah.github.io/ControlLab_Web/"
MANIFEST = "release-manifest.json"
CHANNELS = "pages-channels.json"
NAMES = {"stable": "", "preview": "preview/"}
LIMIT = 256 * 1024 * 1024
INDEX_LIMIT = 2 * 1024 * 1024
REQUIRED = {"index.html", "app/main.js", "service_worker.js", "worker/pyodide_worker.js"}


def sha256(body):
    return hashlib.sha256(body).hexdigest()


def clean_path(name):
    if not isinstance(name, str):
        return False
    parts = name.split("/")
    return parts[0] not in {"preview", CHANNELS, MANIFEST} and all(
        re.fullmatch(r"[A-Za-z0-9_@+-][A-Za-z0-9_.@+-]*", p) for p in parts
    )


def inventory(body):
    m = json.loads(body)
    if m.get("schema_version") != 1 or not isinstance(m.get("assets"), list):
        raise ValueError("Unsupported Pages manifest")
    entries = {}
    for asset in m["assets"]:
        name, size, digest = asset["path"], asset["size"], asset["sha256"]
        if (
            not clean_path(name)
            or name in entries
            or type(size) is not int
            or not 0 <= size <= LIMIT
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
        ):
            raise ValueError(f"Invalid Pages asset: {name!r}")
        entries[name] = (size, digest)
    if (
        len(entries) > 2000
        or not REQUIRED <= entries.keys()
        or sum(item[0] for item in entries.values()) > LIMIT
    ):
        raise ValueError("Missing required assets or excessive release size")
    return entries


def read_asset(path, size, digest):
    with path.open("rb") as f:
        body = f.read(size + 1)
    if len(body) != size or sha256(body) != digest:
        raise ValueError(f"Pages asset failed integrity verification: {path.name}")
    return body


def copy_tested(source, destination):
    paths = list(source.rglob("*"))
    if any(p.is_symlink() or not (p.is_dir() or p.is_file()) for p in paths):
        raise ValueError("Tested artifact must contain only regular files")
    if source.is_symlink() or (source / MANIFEST).stat().st_size > INDEX_LIMIT:
        raise ValueError("Invalid manifest path/size")
    manifest = (source / MANIFEST).read_bytes()
    files = inventory(manifest)
    if {p.relative_to(source).as_posix() for p in paths if p.is_file()} != files.keys() | {
        MANIFEST
    }:
        raise ValueError("Artifact inventory differs from manifest")
    destination.mkdir(parents=True, exist_ok=True)
    for name, (size, digest) in files.items():
        output = destination / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(read_asset(source / name, size, digest))
    (destination / MANIFEST).write_bytes(manifest)
    return sha256(manifest)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def live_fetch(path, max_size, nonce):
    opener = urllib.request.build_opener(NoRedirect())
    req = urllib.request.Request(
        SITE + path + "?pages_snapshot=" + nonce,
        headers={"Cache-Control": "no-cache", "Accept-Encoding": "identity"},
    )
    with opener.open(req, timeout=35) as response:
        data = response.read(max_size + 1)
    if len(data) > max_size:
        raise ValueError(f"Excessive response: {path}")
    return data


def optional_fetch(fetch, name, max_size, nonce):
    try:
        return fetch(name, max_size, nonce)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def live_status(fetch, nonce):
    body = optional_fetch(fetch, CHANNELS, INDEX_LIMIT, nonce)
    if body is None:
        return {}
    data = json.loads(body)
    if (
        data.get("schema_version") != 1
        or not isinstance(data.get("channels"), dict)
        or "stable" not in data["channels"]
        or not set(data["channels"]) <= NAMES.keys()
    ):
        raise ValueError("Invalid live channel index")
    for info in data["channels"].values():
        if not re.fullmatch(r"[0-9a-f]{64}", info["manifest_sha256"]) or not re.fullmatch(
            r"[0-9a-f]{40}", info["commit"]
        ):
            raise ValueError("Invalid live channel identity")
    return data["channels"]


def copy_live(channel, destination, status, fetch, nonce):
    prefix = NAMES[channel]
    manifest = fetch(prefix + MANIFEST, INDEX_LIMIT, nonce)
    if sha256(manifest) != status["manifest_sha256"]:
        raise ValueError(f"Live {channel} manifest differs from its channel index")
    files = inventory(manifest)
    destination.mkdir(parents=True, exist_ok=True)

    def download(entry):
        name, (size, digest) = entry
        body = fetch(prefix + name, size, nonce)
        if len(body) != size or sha256(body) != digest:
            raise ValueError(f"Live {channel} asset failed integrity verification: {name}")
        file = destination / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(body)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(download, files.items()))
    (destination / MANIFEST).write_bytes(manifest)


def compose(channel, commit, source, output, fetch=live_fetch):
    if channel not in NAMES or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid channel or commit")
    if output.exists():
        raise ValueError("Use a new, empty publication path")
    nonce = uuid4().hex
    old = live_status(fetch, nonce)
    if channel == "preview" and "stable" not in old:
        raise ValueError("Bootstrap the stable deployment before preview")
    if (
        channel == "stable"
        and "preview" not in old
        and optional_fetch(fetch, "preview/" + MANIFEST, INDEX_LIMIT, nonce) is not None
    ):
        raise ValueError("Cannot replace an existing untracked preview")
    other = "preview" if channel == "stable" else "stable"
    try:
        digest = copy_tested(source, output / NAMES[channel])
        if other in old:
            copy_live(other, output / NAMES[other], old[other], fetch, nonce)
        result = {channel: {"commit": commit, "manifest_sha256": digest}}
        if other in old:
            result[other] = old[other]
        (output / CHANNELS).write_text(
            json.dumps({"schema_version": 1, "channels": result}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except BaseException:
        if output.exists():
            shutil.rmtree(output)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", choices=tuple(NAMES), required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    compose(args.channel, args.sha, args.source, args.output)
