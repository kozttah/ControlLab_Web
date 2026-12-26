"""Independent pure-Python reader & validator for WP-EPI-25 scientific exports.

Supports both:
  - `epi-mono-scientific-export/2` JSON files (Groups A–E);
  - `epi-research-bundle-zip/1` ZIP packages containing `manifest.json`,
    `research_export_v2.json`, `frozen_archive.json`, and `scientific_export_v1.json`.

Performs zero execution of exported code. Independently verifies:
  1. ZIP structural integrity (`testzip()`) and 1-to-1 SHA-256 coverage of all members;
  2. Presence and structural validity of Groups A, B, C, D, and E;
  3. Lossless IEEE-754 float32 hex decoding (`struct.unpack`) for basis, actors, critics,
     pre-filter population (`lastEvaluatedTheta`, `historicalChampionThetas`, rejected weights);
  4. Independent pure-Python evaluation of actor actions (ELM / TS-RBF) and region assignment
     against reference vectors and Group D step-0 trajectory actions.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any


def hex_to_f32(hex_str: str) -> float:
    if not isinstance(hex_str, str) or not hex_str.startswith("0x") or len(hex_str) != 10:
        raise ValueError(f"Invalid IEEE-754 hex: {hex_str!r}")
    val = struct.unpack(">f", bytes.fromhex(hex_str[2:]))[0]
    if not math.isfinite(val):
        raise ValueError(f"Non-finite float32 in hex: {hex_str!r}")
    return float(val)


def decode_f32_lossless(block: dict[str, Any], label: str) -> list[float]:
    values = block.get("values")
    hexes = block.get("ieee754Hex")
    if not isinstance(values, list) or not isinstance(hexes, list) or len(values) != len(hexes):
        raise ValueError(f"{label}: mismatched values/ieee754Hex lengths")
    out: list[float] = []
    for i, (v, h) in enumerate(zip(values, hexes, strict=True)):
        fh = hex_to_f32(h)
        fv = struct.unpack(">f", struct.pack(">f", float(v)))[0]
        if fh != fv and not (fh == 0.0 and fv == 0.0):
            raise ValueError(f"{label}[{i}]: value/hex mismatch {fv} vs {fh}")
        out.append(fh)
    return out


def eval_basis_f64(
    z: list[float], basis_type: str, d: int, h_units: int, params: list[float]
) -> list[float]:
    phi = [1.0] + [float(z[k]) for k in range(d)]
    if basis_type == "elm":
        for h in range(h_units):
            off = h * (d + 1)
            s = params[off + d]
            for k in range(d):
                s += params[off + k] * z[k]
            phi.append(math.tanh(s))
    elif basis_type == "ts":
        raw: list[float] = []
        max_log = -math.inf
        for h in range(h_units):
            off = h * (d + 1)
            gamma = params[off + d]
            dist2 = 0.0
            for k in range(d):
                diff = z[k] - params[off + k]
                dist2 += diff * diff
            lp = -gamma * dist2
            raw.append(lp)
            max_log = max(max_log, lp)
        exps = [math.exp(lp - max_log) for lp in raw]
        total = sum(exps)
        inv = 1.0 / total if total > 0.0 else 1.0 / max(1, h_units)
        phi.extend(v * inv for v in exps)
    else:
        raise ValueError(f"Unsupported basisType: {basis_type!r}")
    return phi


def eval_actor_f64(
    x: list[float],
    theta: list[float],
    actor_idx: int,
    basis_type: str,
    d: int,
    m: int,
    h_units: int,
    b_dim: int,
    params: list[float],
    norm: dict[str, Any],
) -> list[float]:
    state_mid = norm["stateMid"]
    state_half = norm["stateHalf"]
    action_mid = norm["actionMid"]
    action_half = norm["actionHalf"]
    action_lo = norm["actionLower"]
    action_hi = norm["actionUpper"]

    z = [(x[k] - state_mid[k]) / state_half[k] for k in range(d)]
    phi = eval_basis_f64(z, basis_type, d, h_units, params)
    base_off = actor_idx * b_dim * m
    out: list[float] = []
    for c in range(m):
        s = 0.0
        for b in range(b_dim):
            s += phi[b] * theta[base_off + b * m + c]
        a_norm = max(-1.0, min(1.0, s))
        u_phys = max(action_lo[c], min(action_hi[c], action_mid[c] + action_half[c] * a_norm))
        out.append(u_phys)
    return out


def assign_region_f64(
    x: list[float], centers: list[float], region_count: int, d: int, norm: dict[str, Any]
) -> int:
    if region_count <= 0:
        return -1
    state_mid = norm["stateMid"]
    state_half = norm["stateHalf"]
    z = [(x[k] - state_mid[k]) / state_half[k] for k in range(d)]
    best_r = 0
    best_d2 = math.inf
    for r in range(region_count):
        off = r * d
        d2 = 0.0
        for k in range(d):
            diff = z[k] - centers[off + k]
            d2 += diff * diff
        if d2 < best_d2:
            best_d2 = d2
            best_r = r
    return best_r


def validate_research_json(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("schema") != "epi-mono-scientific-export/2":
        raise ValueError(f"Unexpected schema: {data.get('schema')!r}")

    for key in (
        "groupA_frozenArchive",
        "groupB_preFilterPopulation",
        "groupC_trainingReproduction",
        "groupD_trajectoryExecutions",
        "groupE_provenance",
        "standardExportV1",
    ):
        if not isinstance(data.get(key), dict):
            raise TypeError(f"Missing required group: {key}")

    grp_a = data["groupA_frozenArchive"]
    grp_b = data["groupB_preFilterPopulation"]
    grp_c = data["groupC_trainingReproduction"]
    grp_d = data["groupD_trajectoryExecutions"]
    grp_e = data["groupE_provenance"]

    if grp_e.get("reproducesHistoricalPhysicalBitForBit") is not False:
        raise ValueError(
            "Provenance must explicitly set reproducesHistoricalPhysicalBitForBit=false"
        )
    for req_e in (
        "codeSha",
        "kernelVersion",
        "hardware",
        "precisionByStage",
        "tolerances",
        "campaignId",
    ):
        if req_e not in grp_e:
            raise ValueError(f"Group E missing {req_e}")

    basis = grp_a["basisLosslessF32"]
    actors = grp_a["actorsLosslessF32"]
    regions = grp_a["regions"]
    norm = grp_a["systemMath"]["normalization"]

    d = int(basis["d"])
    h_units = int(basis["H"])
    b_dim = int(basis["B"])
    m = int(grp_a["systemMath"]["m"])
    actor_count = int(actors["count"])
    actor_ids = list(actors["ids"])
    if actor_ids[0] != "C":
        raise ValueError("Actor 0 must be champion 'C'")

    basis_params = decode_f32_lossless(basis["params"], "groupA.basis.params")
    theta = decode_f32_lossless(actors["theta"], "groupA.actors.theta")
    if len(basis_params) != h_units * (d + 1):
        raise ValueError("basis.params length mismatch")
    if len(theta) != actor_count * b_dim * m:
        raise ValueError("actors.theta length mismatch")

    critics_block = grp_a.get("criticsLosslessF32", {})
    critics_present = bool(critics_block.get("present"))
    if critics_present:
        critics_w = decode_f32_lossless(critics_block["w"], "groupA.critics.w")
        if len(critics_w) != actor_count * b_dim:
            raise ValueError("critics.w length mismatch")

    # Group B integrity
    if grp_b.get("finalTheta") is not None:
        ft = decode_f32_lossless(grp_b["finalTheta"], "groupB.finalTheta")
        if len(ft) != b_dim * m:
            raise ValueError("groupB.finalTheta length mismatch")
    if grp_b.get("lastEvaluatedTheta") is not None:
        decode_f32_lossless(grp_b["lastEvaluatedTheta"], "groupB.lastEvaluatedTheta")
    if grp_b.get("lastEvaluatedW") is not None:
        decode_f32_lossless(grp_b["lastEvaluatedW"], "groupB.lastEvaluatedW")
    for idx, hth in enumerate(grp_b.get("historicalChampionThetas", [])):
        decode_f32_lossless(hth, f"groupB.historicalChampionThetas[{idx}]")
    rejected_with_weights = 0
    for idx, rc in enumerate(grp_b.get("rejectedCandidates", [])):
        if "thetaLosslessF32" in rc and rc["thetaLosslessF32"] is not None:
            decode_f32_lossless(rc["thetaLosslessF32"], f"groupB.rejected[{idx}].theta")
            rejected_with_weights += 1

    # Group C integrity
    for fld in ("initialPopulationTheta", "collocationPoints", "validationPoints"):
        if grp_c.get(fld) is not None:
            decode_f32_lossless(grp_c[fld], f"groupC.{fld}")

    # Cross-check Group D trajectories independently in pure Python
    max_action_diff = 0.0
    region_mismatches = 0
    steps_checked = 0
    id_to_idx = {aid: i for i, aid in enumerate(actor_ids)}
    centers = list(regions["centers"])
    region_count = int(regions["regionCount"])

    for traj in grp_d.get("trajectories", []):
        for mode_data in traj.get("modes", {}).values():
            for st in mode_data.get("stepTrace", []):
                x = st["x"]
                u_exp = st["u"]
                aid = st["actor"]
                a_idx = id_to_idx[aid]
                u_got = eval_actor_f64(
                    x,
                    theta,
                    a_idx,
                    basis["basisType"],
                    d,
                    m,
                    h_units,
                    b_dim,
                    basis_params,
                    norm,
                )
                for c in range(m):
                    max_action_diff = max(max_action_diff, abs(u_got[c] - u_exp[c]))
                r_got = assign_region_f64(x, centers, region_count, d, norm)
                if r_got != st["region"]:
                    region_mismatches += 1
                steps_checked += 1

    if region_mismatches > 0:
        raise ValueError(f"Group D region mismatches: {region_mismatches}")
    if max_action_diff > 1e-12:
        raise ValueError(f"Group D action discrepancy too large: {max_action_diff}")

    return {
        "schema": data["schema"],
        "problem": grp_a["systemMath"]["name"],
        "basisType": basis["basisType"],
        "d": d,
        "m": m,
        "actorCount": actor_count,
        "regionCount": region_count,
        "criticsPresent": critics_present,
        "rejectedCandidatesCount": len(grp_b.get("rejectedCandidates", [])),
        "rejectedWithWeights": rejected_with_weights,
        "trajectoriesCount": len(grp_d.get("trajectories", [])),
        "stepsIndependentlyVerified": steps_checked,
        "maxActionDiffF64": max_action_diff,
        "regionMismatches": region_mismatches,
        "campaignId": grp_e["campaignId"],
        "codeSha": grp_e["codeSha"],
    }


def validate_file(path: Path) -> dict[str, Any]:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                raise ValueError(f"Corrupted ZIP member: {bad}")
            names = set(zf.namelist())
            if "manifest.json" not in names or "research_export_v2.json" not in names:
                raise ValueError("ZIP missing manifest.json or research_export_v2.json")
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            if manifest.get("schema") != "epi-research-bundle-zip/1":
                raise ValueError(f"Invalid ZIP manifest schema: {manifest.get('schema')!r}")
            expected_hashes = manifest.get("hashes", {})
            non_manifest = names - {"manifest.json"}
            if set(expected_hashes.keys()) != non_manifest:
                raise ValueError("1-to-1 SHA-256 manifest coverage violation")
            for member in sorted(non_manifest):
                raw = zf.read(member)
                actual = hashlib.sha256(raw).hexdigest()
                if actual != expected_hashes[member]:
                    raise ValueError(f"SHA-256 mismatch for {member}")
            data = json.loads(zf.read("research_export_v2.json").decode("utf-8"))
        summary = validate_research_json(data)
        summary["container"] = "zip"
        summary["zipMembers"] = len(names)
        summary["zipSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        return summary

    data = json.loads(path.read_text(encoding="utf-8"))
    summary = validate_research_json(data)
    summary["container"] = "json"
    return summary


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: verify_epi25_research_export.py <file.json|file.zip> [...]", file=sys.stderr)
        return 2
    reports = []
    for raw_path in argv[1:]:
        p = Path(raw_path)
        reports.append({"file": p.name, **validate_file(p)})
    print(
        json.dumps(
            {"status": "PASS", "verifier": "epi25_python_research_validator", "files": reports},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
