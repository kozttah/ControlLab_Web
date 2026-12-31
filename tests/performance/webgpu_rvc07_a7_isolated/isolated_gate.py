"""One prospective C-audit lane; preserve all historical native checks."""

from __future__ import annotations

import builtins
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import numpy as np

import compare_gate
import diagnose
import gate

HISTORICAL_GATE_SHA = gate.HISTORICAL_GATE_SHA
ANCHOR = """        eligible(
            np.array_equal(hh > 0, rh > 0) and np.array_equal(hh > 0, initial > 0),
            "C_raw_rep_hybrid_mask",
        )
"""
REPLACEMENT = """        complementary(
            (raw, rep, m32),
            (
                (x[active].astype("<f8"), u[active].astype("<f8")),
                (x[active].astype("<f8"), u[active].astype("<f8")),
                (x[active], u[active]),
                (ref["states"][active], ref["commands"][active]),
            ),
            (hh, rh, initial),
            visits[active, 14:16],
        )
"""
BATCH_ANCHOR = "            st = check_trajectory(vis, refs, size, stats)\n"
BATCH_REPLACEMENT = "            begin_batch(epoch, b)\n" + BATCH_ANCHOR
ADAM_ANCHOR = (
    "            cg, guard, inv, term = check_local(vis, refs, models, pp, gc, hf[33], stats)\n"
)
ADAM_REPLACEMENT = (
    ADAM_ANCHOR + '            register_adam(refs["raw64"]["actual_detached"], post.view("<f4"))\n'
)
END_ANCHOR = "            clock += nz\n"
END_REPLACEMENT = END_ANCHOR + "            finish_batch()\n"
PROFILE = (0, "C", "audit")
SCHEMA = "rvc07-a7-complement/1"
BASE_EXCEPTION = diagnose.bounded_exception


def bounded_exception(exc, labels):
    out = BASE_EXCEPTION(exc, labels)
    # Historical close raises GateError(label, stats). Publish only a
    # whitelisted static label, never the second argument's numerical/array data.
    if len(exc.args) >= 1 and type(exc.args[0]) is str and exc.args[0] in labels:
        out["label"] = exc.args[0]
    if (
        out["label"] == "a7_reference_incompatibility"
        and len(exc.args) == 2
        and type(exc.args[1]) is str
        and exc.args[1] in labels
    ):
        out["comparison"] = exc.args[1]
    return out


def change(src, anchor, replacement):
    if src.count(anchor) != 1 or src.count(replacement) != 0:
        raise ValueError("a7_anchor")
    return src.replace(anchor, replacement)


class ReferenceTracker:
    """Classify paired CPU-reference incompatibility, without waiving assertions."""

    def __init__(self, numeric):
        self.numeric = numeric
        self.raw = {}
        self.adam = None

    def reset(self):
        self.raw.clear()
        self.adam = None

    def register_adam(self, ref, post):
        flat = self.numeric.flat((*ref["params"], *ref["moments"], *ref["variances"]))
        self.adam = (np.array(post, copy=True), np.array(flat, copy=True))

    def call(self, kind, actual, expected, label, *args):
        original = getattr(self.numeric, kind)
        key = (kind, label)
        matched = None
        # Same snapshot comparisons against one actual native array, never
        # use evidence from an unrelated array, label, or previous minibatch.
        if label.startswith(("represented64_", "ordered32_")):
            matched = self.raw.get((kind, "raw64_" + label.split("_", 1)[1]))
        elif label in ("raw64_traj_gC", "raw64_traj_loss_C", "raw64_combined"):
            matched = self.raw.get(
                (
                    kind,
                    {
                        "raw64_traj_gC": "raw64_local_gradient",
                        "raw64_traj_loss_C": "raw64_local_loss",
                        "raw64_combined": "raw64_local_gradient",
                    }[label],
                )
            )
        try:
            original(actual, expected, label, *args)
        except self.numeric.GateError:
            if label == "raw64_adam" and kind == "close" and self.adam is not None:
                # Classification only on failure: detached-A Adam is a genuine
                # same-snapshot independent reference, not native feedback.
                if np.array_equal(actual, self.adam[0]):
                    try:
                        original(actual, self.adam[1], label, {})
                    except self.numeric.GateError:
                        pass
                    else:
                        matched = self.adam
            if matched is not None and np.array_equal(actual, matched[0]):
                # Only certainty that a reference disagrees with another
                # reference using the original numerical relation earns ND.
                # If raw-snapshot A itself did not pass, leave native failure.
                try:
                    original(matched[1], expected, label, *([{}] if kind == "close" else []))
                except self.numeric.GateError:
                    raise self.numeric.ReferenceND("a7_reference_incompatibility", label) from None
            raise
        if label.startswith("raw64_"):
            self.raw[key] = (np.array(actual, copy=True), np.array(expected, copy=True))

    def close(self, actual, expected, label, stats):
        return self.call("close", actual, expected, label, stats)

    def equal(self, actual, expected, label):
        return self.call("equal", actual, expected, label)


