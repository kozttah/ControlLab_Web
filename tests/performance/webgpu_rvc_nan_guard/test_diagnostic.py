"""Offline strict-schema evidence tests and JS/Python cross-check."""

import copy
import json
from pathlib import Path
import subprocess
import unittest

from diagnostic import (
    EVENTS,
    public_exception,
    sanitize_progress,
    verify_observation,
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
        packet["mode"]: packet
        for line in result.stdout.splitlines()
        if line.startswith("{")
        for packet in (json.loads(line),)
    }


class DiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packets = packets()

    def packet(self, mode):
        p = copy.deepcopy(self.packets[mode])
        return p["worker_ok"], p["progress"]

    def test_exact_observation_profiles(self):
        expected = {
            "compliant": "stock_c_refusal_compliant",
            "missing_flag_sentinel": "missing_progress_with_vi_sentinel",
            "missing_flag_no_write": "missing_progress_without_output_write",
            "other_pr": "unexpected_control_readback",
            "ctl": "unexpected_control_readback",
            "output": "unexpected_output_write",
            "raw_flag": "unexpected_control_readback",
        }
        self.assertEqual(len(self.packets), 9)
        for mode, tag in expected.items():
            with self.subTest(mode=mode):
                ok, p = self.packet(mode)
                clean = sanitize_progress(p)
                self.assertEqual(
                    verify_observation(clean, worker_ok=ok),
                    {
                        "diagnostic_complete": True,
                        "scientific_case_compliant": mode == "compliant",
                        "diagnosis": tag,
                    },
                )
                serialized = json.dumps(clean)
                self.assertNotIn("2143289344", serialized)
                self.assertNotIn("3735928559", serialized)
                self.assertNotIn("PRIVATE", serialized)

    def test_map_and_input_are_not_trusted_on_mismatch(self):
        for mode, tag in (
            ("wrong_map", "guard_identity"),
            ("wrong_upload", "guard_input"),
        ):
            with self.subTest(mode=mode):
                ok, p = self.packet(mode)
                with self.assertRaisesRegex(ValueError, tag):
                    verify_observation(sanitize_progress(p), worker_ok=ok)

    def test_reject_every_tampered_native_event(self):
        for key in EVENTS:
            for value in (0, 4096):
                ok, p = self.packet("missing_flag_sentinel")
                if value == p["counts"][key]:
                    continue
                with self.subTest(key=key, value=value):
                    p["counts"][key] = p["finished"]["c"]["counts"][key] = value
                    with self.assertRaisesRegex(ValueError, "trace_counts"):
                        verify_observation(sanitize_progress(p), worker_ok=ok)
        ok, p = self.packet("compliant")
        p["counts"]["write"] += 1
        with self.assertRaisesRegex(ValueError, "incomplete_trace"):
            verify_observation(sanitize_progress(p), worker_ok=ok)

    def test_cleanup_and_uncaptured(self):
        for key in ("scope", "buffer", "device"):
            ok, p = self.packet("missing_flag_sentinel")
            for target in (p, p["finished"]["c"]):
                item = target["cleanup"][key]
                item["failed"] += 1
                item["success"] -= 1
            with self.assertRaisesRegex(ValueError, "incomplete_trace"):
                verify_observation(sanitize_progress(p), worker_ok=ok)
        ok, p = self.packet("compliant")
        p["uncaptured"] = p["finished"]["c"]["uncaptured"] = 1
        with self.assertRaisesRegex(ValueError, "trace_counts"):
            verify_observation(sanitize_progress(p), worker_ok=ok)

    def test_observation_payload_and_inconsistent_values_rejected(self):
        for key, value in (
            ("raw_nan_bits", 2143289344),
            ("raw_pr4", 3735928559),
            ("score_bytes", "private"),
            ("pr4_class", "private"),
            ("score_unchanged", 1),
            ("guard_zero_all64", "true"),
            ("other_pr_mismatch_count", 56),
            ("ctl_mismatch_count", 69),
            ("pr4_matches_expected", True),
            ("control_ok", True),
            ("score_unchanged", True),
            ("guard_unchanged", True),
            ("other_pr_unchanged", False),
            ("ctl_unchanged", False),
            ("uploaded_count_is_nan", False),
        ):
            with self.subTest(key=key, value=value):
                _, p = self.packet("missing_flag_sentinel")
                p["guard"][key] = value
                with self.assertRaisesRegex(ValueError, "progress_schema"):
                    sanitize_progress(p)

    def test_wrong_arm_and_result(self):
        _, p = self.packet("missing_flag_sentinel")
        p["finished"]["shared"] = copy.deepcopy(p["finished"]["c"])
        with self.assertRaisesRegex(ValueError, "progress_schema"):
            sanitize_progress(p)
        ok, p = self.packet("missing_flag_sentinel")
        with self.assertRaisesRegex(ValueError, "guard_inconsistent"):
            verify_observation(sanitize_progress(p), worker_ok=not ok)
        p["primary"]["code"] = "no_write"
        with self.assertRaisesRegex(ValueError, "progress_schema"):
            verify_observation(sanitize_progress(p), worker_ok=ok)

    def test_public_exception_exact_allowlist(self):
        self.assertEqual(
            public_exception(ValueError("guard_identity"), stage="native")["code"], "guard_identity"
        )
        secret = public_exception(RuntimeError("secret user payload"), stage="native")
        self.assertEqual(secret["code"], "unclassified")
        self.assertNotIn("secret", json.dumps(secret))


if __name__ == "__main__":
    unittest.main()
