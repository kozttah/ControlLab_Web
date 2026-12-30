"""Offline receipt schema and acceptance-boundary tests only."""

import json
import unittest

from diagnostic import (
    CLEANUP,
    EVENTS,
    public_exception,
    sanitize_progress,
    verify_success,
)


def arm(dispatches, buffers, bindings, writes):
    counters = dict.fromkeys(EVENTS, 0)
    counters.update(
        {
            "device": 1,
            "device_destroy": 1,
            "new": buffers,
            "destroy": buffers,
            "module": 1,
            "compile_info": 1,
            "pipeline": 1,
            "bind": bindings,
            "dispatch": dispatches,
            "encoder": dispatches,
            "write": writes,
            "copy": 4 * dispatches,
            "submit": dispatches,
            "map": dispatches,
            "range": dispatches,
            "unmap": dispatches,
        }
    )
    clean = {
        key: {"attempt": n, "success": n, "failed": 0}
        for key, n in (("scope", 1), ("unmap", 0), ("buffer", buffers), ("device", 1))
    }
    return {"counts": counters, "cleanup": clean, "uncaptured": 0}


def terminal():
    return {
        "schema": "rvc-q01-progress/1",
        "sequence": 321,
        "arm": "comparison",
        "stage": "complete",
        "case": "none",
        "last_event": "none",
        "counts": dict.fromkeys(EVENTS, 0),
        "uncaptured": 0,
        "primary": None,
        "cleanup": {k: {"attempt": 0, "success": 0, "failed": 0} for k in CLEANUP},
        "finished": {"rb": arm(7, 8, 1, 37), "c": arm(9, 8, 1, 47), "shared": arm(17, 11, 3, 90)},
    }


class DiagnosticTests(unittest.TestCase):
    def test_exact_q01(self):
        progress = sanitize_progress(terminal())
        verify_success(progress)
        self.assertEqual(sum(v["counts"]["dispatch"] for v in progress["finished"].values()), 33)
        self.assertEqual(sum(v["counts"]["copy"] for v in progress["finished"].values()), 132)
        self.assertEqual(sum(v["counts"]["new"] for v in progress["finished"].values()), 27)
        self.assertEqual(sum(v["counts"]["encoder"] for v in progress["finished"].values()), 33)
        self.assertEqual(sum(v["counts"]["write"] for v in progress["finished"].values()), 174)

    def test_tamper_counts(self):
        for arm_name in ("rb", "c", "shared"):
            for key in (
                "pipeline",
                "dispatch",
                "map",
                "copy",
                "submit",
                "destroy",
                "write",
                "encoder",
            ):
                for value in (0, 4096):
                    with self.subTest(arm=arm_name, key=key, value=value):
                        p = terminal()
                        p["finished"][arm_name]["counts"][key] = value
                        with self.assertRaisesRegex(ValueError, "trace_counts"):
                            verify_success(sanitize_progress(p))

    def test_comparison_has_no_native_activity(self):
        for key in EVENTS:
            with self.subTest(event=key):
                p = terminal()
                p["counts"][key] = 1
                with self.assertRaisesRegex(ValueError, "trace_counts"):
                    verify_success(sanitize_progress(p))
        p = terminal()
        p["uncaptured"] = 1
        with self.assertRaisesRegex(ValueError, "trace_counts"):
            verify_success(sanitize_progress(p))
        p = terminal()
        p["cleanup"]["device"] = {"attempt": 1, "success": 1, "failed": 0}
        with self.assertRaisesRegex(ValueError, "incomplete_trace"):
            verify_success(sanitize_progress(p))
        for key, val in (("last_event", "dispatch"), ("case", "rb_valid")):
            with self.subTest(key=key):
                p = terminal()
                p[key] = val
                with self.assertRaisesRegex(ValueError, "progress_schema"):
                    verify_success(sanitize_progress(p))

    def test_failed_cleanup_is_not_success(self):
        p = terminal()
        p["finished"]["c"]["cleanup"]["buffer"].update(success=7, failed=1)
        with self.assertRaisesRegex(ValueError, "incomplete_trace"):
            verify_success(sanitize_progress(p))

    def test_private_data_rejected(self):
        for key, value in (
            ("message", "private stack secret"),
            ("arm", "private adapter name"),
            ("stage", "private trace"),
            ("case", "private user data"),
            ("sequence", True),
            ("uncaptured", 4097),
        ):
            with self.subTest(key=key):
                p = terminal()
                p[key] = value
                with self.assertRaisesRegex(ValueError, "progress_schema"):
                    sanitize_progress(p)

    def test_primary_and_partial_cleanup(self):
        p = terminal()
        p.update(
            arm="shared",
            stage="cleanup",
            case="c_bad_cursor",
            primary={
                "arm": "shared",
                "stage": "map",
                "case": "c_bad_cursor",
                "class": "OperationError",
                "category": "exception",
                "code": "unclassified",
            },
        )
        p["cleanup"]["buffer"] = {"attempt": 4, "success": 3, "failed": 1}
        stored = sanitize_progress(p)
        self.assertEqual(stored["primary"]["stage"], "map")
        self.assertEqual(stored["cleanup"]["buffer"]["failed"], 1)
        self.assertNotIn("private", json.dumps(stored))
        with self.assertRaisesRegex(ValueError, "progress_schema"):
            verify_success(stored)
        p["primary"]["message"] = "sensitive"
        with self.assertRaisesRegex(ValueError, "progress_schema"):
            sanitize_progress(p)

    def test_public_exception_allowlist(self):
        safe = public_exception(ValueError("hybrid_ds_magnitude"), stage="python_comparison")
        self.assertEqual(safe["code"], "hybrid_ds_magnitude")
        secret = public_exception(RuntimeError("user payload and token"), stage="native")
        self.assertEqual(secret["code"], "unclassified")
        self.assertNotIn("token", json.dumps(secret))


if __name__ == "__main__":
    unittest.main()