def install(bg, summary):
    import envelope

    numeric = sys.modules["c_numeric"]
    path = bg.HERE / "c_numeric.py"
    if hashlib.sha256(path.read_bytes()).hexdigest() != compare_gate.HISTORICAL_NUMERIC_SHA:
        raise ValueError("a7_source")
    original_local = numeric.check_local
    original_epoch = bg.check_actor_epoch
    compare_gate.install_compare(bg)
    tracker = ReferenceTracker(numeric)
    context = [0, -1]

    def begin_batch(epoch, batch):
        if (epoch, batch) != (
            summary["batches_verified"] // 24 + 1,
            summary["batches_verified"] % 24,
        ):
            raise ValueError("a7_batch_order")
        context[:] = [epoch, batch]
        tracker.reset()

    def finish_batch():
        summary["batches_verified"] += 1
        tracker.reset()

    def complementary(models, inputs, expected, identity):
        try:
            envelope.verify(models, inputs, expected, identity, summary, *context)
        except envelope.Ineligible as exc:
            summary["failure"] = str(exc)
            raise numeric.ReferenceND(str(exc)) from None

    src = change(inspect.getsource(original_local), ANCHOR, REPLACEMENT)
    scope = dict(original_local.__globals__)
    scope.update(complementary=complementary, close=tracker.close, equal=tracker.equal)
    exec(builtins.compile(src, str(path), "exec"), scope)
    local = scope["check_local"]
    # A6 installs a compiled function in a new scope; inspect source would
    # return the pinned disk definition. Apply its exact known correction.
    corrected = compare_gate.corrected_source(inspect.getsource(original_epoch))
    corrected = change(corrected, BATCH_ANCHOR, BATCH_REPLACEMENT)
    corrected = change(corrected, ADAM_ANCHOR, ADAM_REPLACEMENT)
    corrected = change(corrected, END_ANCHOR, END_REPLACEMENT)
    scope = dict(bg.check_actor_epoch.__globals__)
    trajectory_scope = dict(numeric.check_trajectory.__globals__)
    trajectory_scope.update(close=tracker.close, equal=tracker.equal)
    exec(
        builtins.compile(inspect.getsource(numeric.check_trajectory), str(path), "exec"),
        trajectory_scope,
    )
    scope.update(
        check_local=local,
        check_trajectory=trajectory_scope["check_trajectory"],
        begin_batch=begin_batch,
        finish_batch=finish_batch,
        register_adam=tracker.register_adam,
        close=tracker.close,
        equal=tracker.equal,
    )
    exec(builtins.compile(corrected, str(path), "exec"), scope)
    epoch_fn = scope["check_actor_epoch"]

    def checked(*args, **kwargs):
        if kwargs.get("profile") != "C" or args[5] is None:
            raise ValueError("a7_profile")
        try:
            return epoch_fn(*args, **kwargs)
        except numeric.GateError as exc:
            # Independent stock-vs-reference assertions are never native errors.
            if exc.args and exc.args[0] in {
                "stock_visits",
                "stock_gradient_C",
                "stock_combined",
                "stock_loss_C",
            }:
                raise numeric.ReferenceND("a7_reference_incompatibility", exc.args[0]) from None
            raise
        finally:
            tracker.reset()

    bg.check_actor_epoch = checked
    return original_epoch


def source_fields(v):
    return dict(
        source=v["source"],
        paths=v["paths"],
        component=v["a2_component"],
        historical_short=v["historical_short"],
        finite_component=v["finite_component"],
    )


