#!/usr/bin/env python3
"""
Validador científico independente em Python puro para `epi-mono-scientific-export/1` (WP-EPI-24).

Lê todos os JSONs congelados em `tests/performance/epi_webgpu/exports/` sem executar
código JavaScript, decodifica os pesos FP32 diretamente via IEEE-754 hex (`struct.unpack`),
recalcula a base compartilhada (ELM / TS-RBF), ações físicas `u` (com normalização e
desnormalização), valores dos críticos e atribuição regional em todos os vetores de
referência, validando a portabilidade científica para Python/MATLAB.
"""

import glob
import json
import math
import os
import struct
import sys


def hex_to_f32(h: str) -> float:
    assert isinstance(h, str) and h.startswith("0x") and len(h) == 10, f"Invalid hex: {h}"
    val = struct.unpack(">f", bytes.fromhex(h[2:]))[0]
    assert math.isfinite(val), f"Non-finite f32: {h}"
    return val


def verify_f32_array(block: dict, expected_len: int, label: str) -> list[float]:
    vals = block["values"]
    hexes = block["ieee754Hex"]
    assert len(vals) == expected_len and len(hexes) == expected_len, (
        f"{label}: expected {expected_len}, got {len(vals)}/{len(hexes)}"
    )
    out = []
    for i, (v, h) in enumerate(zip(vals, hexes)):
        f_hex = hex_to_f32(h)
        f_val = struct.unpack(">f", struct.pack(">f", float(v)))[0]
        assert f_hex == f_val, f"{label}[{i}]: value {v} != hex {h} ({f_hex})"
        out.append(f_hex)
    return out


def eval_basis_f64(
    z: list[float], basis_type: str, d: int, H: int, params: list[float]
) -> list[float]:
    phi = [1.0] + [float(zk) for zk in z]
    if basis_type == "elm":
        for h in range(H):
            off = h * (d + 1)
            s = params[off + d]
            for k in range(d):
                s += params[off + k] * z[k]
            phi.append(math.tanh(s))
    else:
        logs = []
        for h in range(H):
            off = h * (d + 1)
            gamma = params[off + d]
            dist2 = sum((z[k] - params[off + k]) ** 2 for k in range(d))
            logs.append(-gamma * dist2)
        m_log = max(logs)
        ws = [math.exp(lp - m_log) for lp in logs]
        s_w = sum(ws)
        inv = 1.0 / s_w if s_w > 0 else 1.0 / max(1, H)
        phi.extend(w * inv for w in ws)
    return phi


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    files = sorted(glob.glob(os.path.join(here, "exports", "*.json")))
    assert len(files) >= 5, f"Expected >= 5 frozen exports, found {len(files)}"

    summary = []
    for path in files:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)

        assert doc["schema"] == "epi-mono-scientific-export/1"
        prov = doc["provenance"]
        assert prov["campaignKind"] == "fresh_retrain_epi24"
        assert prov["reproducesHistoricalPhysicalBitForBit"] is False
        assert prov["referenceSha"] and prov["referenceSha"] != "wp-epi-24"

        sys_obj = doc["system"]
        d = sys_obj["d"]
        m = sys_obj["m"]
        norm = sys_obj["normalization"]
        basis = doc["basis"]
        H, B = basis["H"], basis["B"]
        assert B == 1 + d + H

        params = verify_f32_array(
            basis["params"], H * (d + 1), f"{os.path.basename(path)}:basis.params"
        )
        A = doc["actors"]["count"]
        theta = verify_f32_array(
            doc["actors"]["theta"], A * B * m, f"{os.path.basename(path)}:actors.theta"
        )
        w_crit = None
        if doc["critics"]["present"]:
            w_crit = verify_f32_array(
                doc["critics"]["w"], A * B, f"{os.path.basename(path)}:critics.w"
            )

        R = doc["regions"]["regionCount"]
        centers = doc["regions"]["centers"]

        max_action_diff = 0.0
        max_critic_diff = 0.0
        region_mismatches = 0

        for rv in doc["referenceVectors"]:
            x = rv["statePhysical"]
            z = [(x[k] - norm["stateMid"][k]) / norm["stateHalf"][k] for k in range(d)]
            for k in range(d):
                assert abs(z[k] - rv["stateNormalized"][k]) <= 1e-13

            if R > 0:
                best_r = min(
                    range(R),
                    key=lambda r: sum((z[k] - centers[r * d + k]) ** 2 for k in range(d)),
                )
                if best_r != rv["region"]:
                    region_mismatches += 1

            phi = eval_basis_f64(z, basis["basisType"], d, H, params)
            for a in range(A):
                for c in range(m):
                    s = sum(phi[b] * theta[(a * B + b) * m + c] for b in range(B))
                    a_norm = max(-1.0, min(1.0, s))
                    u_phys = norm["actionMid"][c] + norm["actionHalf"][c] * a_norm
                    u_phys = max(norm["actionLower"][c], min(norm["actionUpper"][c], u_phys))
                    max_action_diff = max(
                        max_action_diff, abs(u_phys - rv["actorActionsF64"][a][c])
                    )
                if w_crit is not None and rv["criticValuesF32"] is not None:
                    v_hat = max(0.0, min(1.0, sum(phi[b] * w_crit[a * B + b] for b in range(B))))
                    max_critic_diff = max(max_critic_diff, abs(v_hat - rv["criticValuesF32"][a]))

        assert region_mismatches == 0, f"{path}: region mismatches={region_mismatches}"
        assert max_action_diff <= 1e-12, f"{path}: max_action_diff={max_action_diff}"
        assert max_critic_diff <= 2e-6, f"{path}: max_critic_diff={max_critic_diff}"

        summary.append(
            {
                "file": os.path.basename(path),
                "kind": sys_obj["kind"],
                "basisType": basis["basisType"],
                "d": d,
                "m": m,
                "actors": A,
                "regions": R,
                "referenceSha": prov["referenceSha"],
                "vectorsChecked": len(doc["referenceVectors"]),
                "maxActionDiffF64": max_action_diff,
                "maxCriticDiffVsF32": max_critic_diff,
                "regionMismatches": region_mismatches,
            }
        )

    print(
        json.dumps(
            {"status": "PASS", "verifier": "pure_python_ieee754_oracle", "files": summary}, indent=2
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
