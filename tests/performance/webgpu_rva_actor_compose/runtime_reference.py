"""RVA06 A3 only: preserve canonical stock baseline plus actual-runtime audit.

No model, teacher, optimizer or runtime allowlist is modified. The original
RVT quality source remains byte-identical; this derivative adds *both*
canonical and fresh CPU quality checks without relaxing numerical criteria.
"""

from __future__ import annotations

import base64
import json
import sys
import types

import numpy as np

from source_gate import ROOT, HERE, RVT, replace_exact, need, sha

CANONICAL = "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6"
FIXTURE = "tests/unit/f1/rva_canonical_q01_v1.json"
FIXTURE_SHA = "25035b5e9fb2a1fbe529e8a3961865621d97bfa0031e92aacf250f2907cbeb86"
ROSTER = "CANONICAL_SOURCE_ROSTER.json"
ROSTER_SHA = "e3e8423a13f7b5633709db3aa53e396d2a03881cf4480817a5d7ddd47dcfdee6"
TOL64 = dict(atol=1e-10, rtol=1e-8)
SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,))


def data(root=ROOT, here=HERE):
    from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

    raw = (root / FIXTURE).read_bytes()
    need(sha(raw) == FIXTURE_SHA, "canonical_fixture_sha")
    fixture = json.loads(raw)
    roster_bytes = (here / ROSTER).read_bytes()
    need(sha(roster_bytes) == ROSTER_SHA, "canonical_roster_sha")
    roster = json.loads(roster_bytes)
    need(
        roster["schema"] == "canonical-rvt-q01-source-roster/1"
        and roster["critic_sha"] == CANONICAL
        and roster["work"] == [40, 960, 81, 469422],
        "canonical_roster_identity",
    )
    # The fixture and independently reconstructed source roster are both
    # checked by exact SHA through the candidate manifesto.
    b = base64.b64decode(fixture["critic64"], validate=True)
    need(
        len(b) == 323 * 8
        and sha(b) == roster["raw_sha"]
        and fixture["identity"]["critic_hash"] == CANONICAL,
        "canonical_raw_critic",
    )
    values = np.frombuffer(b, dtype="<f8")
    result, off = [], 0
    for shape in SHAPES:
        n = int(np.prod(shape))
        result.append(values[off : off + n].reshape(shape))
        off += n
    need(
        off == 323
        and roster["shape"] == [list(s) for s in SHAPES]
        and np.isfinite(values).all()
        and frozen_critic(tuple(result))[1] == CANONICAL,
        "canonical_historical_critic",
    )
    return tuple(result), roster, sha(roster_bytes)


def runtime_stock(production, expected, check, *, root=ROOT, here=HERE):
    from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

    canonical, roster, roster_sha = data(root, here)
    actual = production["params"]
    check(
        expected == CANONICAL and frozen_critic(canonical)[1] == expected,
        "canonical historical production checkpoint",
    )
    check(
        frozen_critic(tuple(actual))[1] == production["checkpoint_sha"],
        "fresh actual production checkpoint identity",
    )
    check(
        production["audit"] is True
        and production["actual_updates"] == 40
        and production["clock"] == 960
        and production["evaluations"] == 469422
        and production["stop_reason"] == "epoch_limit"
        and len(production["teacher_rows"]) == 81
        and len(production["checkpoints"]) == 40
        and production["inputs"] == roster["inputs"],
        "fresh actual production full work",
    )
    now = [
        {k: v[k] for k in ("ordinal", "evaluations", "mask_hash", "active")}
        for v in production["teacher_rows"]
    ]
    check(now == roster["teachers"], "fresh actual exact teacher masks/evaluations")
    diffs = []
    ratios = []
    relative = []
    for a, b in zip(actual, canonical, strict=True):
        check(
            a.shape == b.shape and a.dtype == b.dtype == np.dtype("<f8") and np.isfinite(a).all(),
            "fresh actual critic finite shape",
        )
        error = np.abs(a - b)
        tol = TOL64["atol"] + TOL64["rtol"] * np.abs(b)
        observed = dict(
            max_abs=float(error.max(initial=0)),
            max_tol_fraction=float((error / tol).max(initial=0)),
        )
        check(
            np.allclose(a, b, **TOL64),
            "fresh actual critic differs from canonical tolerance",
            observed,
        )
        diffs.append(error)
        ratios.append(error / tol)
        relative.append(error / np.maximum(np.abs(b), TOL64["atol"]))
    d = np.concatenate([x.ravel() for x in diffs])
    r = np.concatenate([x.ravel() for x in ratios])
    rel = np.concatenate([x.ravel() for x in relative])
    report = dict(
        canonical_checkpoint_sha=CANONICAL,
        actual_checkpoint_sha=production["checkpoint_sha"],
        bitwise_checkpoint=production["checkpoint_sha"] == CANONICAL,
        canonical_fixture_sha256=FIXTURE_SHA,
        canonical_roster_sha256=roster_sha,
        max_abs=float(d.max(initial=0)),
        max_tol_fraction=float(r.max(initial=0)),
        relative95=float(np.percentile(rel, 95)),
        tol64=TOL64,
        exact_teacher_records=81,
        actual_work=roster["work"],
        same_snapshot_audit=True,
    )
    return canonical, report


