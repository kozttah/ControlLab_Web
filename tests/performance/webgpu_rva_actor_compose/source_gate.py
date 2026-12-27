"""Exact prospective manifest and historical reverse-delta verifier (F9 only)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RVT = "tests/performance/webgpu_rvi_selective_train/scan_split_a2"
PH = "tests/performance/webgpu_rvt_physical"
RVA = "tests/performance/webgpu_rva_actor"
PREFLIGHT = "tests/performance/webgpu_rvi_selective_train/scan_split_preflight"
OLD = "tests/performance/webgpu_rvi_worker"
BASE = {
    "web/worker/optimal_webgpu_rvi_selective_train.ts": (
        "2bb03989fe17b28200fbfc9ed16edb8f919c82cbdaf29ce888343562e5606a99",
        "95f40a290cea32495bebc4f0c8de44787c7b1ec5",
    ),
    "web/worker/optimal_webgpu_rvi_selective_train_session.ts": (
        "c800ed81199b0549b8b6cc19afc730e91271d4489f9a841cd5c07f7180332c17",
        "5746bbd2ee69c0af3b5b663b8d420109c61c3e97",
    ),
    "web/worker/optimal_webgpu_actor_r.ts": (
        "3148e95ae9514184a69e2e0c52178ddc3c9322b0e2307ae29fcb9a66160bf89d",
        "02a09d1452acbedb47fa28734c59582ab48e286a",
    ),
    "tests/unit/f7/webgpu_rvi_physical_session.test.ts": (
        "bfa9f9a9fac38e21081044e1e8388dc8ee2b89ee5e4670510c6d9255e08b3455",
        "4f1a3ceae173532b1a64b5fb502dc62d700f4477",
    ),
}
# Prospective A3 test-only portability seams. Historic accepted manifests
# remain exact in their original commits; reconstruct these fixtures too.
BASE.update(
    {
        "tests/unit/f1/test_optimal_webgpu_rva_session.py": (
            "fdb3ed19a07369633e67c26ec05292f900170b74936568cfb1fc571ab35ee37e",
            "8303d69022c1c7fb8de75cdf871a4938047fb3a7",
        ),
        "tests/unit/f1/test_optimal_webgpu_rva_compose_session.py": (
            "1035a6239dfdaae52ffb29e77b9975e261ec04fec42175a9e76de05a9b5ec979",
            "0a7827fc2db1c3f293e2e5ef122ad0c3fa4a505c",
        ),
        "tests/unit/f6/test_webgpu_rva_reference.py": (
            "11e25fe0eb179a65c637571055d8989d29078b4224ed01fe955a01e39410cde0",
            "7b720816887007e0569ce1a2c4cd0dbc168daac8",
        ),
        "tests/unit/f6/test_webgpu_rvi_selective_train_reference.py": (
            "4573d1b1e05f1f6e6c603fc5c46a7fdfb95a8ea2051b39f1eeb46b7997500284",
            "d7a0e1bde0f21281dea94bf20537f66d35f1fed0",
        ),
        "tests/unit/f6/test_webgpu_rvt_physical_reference.py": (
            "e4f710cd8fe2cfb4665c0ec92eb22155bc720ea93a5d6d466edc7b1c300d8f36",
            "204112c716d9533178176ad0c390d272a346f81c",
        ),
    }
)
OLD_MANIFESTS = {
    RVT: "bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6",
    PREFLIGHT: "4135172dbb6a4e1b1ae26b2a25d9f0a7181ac94c4587a0f33ef7bae17457e34e",
    RVA: "a7852a5efaf3a90822e74b23ed4f13f1fdb4e6321c0aee4c273ad5d6c4d8390b",
    PH: "0536a4345ad9ebc1923cc589a315f184ac06e6297f83b06e62ce9e1e9f1379d0",
}


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def blob(b):
    return hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest()


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root).strip().decode("ascii")


def hex64(v):
    return isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) is not None


def manifest(path):
    rows = {}
    for line in path.read_text().splitlines():
        expected, name = line.split("  ", 1)
        p = Path(name)
        need(
            hex64(expected)
            and name not in rows
            and p.as_posix() == name
            and not p.is_absolute()
            and ".." not in p.parts,
            "manifest_row",
        )
        rows[name] = expected
    return rows


def reverse_exact(candidate, entry, old):
    """Only this exact candidate and exact reviewed byte offsets may reverse."""
    need(
        set(entry) == {"old_sha256", "old_blob", "new_sha256", "new_blob", "blocks"},
        "delta_schema",
    )
    need((entry["old_sha256"], entry["old_blob"]) == old, "base_pin")
    need(
        sha(candidate) == entry["new_sha256"] and blob(candidate) == entry["new_blob"],
        "candidate_pin",
    )
    need(
        isinstance(entry["blocks"], list) and 0 < len(entry["blocks"]) <= 64,
        "delta_roster",
    )
    out, prior = bytearray(), 0
    for item in entry["blocks"]:
        need(set(item) == {"offset", "new", "old"}, "block_schema")
        off = item["offset"]
        new = base64.b64decode(item["new"], validate=True)
        oldb = base64.b64decode(item["old"], validate=True)
        need(
            type(off) is int
            and prior <= off
            and (len(new) > 0 or len(oldb) > 0)
            and new != oldb
            and off + len(new) <= len(candidate)
            and candidate[off : off + len(new)] == new,
            "block_exact",
        )
        out.extend(candidate[prior:off])
        out.extend(oldb)
        prior = off + len(new)
    out.extend(candidate[prior:])
    result = bytes(out)
    need((sha(result), blob(result)) == old, "exact_historical_reconstruction")
    return result


def verify(root=ROOT, *, environment=True):
    work = root / "tests/performance/webgpu_rva_actor_compose"
    m = work / "SOURCE_SHA256.txt"
    pin = sha(m.read_bytes())
    if environment:
        need(pin == os.environ["RVA_COMPOSE_SOURCE_MANIFEST"], "source_manifest_pin")
        need(
            git(root, "rev-parse", "HEAD") == os.environ["CANDIDATE_SHA"]
            and git(root, "rev-parse", "HEAD^{tree}") == os.environ["CANDIDATE_TREE"]
            and git(root, "status", "--porcelain", "--untracked-files=no") == "",
            "source_tree_pin",
        )
    rows = manifest(m)
    for name, want in rows.items():
        p = root / name
        need(
            p.is_file() and not p.is_symlink() and sha(p.read_bytes()) == want,
            "current_manifest_path",
        )
    sidecar = work / "SEAM_DELTA.json"
    sidecar_name = str(sidecar.relative_to(root))
    need(rows.get(sidecar_name) == sha(sidecar.read_bytes()), "delta_manifest_pin")
    delta = json.loads(sidecar.read_bytes())
    need(
        set(delta) == {"files", "session_bundle_sha256", "schema"}
        and delta["schema"] == "rva-compose-reverse/1"
        and hex64(delta["session_bundle_sha256"])
        and set(delta["files"]) == set(BASE),
        "delta_paths",
    )
    restored = {}
    for name, old in BASE.items():
        value = (root / name).read_bytes()
        need(rows.get(name) == sha(value), "seam_in_current_manifest")
        original = reverse_exact(value, delta["files"][name], old)
        # Verify actual historical Git blob, not a new expected baseline.
        if environment:
            git_bytes = subprocess.check_output(["git", "cat-file", "blob", old[1]], cwd=root)
            need(original == git_bytes, "historical_git_bytes")
        restored[name] = sha(original)

    for directory, expected in OLD_MANIFESTS.items():
        name = directory + "/SOURCE_SHA256.txt"
        historical = root / name
        need(
            sha(historical.read_bytes()) == expected and rows.get(name) == expected,
            "original_manifest_intact",
        )
        for path, historical_hash in manifest(historical).items():
            actual = (root / path).read_bytes()
            need(rows.get(path) == sha(actual), "all_historical_paths_in_new_manifest")
            need(
                restored.get(path, sha(actual)) == historical_hash,
                "historical_path_exact_or_reverse",
            )
    return {
        "manifest": pin,
        "reverse": restored,
        "bundle": delta["session_bundle_sha256"],
        "paths": len(rows),
        "source": {
            "commit": os.environ.get("CANDIDATE_SHA"),
            "tree": os.environ.get("CANDIDATE_TREE"),
            "source_manifest": pin,
        },
    }


def historical_sha(root, verification, p):
    path = str(p.relative_to(root))
    return verification["reverse"].get(path, sha(p.read_bytes()))


def replace_exact(s, before, after):
    need(s.count(before) == 1, "derivative_anchor")
    return s.replace(before, after, 1)
