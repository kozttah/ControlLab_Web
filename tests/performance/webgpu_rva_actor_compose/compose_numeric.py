"""F9 independent compact-teacher and actor arithmetic audit, no training feedback."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import numpy as np

ACTOR = Path(__file__).resolve().parents[1] / "webgpu_rva_actor" / "numeric.py"
SPEC = importlib.util.spec_from_file_location("_rva_compose_numeric", ACTOR)
assert SPEC and SPEC.loader
r2 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(r2)


def need(ok, label):
    if not bool(ok):
        raise r2.GateError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pack_network(params, moments, variances):
    b = b"".join(
        np.asarray(x, dtype="<f4", order="C").tobytes()
        for group in (params, moments, variances)
        for x in group
    )
    need(len(b) == 3876, "critic_network_size")
    return b


def compact_reference(states64, rows, params, moments, variances):
    need(
        states64.shape == (1536, 6)
        and states64.dtype == np.dtype("<f8")
        and np.isfinite(states64).all(),
        "raw_training_split",
    )
    states = states64.astype("<f4")
    need(
        rows.shape == (1536, 24)
        and rows.dtype == np.dtype("<f4")
        and np.isfinite(rows).all()
        and np.isin(rows[:, 1], (0, 1)).all(),
        "actual_final_rows",
    )
    ids = np.flatnonzero(rows[:, 1] == 1).astype("<u4")
    need(ids.shape == (1534,), "actual_final_active")
    x = np.ascontiguousarray(states64[ids], dtype="<f8")
    u = np.ascontiguousarray(rows[ids, 21:23].astype("<f8"))
    q = np.ascontiguousarray(rows[ids, 0].astype("<f8"))
    need(
        np.max(abs(x)) <= 1 and np.max(abs(u)) <= 1 and np.all((q >= 0) & (q <= 1)),
        "compact_bounds",
    )
    compact = (
        np.column_stack((states[ids], u.astype("<f4"), q.astype("<f4")))
        .astype("<f4")
        .tobytes()
    )
    network = pack_network(params, moments, variances)
    status = np.asarray([1536, 1534, 1534, 323, 969, 0, 2, 0], dtype="<u4").tobytes()
    witness = compact + ids.tobytes() + network + network[:1292] + status
    need(len(witness) == 66560, "compact_layout")
    return dict(
        x=x, u=u, q=q, ids=ids, teacher=compact, network=network, witness=witness
    )


def initial():
    rng = np.random.default_rng(np.random.SeedSequence(0).spawn(2)[1])
    sizes = (6, 14, 14, 2)
    p = []
    for a, b in zip(sizes[:-1], sizes[1:], strict=True):
        p.extend((rng.normal(0, np.sqrt(2 / (a + b)), (a, b)), np.zeros(b)))
    p64 = np.concatenate([x.ravel() for x in p]).astype("<f8")
    net64 = np.concatenate((p64, np.zeros(2 * len(p64), dtype="<f8")))
    net = net64.astype("<f4").tobytes()
    orders = np.stack([rng.permutation(1534) for _ in range(2)]).astype("<u4")
    # Existing independent actor fixture hashes; no candidate expected values.
    need(
        sha(net) == "95031820c450597e6cc346601c25eab8832da4f91fda4b63629b142b519c6bba",
        "stock_initial_identity",
    )
    need(
        [sha(i.tobytes()) for i in orders]
        == [
            "5fddcba0059af339ebc812e9b9f616f582b26f531e46e80d9562fdd01e225747",
            "177d1f470db8c34cda050b2e12f5699a11dc7da70f4f25fc769f12f555731014",
        ],
        "stock_order_identity",
    )
    return net64, net, orders


def compact_validate(reference, pre, post):
    need(
        type(pre) is bytes and type(post) is bytes and len(pre) == len(post) == 66560,
        "witness_exact_size",
    )
    need(pre == reference["witness"], "witness_actual_source_teacher")
    need(post == pre, "source_teacher_frozen_post")
    return dict(
        witness_sha256=sha(pre),
        teacher_sha256=sha(pre[:55224]),
        active_sha256=sha(pre[55224:61360]),
        critic_network_sha256=sha(pre[61360:65236]),
        model_sha256=sha(pre[65236:66528]),
        rows=1534,
        status=np.frombuffer(pre[66528:], "<u4").tolist(),
    )


def replay(reference, packets, audit):
    net64, prior, orders = initial()
    need(len(packets) == 2, "actor_epoch_roster")
    reports = []
    actual_clock = 0
    for i, (order, pack, raw_audit) in enumerate(packets, 1):
        want = orders[i - 1]
        need(order == want.tobytes(), "actual_actor_order")
        need(type(pack) is bytes and len(pack) == 5472, "actual_actor_pack")
        p = np.frombuffer(pack, dtype="<u4")
        f = p.view("<f4")
        pr = p[4 * r2.P :]
        need(
            np.array_equal(pr[:8], [1534, 1534, i * 24, (i - 1) * 24, 0, 24, 24, 0])
            and pr[12] == pr[15] == 0
            and np.isfinite(f[: 4 * r2.P]).all()
            and np.isfinite(f[4 * r2.P + 8 : 4 * r2.P + 10]).all()
            and np.all(f[2 * r2.P : 3 * r2.P] >= 0),
            "actual_actor_progress",
        )
        if audit:
            science = r2.verify_epoch(
                reference["x"],
                reference["u"],
                reference["q"],
                want,
                prior,
                pack,
                raw_audit,
                epoch=i,
            )
        else:
            need(raw_audit is None, "lean_no_audit")
            science = None
        losses = []
        for j in range(24):
            ix = want[j * 64 : min((j + 1) * 64, 1534)]
            ref = r2.direct(
                reference["x"][ix],
                reference["u"][ix],
                net64,
                actual_clock,
                dtype=np.dtype("<f8"),
            )
            need(ref["nonzero"] == 1, "reference_actor_clock")
            net64 = ref["post"]
            actual_clock = ref["clock"]
            losses.append(float(ref["loss"]) * len(ix) / 1534)
        prior = pack[: 3 * r2.P * 4]
        reports.append(
            dict(
                epoch=i,
                clock=int(pr[2]),
                pack_sha256=sha(pack),
                network_sha256=sha(prior),
                order_sha256=sha(order),
                loss=float(f[4 * r2.P + 8]),
                fp64_loss=sum(losses),
                fp64_drift=float(
                    np.max(abs(np.frombuffer(prior, "<f4").astype("<f8") - net64))
                ),
                audit_sha256=sha(raw_audit) if raw_audit is not None else None,
                science=science,
            )
        )
    need(actual_clock == 48, "reference_full_clock")
    return reports
