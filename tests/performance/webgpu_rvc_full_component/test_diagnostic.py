"""Offline schema and cross-language metadata tests; no scientific acceptance."""

import copy
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from diagnostic import (
    EVENTS,
    PROFILE_ROSTER,
    public_exception,
    sanitize_progress,
    sanitize_summary,
    validate_record_metadata,
    verify_success,
)


def packets():
    path = Path(__file__).with_name("test_diagnostic.mjs")
    result = subprocess.run(
        ["node", str(path), "--emit"],
        text=True,
        capture_output=True,
        check=True,
    )
    return {
        packet["index"]: packet
        for line in result.stdout.splitlines()
        if line.startswith("{")
        for packet in (json.loads(line),)
    }


def synthetic_summary(index):
    _, n, kind = PROFILE_ROSTER[index]
    common = {
        "n": n,
        "sha256_score": "a" * 64,
        "sha256_meta": "b" * 64,
        "reason": "numerically_uncertain" if kind == "uncertain" else None,
        "status_counts": [0, 0, 0, 0, n, 0] if kind == "uncertain" else [0, 0, n, 0, 0, 0],
        "valid": 0 if kind == "uncertain" else n,
        "stock_value_error": 0.0,
        "stock_du_error": 0.0,
        "hybrid_ds_checked": 0,
        "hybrid_ds_error": 0.0,
    }
    if kind == "uncertain":
        return common
    return {
        **common,
        "terminal": 0,
        "origin": 0,
        "invalid": 0,
        "score_error": dict.fromkeys(("raw64", "represented64", "ordered32"), 0.0),
        "endpoint_error": dict.fromkeys(("raw64", "represented64", "ordered32"), 0.0),
        "gradient_error": dict.fromkeys(("raw64", "represented64", "ordered32"), 0.0),
        "conditional_fp32_error": 0.0,
        "ds_error": 0.0,
        "ordinary_mask_disagreement": 0,
        "corrected": 0,
        "fd_count": 0,
        "fd_max_error": 0.0,
    }


class DiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packets = packets()

    def packet(self, index):
        return copy.deepcopy(self.packets[index])

    def test_full_roster_and_metadata(self):
        self.assertEqual(set(self.packets), set(range(8)))
        totals = dict.fromkeys(
            ("dispatch", "new", "write", "copy", "bind", "device", "pipeline"), 0
        )
        for i, (name, n, _) in enumerate(PROFILE_ROSTER):
            with self.subTest(index=i):
                p = self.packet(i)
                clean = sanitize_progress(p["progress"])
                verify_success(clean, i)
                metadata = validate_record_metadata(p["record"], i)
                self.assertEqual(p["record"]["name"], name)
                self.assertEqual(p["record"]["n"], n)
                self.assertNotIn("score", metadata)
                self.assertNotIn("meta", metadata)
                for row in clean["finished"].values():
                    for k in totals:
                        totals[k] += row["counts"][k]
                self.assertEqual(sanitize_summary(synthetic_summary(i), i), synthetic_summary(i))
        self.assertEqual(
            totals,
            {
                "dispatch": 75,
                "new": 216,
                "write": 447,
                "copy": 300,
                "bind": 40,
                "device": 24,
                "pipeline": 24,
            },
        )

    def test_all_event_counts_fail_closed(self):
        for i in (0, 1, 7):
            for arm in ("rb", "c", "shared"):
                for key in EVENTS:
                    with self.subTest(index=i, arm=arm, key=key):
                        p = self.packet(i)["progress"]
                        p["finished"][arm]["counts"][key] += 1
                        with self.assertRaisesRegex(ValueError, "trace_counts"):
                            verify_success(sanitize_progress(p), i)

    def test_wrong_index_and_cleanup(self):
        for src, dst in ((0, 1), (1, 0)):
            with self.assertRaisesRegex(ValueError, "trace_counts"):
                verify_success(sanitize_progress(self.packet(src)["progress"]), dst)
        p = self.packet(2)["progress"]
        p["finished"]["c"]["cleanup"]["buffer"]["failed"] += 1
        p["finished"]["c"]["cleanup"]["buffer"]["success"] -= 1
        with self.assertRaisesRegex(ValueError, "incomplete_trace"):
            verify_success(sanitize_progress(p), 2)

    def test_native_identity_and_hash_tamper(self):
        for i, arm_idx, key, value in (
            (0, 2, "dispatches", []),
            (2, 1, "binds", []),
            (0, 2, "phaseWrites", []),
            (0, 0, "shader", "raw private"),
            (7, 1, "created", True),
            (3, 1, "elapsed", float("nan")),
        ):
            with self.subTest(index=i, key=key):
                rec = self.packet(i)["record"]
                rec["native"][arm_idx][key] = value
                with self.assertRaisesRegex(ValueError, "receipt_result_schema"):
                    validate_record_metadata(rec, i)
        rec = self.packet(0)["record"]
        rec["native"][2]["dispatches"][0][-1] = True
        with self.assertRaisesRegex(ValueError, "receipt_result_schema"):
            validate_record_metadata(rec, 0)
        rec = self.packet(0)["record"]
        nan = next(row for row in rec["comparison"] if row["id"] == "c_nan_count")
        nan["sha"] = nan["stock_sha"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "receipt_result_schema"):
            validate_record_metadata(rec, 0)

    def test_raw_data_and_scientific_summary_hygiene(self):
        rec = self.packet(0)["record"]
        rec["payload"] = "secret"
        with self.assertRaisesRegex(ValueError, "receipt_result_schema"):
            validate_record_metadata(rec, 0)
        for key, value in (
            ("score", "raw"),
            ("reason", "private"),
            ("fd_count", 129),
            ("stock_value_error", float("inf")),
            ("score_error", {"raw64": 0.0}),
            ("status_counts", [64, 0, 0, 0, 0, 1]),
        ):
            with self.subTest(key=key):
                summary = synthetic_summary(0)
                summary[key] = value
                with self.assertRaisesRegex(ValueError, "receipt_result_schema"):
                    sanitize_summary(summary, 0)

    def test_runner_loop_plumbing_with_browser_and_comparator_stubs(self):
        # Tests only orchestration. No real browser, GPU or numerical oracle
        # is invoked here. The production runner imports the frozen comparator.
        fixtures = types.ModuleType("rvb_score_fixtures")
        cells = [dict(name=name, x=[0] * n, kind=kind) for name, n, kind in PROFILE_ROSTER]
        fixtures.build_cases = lambda: cells
        fixtures.wire = lambda x: x
        fixtures.canonical = lambda x: json.dumps(x, sort_keys=True).encode()
        fixtures.sha = lambda x: hashlib.sha256(x).hexdigest()
        numeric = types.ModuleType("rvb_score_numeric")

        def require(ok, label):
            if not ok:
                raise ValueError(label)

        numeric.require = require
        shared = types.ModuleType("shared_numeric")

        def compare_stub(c, record):
            i = next(i for i, row in enumerate(PROFILE_ROSTER) if row[0] == c["name"])
            s = synthetic_summary(i)
            s.update(sha256_score=record["score_sha256"], sha256_meta=record["meta_sha256"])
            return s

        shared.compare = compare_stub
        playwright = types.ModuleType("playwright.sync_api")

        class DummyServer:
            server_port = 1

            def __init__(self, *_args):
                pass

            def serve_forever(self):
                pass

            def shutdown(self):
                pass

            def server_close(self):
                pass

        for fail_at in (None, 6):
            with self.subTest(fail_at=fail_at), tempfile.TemporaryDirectory() as tmp:
                visited = []
                callbacks = []

                class Page:
                    def expose_function(self, _name, cb):
                        self.callback = cb
                        callbacks.append(cb)

                    def goto(self, _url):
                        pass

                    def evaluate(self, source, *args):
                        if not args:
                            return True
                        i = args[0]
                        visited.append(i)
                        entry = self_outer.packet(i)
                        # Delayed prior-page callback cannot overwrite this profile.
                        if i:
                            callbacks[i - 1](self_outer.packet(i - 1)["progress"])
                        self.callback(entry["progress"])
                        if i == fail_at:
                            return {
                                "ok": False,
                                "transport": "worker_failure",
                                "last": entry["progress"],
                            }
                        return {"ok": True, "last": entry["progress"], "result": entry["record"]}

                class Browser:
                    version = "151.0.7922.34"

                    def new_page(self):
                        return Page()

                    def close(self):
                        pass

                @contextmanager
                def sync_playwright():
                    yield types.SimpleNamespace(
                        chromium=types.SimpleNamespace(launch=lambda **_: Browser())
                    )

                playwright.sync_playwright = sync_playwright
                self_outer = self
                module_stubs = {
                    "rvb_score_fixtures": fixtures,
                    "rvb_score_numeric": numeric,
                    "shared_numeric": shared,
                    "playwright.sync_api": playwright,
                }
                with (
                    patch.dict(sys.modules, module_stubs),
                    patch.dict(
                        os.environ,
                        {
                            "COMPONENT_RECEIPT": str(Path(tmp) / "component.json"),
                            "CANDIDATE_SHA": "a" * 40,
                            "SHARED_COMMIT": "b" * 40,
                            "FINITE_DIAGNOSTIC": "c" * 40,
                            "GITHUB_SHA": "d" * 40,
                        },
                    ),
                ):
                    spec = importlib.util.spec_from_file_location(
                        "offline_runner_plumbing", Path(__file__).with_name("runner.py")
                    )
                    runner = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(runner)
                    runner.FIXTURE = fixtures.sha(fixtures.canonical(cells))
                    runner.pack = lambda *_: {}
                    runner.ThreadingHTTPServer = DummyServer
                    rc = runner.main()
                    receipt = json.loads(Path(os.environ["COMPONENT_RECEIPT"]).read_text())
                if fail_at is None:
                    self.assertEqual(rc, 0)
                    self.assertEqual(visited, list(range(8)))
                    self.assertTrue(receipt["component_gate_complete"])
                    self.assertTrue(receipt["scientific_component_compliant"])
                    self.assertEqual(receipt["native_totals"]["dispatch"], 75)
                    self.assertEqual(len(receipt["records"]), 8)
                    self.assertNotIn("progress", receipt)
                    self.assertTrue(
                        all("score" not in r and "meta" not in r for r in receipt["records"])
                    )
                else:
                    self.assertEqual(rc, 1)
                    self.assertEqual(visited, list(range(fail_at + 1)))
                    self.assertEqual(len(receipt["records"]), fail_at)
                    self.assertEqual(receipt["current_index"], fail_at)
                    self.assertFalse(receipt["component_gate_complete"])
                    self.assertEqual(receipt["worker_transport"], "worker_failure")
                self.assertFalse(receipt["full_component_accepted"])
                self.assertFalse(receipt["training"])
                self.assertFalse(receipt["hardware"])

    def test_python_failure_allowlist(self):
        self.assertEqual(
            public_exception(ValueError("overlay_old_pin"), stage="pack")["code"], "overlay_old_pin"
        )
        secret = public_exception(RuntimeError("secret user data"), stage="native")
        self.assertEqual(secret["code"], "unclassified")
        self.assertNotIn("secret", json.dumps(secret))


if __name__ == "__main__":
    unittest.main()