def run(bg, root, rb, rep, summary):
    path = Path(os.environ["RVC_SHORT_RECEIPT"])
    state = dict(
        schema=SCHEMA,
        stage="source",
        success=False,
        complementary=False,
        hardware=False,
        qualified=False,
        full_r80=False,
        profile="0-C-audit",
        results=[],
        faults=[],
        envelope=summary,
    )
    bg.emit(path, state)
    original_store = bg.store_cls
    original_epoch = bg.check_actor_epoch
    capture = {}
    labels = rep.labels
    try:
        v = bg.verify()
        if v["source"] != diagnose.SOURCE or v["paths"] != 397:
            raise ValueError("a7_source")
        state.update(source_fields(v), stage="prepare")
        rep.data.update(source=v["source"], paths=v["paths"])
        rep.phase("prepare")
        bg.emit(path, state)
        install(bg, summary)
        gate.install_cleanup(bg)
        pins = json.loads((bg.HERE / "BUNDLE_PINS.json").read_text())

        def capture_compile(source, filename, mode):
            if source.startswith("def run_lane("):
                capture["lines"] = diagnose.anchor_map(source)
                labels.update(diagnose.literal_labels(source))
            return builtins.compile(source, filename, mode)

        with tempfile.TemporaryDirectory(prefix="rvc07-a7-") as tmp:
            folder = Path(tmp)
            bg.compile = capture_compile
            try:
                a, legacy, old = bg.prepare_base(v, folder, pins)
            finally:
                del bg.compile
            a.loss_profile = "C"
            p = folder / "seed0-C-audit"
            p.mkdir()
            state["stage"] = "0-C-audit"
            bg.emit(path, state)
            lane = diagnose.observe_lane(
                a.run_lane,
                (v, legacy, old, p, 0, "audit"),
                capture["lines"],
                bg.HERE,
                rep,
                rb,
                labels,
            )
            rep.phase("independent_checker")
            bg.check_lane(lane)
            state["results"].append(lane)
            state.update(stage="complete", success=True, complementary=True)
            # No full-roster, pair or fault claim. Validate isolated schema independently.
            import isolated_receipt

            isolated_receipt.validate(state, v, bg.check_lane)
            rep.phase("complete")
            for key in (
                "exception",
                "label",
                "first_lane_exception",
                "transport_failure",
            ):
                rep.data.pop(key, None)
            rep.data.update(success=True)
            rep.emit()
            bg.emit(path, state)
    except Exception as exc:
        state.update(
            success=False,
            complementary=False,
            failure={
                "disposition": "changes_requested"
                if isinstance(exc, bg.GateError) and not isinstance(exc, bg.ReferenceND)
                else "ND",
                **diagnose.bounded_exception(exc, labels),
            },
        )
        bg.emit(path, state)
        raise
    finally:
        bg.store_cls = original_store
        bg.check_actor_epoch = original_epoch


def main():
    root = Path.cwd().resolve()
    bg = gate.load(root)
    import envelope

    rb = bg.derive_c.ancestor()
    labels = gate.labels_for(bg, root, rb) | {
        "stock_gradient_C",
        "stock_loss_C",
        "stock_combined",
        "a7_reference_incompatibility",
        "a7_source",
        "a7_profile",
        "a7_batch_order",
        "a7_anchor",
    }
    labels |= set(re.findall(r'"(a7_[a-z_]+)"', Path(envelope.__file__).read_text()))
    commit = os.environ.get("GITHUB_SHA")
    if type(commit) is not str or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        raise ValueError("a7_commit")
    rep = diagnose.Reporter(Path(os.environ["A5_OBSERVATION_RECEIPT"]))
    rep.labels = labels
    rep.data.update(schema="rvc07-a7-observation/1", diagnostic_commit=commit, profile="0-C-audit")
    rep.emit()
    diagnose.bounded_exception = bounded_exception
    try:
        run(bg, root, rb, rep, envelope.new_summary())
    except Exception as exc:
        rep.data.update(diagnose.bounded_exception(exc, labels))
        rep.data["success"] = False
        rep.emit()
        return 1
    finally:
        diagnose.bounded_exception = BASE_EXCEPTION
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