def runtime_quality(problem, points, gpu, actual, canonical, seed, quality, check, report):
    # Require both independently eligible comparisons. Preserve canonical
    # historical weights as primary reference, never inject them into GPU.
    check(seed == 0, "Q01 runtime-reference roster")
    cpu = quality(problem, points, actual, canonical, seed)
    arms = cpu["arms"]
    cpu["arms"] = {
        "canonical_cpu_fp64": arms["fp64"],
        "fresh_cpu_fp64": arms["gpu_fp32"],
        "zero": arms["zero"],
    }
    canon = quality(problem, points, gpu, canonical, seed)
    fresh = quality(problem, points, gpu, actual, seed)
    report["cpu_quality_comparison"] = cpu
    report["gpu_quality_same_runtime"] = fresh
    report["all_quality_accepted"] = all(v["status"] == "accepted" for v in (cpu, canon, fresh))
    return canon


def derive_quality(*, composed, root=ROOT):
    """Exact old Q01 quality checker with explicit narrow reference adaptation."""
    path = root / RVT / "quality_check.py"
    source = path.read_text()
    text = replace_exact(
        source,
        "    receipt = json.loads(receipt_path.read_text())\n",
        "    receipt = json.loads(receipt_path.read_text())\n"
        '    check((stage, profile, seed) == ("u40", "q01", 0), "A3 canonical reference roster")\n',
    )
    text = replace_exact(
        text,
        '            check(\n                production["checkpoint_sha"] == expected_checkpoints[seed],\n'
        '                "Q01 historical production checkpoint",\n            )',
        "            canonical_params, runtime_stock_reference = _f9_runtime_stock(\n"
        "                production, expected_checkpoints[seed], check)\n",
    )
    text = replace_exact(
        text,
        '            quality = quality_q01(problem, points, p, production["params"], seed)',
        '            quality = _f9_runtime_quality(problem, points, p, production["params"], canonical_params,\n'
        "                seed, quality_q01, check, runtime_stock_reference)",
    )
    text = replace_exact(
        text,
        '        success = quality["status"] == "accepted" or (stage == "u2" and quality["status"] == "ND")',
        '        success = quality["status"] == "accepted" and runtime_stock_reference["all_quality_accepted"]',
    )
    text = replace_exact(
        text,
        "            quality=quality,\n",
        "            quality=quality,\n            runtime_stock_reference=runtime_stock_reference,\n",
    )
    if composed:
        # Original A2 composed derivative's two supplemental-mini changes only.
        text = replace_exact(
            text,
            '        roster.add("diagnostic.json")',
            "        # Composed lane does not repeat the separately verified legacy mini.",
        )
        a = text.index("        diagnostic = old.diagnostic(\n")
        z = text.index("        witness_result = None", a)
        text = replace_exact(
            text, text[a:z], '        diagnostic = {"scope": "legacy_mini_separate"}\n'
        )
    mod = types.ModuleType("_rva03_quality_composed" if composed else "_rva03_quality_legacy")
    mod.__file__ = str(path)
    mod.__dict__.update(
        _f9_runtime_stock=lambda p, e, c: runtime_stock(p, e, c, root=root),
        _f9_runtime_quality=runtime_quality,
    )
    sys.modules[mod.__name__] = mod
    exec(compile(text, str(path), "exec"), mod.__dict__)
    return mod, sha(text.encode())
