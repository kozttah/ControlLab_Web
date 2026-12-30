"""Offline strict-schema and JS/Python cross-check; no GPU execution."""

import copy
import json
from pathlib import Path
import subprocess
import unittest

from candidate_overlay import build
from diagnostic import EVENTS, public_exception, sanitize_progress, verify_arm, verify_observation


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

    def test_exact_both_arms_and_comparison(self):
        ok, p = self.packet("compliant")
        clean = sanitize_progress(p)
        self.assertEqual(
            verify_observation(clean, worker_ok=ok),
            {
                "diagnostic_complete": True,
                "scientific_case_compliant": True,
                "diagnosis": "corrected_both_refusal_bitwise",
            },
        )
        self.assertEqual(set(clean["finished"]), {"c", "shared"})
        self.assertEqual(sum(row["counts"]["dispatch"] for row in clean["finished"].values()), 2)
        self.assertEqual(sum(row["counts"]["new"] for row in clean["finished"].values()), 19)
        self.assertEqual(sum(row["counts"]["write"] for row in clean["finished"].values()), 17)
        self.assertTrue(
            all(verify_arm(clean, a)["scientific_case_compliant"] for a in ("c", "shared"))
        )
        serialized = json.dumps(clean)
        for forbidden in ("2143289344", "3735928559", "PRIVATE"):
            self.assertNotIn(forbidden, serialized)

    def test_failure_observations_and_fail_fast(self):
        expected = {
            "missing_flag_sentinel": "missing_progress_with_vi_sentinel",
            "missing_flag_no_write": "missing_progress_without_output_write",
            "other_pr": "unexpected_control_readback",
            "ctl": "unexpected_control_readback",
            "output": "unexpected_output_write",
            "raw_flag": "unexpected_control_readback",
            "shared_missing_flag": "missing_progress_with_vi_sentinel",
        }
        self.assertEqual(len(self.packets), 10)
        for mode, tag in expected.items():
            with self.subTest(mode=mode):
                ok, p = self.packet(mode)
                clean = sanitize_progress(p)
                failed = "shared" if mode == "shared_missing_flag" else "c"
                self.assertEqual(
                    verify_arm(clean, failed),
                    {
                        "diagnostic_complete": True,
                        "scientific_case_compliant": False,
                        "diagnosis": tag,
                    },
                )
                if failed == "c":
                    self.assertEqual(set(clean["finished"]), {"c"})
                else:
                    self.assertTrue(verify_arm(clean, "c")["scientific_case_compliant"])
                with self.assertRaisesRegex(ValueError, "progress_schema"):
                    verify_observation(clean, worker_ok=ok)

    def test_map_and_input_mismatch_not_trusted(self):
        for mode, tag in (("wrong_map", "guard_identity"), ("wrong_upload", "guard_input")):
            with self.subTest(mode=mode):
                _, p = self.packet(mode)
                with self.assertRaisesRegex(ValueError, tag):
                    verify_arm(sanitize_progress(p), "c")

    def test_reject_every_tampered_native_event(self):
        for arm in ("c", "shared"):
            for key in EVENTS:
                for value in (0, 4096):
                    ok, p = self.packet("compliant")
                    if value == p["finished"][arm]["counts"][key]:
                        continue
                    with self.subTest(arm=arm, key=key, value=value):
                        p["finished"][arm]["counts"][key] = value
                        with self.assertRaisesRegex(ValueError, "trace_counts"):
                            verify_observation(sanitize_progress(p), worker_ok=ok)

    def test_cleanup_and_comparison_native_absence(self):
        for arm in ("c", "shared"):
            for key in ("scope", "buffer", "device"):
                ok, p = self.packet("compliant")
                item = p["finished"][arm]["cleanup"][key]
                item["failed"] += 1
                item["success"] -= 1
                with self.assertRaisesRegex(ValueError, "incomplete_trace"):
                    verify_observation(sanitize_progress(p), worker_ok=ok)
        ok, p = self.packet("compliant")
        p["finished"]["shared"]["uncaptured"] = 1
        with self.assertRaisesRegex(ValueError, "trace_counts"):
            verify_observation(sanitize_progress(p), worker_ok=ok)
        for key in EVENTS:
            ok, p = self.packet("compliant")
            p["counts"][key] = 1
            with self.assertRaisesRegex(ValueError, "trace_counts"):
                verify_observation(sanitize_progress(p), worker_ok=ok)

    def test_observation_payload_and_inconsistency(self):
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

    def test_comparison_receipt_fails_closed(self):
        _, p = self.packet("compliant")
        p["comparison"]["shared_sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "progress_schema"):
            sanitize_progress(p)
        p["comparison"]["bitwise_equal"] = False
        p["stage"] = "phase_compare"
        p["primary"] = {
            "arm": "comparison",
            "case": "none",
            "stage": "phase_compare",
            "class": "Error",
            "category": "invariant",
            "code": "bitwise_c_nan_count",
        }
        self.assertEqual(
            verify_observation(sanitize_progress(p), worker_ok=False),
            {
                "diagnostic_complete": True,
                "scientific_case_compliant": False,
                "diagnosis": "corrected_readback_disagreement",
            },
        )
        with self.assertRaisesRegex(ValueError, "guard_inconsistent"):
            verify_observation(sanitize_progress(p), worker_ok=True)

    def test_public_exception_and_overlay_reject(self):
        self.assertEqual(
            public_exception(ValueError("guard_identity"), stage="native")["code"], "guard_identity"
        )
        secret = public_exception(RuntimeError("secret user payload"), stage="native")
        self.assertEqual(secret["code"], "unclassified")
        self.assertNotIn("secret", json.dumps(secret))
        for role in ("c", "shared"):
            with self.assertRaisesRegex(ValueError, "overlay_old_pin"):
                build(role, b"invalid")
        with self.assertRaisesRegex(ValueError, "overlay_role"):
            build("rb", b"")


if __name__ == "__main__":
    unittest.main()
