"""Validate the frozen factual hybrid matrix, not product execution or Auto eligibility.

The independent historical F9 reports are source evidence. This gate proves that a
sanitized transcription has no missing/extra rows, imported results from another
series, altered facts, or fictitious promotion. It cannot substitute for unrun
Worker, cold, memory, or resource-budget qualification.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import statistics
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
ROSTER = HERE / "rust_max_hybrid_roster.json"
CORPUS = HERE / "rust_max_hybrid_corpus.json"
ROSTER_SHA = "245a9340081c5efa610615597850ebe70aa9cffa745f78a1b8148b07629ddb91"
CORPUS_SHA = "89d1cb75b8d3baaa1b2a68fc1dcdbbe25c15a44de799736c1c0727be5ca8aca5"
NEGATIVES = (
    "missing",
    "duplicate",
    "extra",
    "terminal_only",
    "false_auto",
    "wrong_series",
    "wrong_ratio",
    "nonfinite",
    "false_memory",
    "false_cold",
    "false_refusal",
    "wrong_manifest",
    "adaptive_conflation",
    "wrong_qualification",
    "terminal_only_counters",
    "wrong_memory_absolute",
    "wrong_cold_contrast",
    "wrong_artifact",
    "wrong_dto",
    "source_mutation",
    "junit_missing",
    "junit_extra",
    "junit_duplicate",
    "junit_failure",
    "junit_skip",
    "junit_wrong_class",
)
CLASS = "tests.performance.test_rust_max_hybrid_matrix"
HISTORICAL_ROSTER = HERE / "rust_max_hybrid_functional_roster.json"
HISTORICAL_CORPUS = HERE / "rust_max_hybrid_functional_corpus.json"
HISTORICAL_ROSTER_SHA = "05bc88628a351e4d5d63801377f037a179f60590bcd2a15bfe672c78aae1bc63"
HISTORICAL_CORPUS_SHA = "839d73d8d01b0c55475fa81ee6884df37578ca7bcfc88bce3bde63d722fb2524"
HISTORICAL_NEGATIVES = (
    "missing_record",
    "extra_record",
    "false_qualification",
    "wrong_category",
    "missing_cde",
    "forged_cde",
    "wrong_pin",
)


def require(condition: bool, label: str) -> None:
    if not condition:
        raise ValueError(label)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique_dict(items: list[tuple]) -> dict:
    data = dict(items)
    require(len(data) == len(items), "duplicate JSON key")
    return data


def read_json(path: Path) -> dict:
    def reject_constant(value: str) -> None:
        raise ValueError(f"nonfinite: {value}")

    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=unique_dict,
        parse_constant=reject_constant,
    )


def validate_roster(roster: dict, root: Path = ROOT) -> None:
    require(roster["schema"] == 1, "roster schema")
    require(roster["counts"] == {"box": 24, "point": 9, "vant": 2, "ring": 27}, "counts")
    ids = roster["ids"]
    require(len(ids) == len(set(ids)) == 62, "roster identity")
    require(dict(Counter(k.split(":")[0] for k in ids)) == roster["counts"], "series counts")
    for spec in roster["sources"].values():
        path = root / spec["path"]
        require(digest(path) == spec["sha256"], f"source mutation: {spec['path']}")


def check_memory(memory: dict) -> None:
    peaks = memory["pair_peaks_bytes"]
    require(len(peaks) == 5 and memory["whole_leaf_barriers_verified"], "memory pair/barriers")
    for engine in ("python", "rust_wasm"):
        values = sorted(p[engine] for p in peaks)
        require(all(type(v) is int and v > 0 for v in values), "invalid absolute peak")
        require(
            memory["absolute_bytes"][engine]
            == {
                "median_peak_bytes": values[2],
                "iqr_peak_bytes": values[3] - values[1],
                "max_peak_bytes": values[-1],
                "min_peak_bytes": values[0],
            },
            "absolute peak summary mismatch",
        )
    ratios = sorted(p["rust_wasm"] / p["python"] for p in peaks)
    require(
        abs(statistics.median(ratios) - memory["ratio_rust_python"]) < 0.000001,
        "memory ratio mismatch",
    )
    require(abs(ratios[3] - ratios[1] - memory["iqr"]) < 0.000001, "memory dispersal mismatch")


def check_counters(record: dict) -> None:
    pairs = record["pair_counters"]
    require(len(pairs) == 5, "missing pair counter evidence")
    name = record["profile"]
    for pair in pairs:
        stages = pair["rust_wasm"] if "rust_wasm" in pair else pair

        def positive(stage: str, key: str) -> bool:
            return any(k.split("/")[-1] == stage and v.get(key, 0) > 0 for k, v in stages.items())

        for counters in stages.values():
            require(all(type(v) is int and v >= 0 for v in counters.values()), "invalid counter")
        if "uniform" in name:
            require(positive("howard", "rust_howard_solves"), "missing Howard principal")
            if record["series"] == "box":
                require(
                    positive("transport", "rust_transport_tables"), "missing transport principal"
                )
            else:
                require(positive("transport", "rust_advance_calls"), "missing transport principal")
                require(positive("terminal_evaluation", "rust_terminal_rows"), "missing terminal")
        elif "adaptive" in name:
            require(
                positive("adaptive_refinement", "rust_advance_calls")
                and positive("adaptive_refinement", "rust_howard_solves"),
                "missing adaptive principal",
            )
            if record["series"] == "point":
                require(positive("terminal_evaluation", "rust_terminal_rows"), "missing terminal")
        elif "direct" in name:
            stage = "actor_direct" if record["series"] == "point" else "direct_gpi"
            require(positive(stage, "rust_actor_vjp_rows"), "missing direct principal")
            if record["series"] == "point":
                require(positive(stage, "rust_terminal_rows"), "missing concurrent direct terminal")
        elif "gpi" in name:
            require(positive("gpi", "rust_rk4_rows"), "missing GPI principal")
            if record["series"] == "point":
                require(positive("gpi", "rust_terminal_rows"), "missing concurrent GPI terminal")
        elif "refit" in name:
            require(
                positive("actor_refine", "rust_actor_mlp_vjp_rows")
                and positive("actor_refine", "rust_terminal_rows"),
                "missing refit principal+terminal",
            )
        else:
            require(positive("critic_vi", "rust_vi_rows"), "missing VI principal")
            if record["series"] == "point":
                require(
                    positive("critic_vi", "rust_terminal_rows"), "missing concurrent VI terminal"
                )


def validate_corpus(roster: dict, corpus: dict, reference: dict) -> None:
    """Reference is the pinned, F9-reviewed transcription, not a product oracle."""
    require(
        set(corpus)
        == {
            "schema",
            "manifest",
            "records",
            "gaps",
            "evidence_pins",
            "functional_summary",
            "cold_incremental",
        },
        "corpus fields",
    )
    require(corpus["schema"] == 1, "corpus schema")
    require(corpus["manifest"] == roster["manifest"], "manifest identity")
    records = corpus["records"]
    require(set(records) == set(roster["ids"]), "missing/extra records")
    require(set(corpus["gaps"]) == set(roster["gaps"]), "missing/extra gaps")
    require(corpus["evidence_pins"] == reference["evidence_pins"], "artifact pin mismatch")
    require(
        corpus["functional_summary"] == reference["functional_summary"], "functional pin mismatch"
    )
    cold = corpus["cold_incremental"]
    require(
        cold["contrast"] == "Rust A/Rust B; not Python/Rust"
        and cold["qualification"] == "not_qualified",
        "false cold contrast",
    )
    require(cold == reference["cold_incremental"], "cold evidence mismatch")
    for key, record in records.items():
        require(key == f"{record['series']}:{record['profile']}", "record identity")
        require(record["auto"] == "preserve_existing", "false automatic promotion")
        require(
            record["qualification"] == "not_qualified" and bool(record["qualification_reason"]),
            "false qualification",
        )
        if "adaptive" in record["profile"]:
            solution = record["solution"]
            require(
                (
                    solution["status"],
                    solution["result"],
                    solution["stop"],
                    solution["policy"],
                    solution["indicator"],
                )
                == ("partial", "inconclusive", "refinement_limit", "converged", "not_converged"),
                "adaptive result conflation",
            )
        require(record["source_pin"] in corpus["evidence_pins"], "missing artifact pin")
        if record["pair_counters"] is not None:
            check_counters(record)
        if record["science"] in ("paired_pass", "functional_pass", "retest_pass"):
            require(record["principal"] == "rust_verified", "terminal-only or missing principal")
            require(
                record["engines"]
                == {"python": "python_verified", "rust": "rust_hybrid_principal_verified"},
                "engine attribution",
            )
        if record["science"] in ("typed_refusal", "offline_roster_pass"):
            require(record["principal"] == record["terminal"] == "not_applicable", "false refusal")
        if record["series"] in ("box", "point", "vant"):
            t = record["timing"]
            require(t["pairs"] == 5, "pair count")
            require(0 < t["minimum"] <= t["median"] <= t["maximum"], "timing bounds")
            require(t["iqr"] >= 0 and t["iqr"] <= t["maximum"] - t["minimum"] + 1e-8, "dispersion")
            require(0 <= t["above_1_5"] <= 5, "threshold count")
        else:
            require(record["timing"] is None, "functional series has no timing")
        require(record["cold"]["status"] == "NE", "cold qualifier not demonstrated")
        require(record["rss_pss"]["status"] != "measured", "invented RSS/PSS")
        if record["cgroup"]["status"] == "measured":
            require(
                record["cgroup"]["metric"] == "whole exclusive leaf cgroup v2 lifetime memory.peak",
                "wrong memory attribution",
            )
            require(record["cgroup"]["pairs"] == 5, "memory pair count")
            check_memory(record["cgroup"])
        require(record == reference["records"][key], f"transcription mismatch: {key}")
    require(corpus["gaps"] == reference["gaps"], "gap disposition mismatch")


def historical_ids(roster: dict) -> set[str]:
    return {
        f"historical:{group}:{name}" for group, names in roster["groups"].items() for name in names
    }


def validate_historical(roster: dict, corpus: dict, reference: dict) -> None:
    require(
        digest(ROOT / roster["workflow_path"]) == roster["workflow_sha256"],
        "historical workflow source",
    )
    require(roster["run"] == corpus["run"] == 51132373958, "historical run identity")
    require(roster["pin"] == corpus["pin"], "historical pin")
    counts = {"literal": 39, "point": 33, "cde": 55, "gaps": 5}
    require({k: len(v) for k, v in roster["groups"].items()} == counts, "historical roster sizes")
    for group, names in roster["groups"].items():
        require(len(names) == len(set(names)), "historical duplicate")
        require(
            all(len(n) == 64 and all(c in "0123456789abcdef" for c in n) for n in names),
            "historical pseudonym",
        )
        calculated = hashlib.sha256(("\n".join(sorted(names)) + "\n").encode()).hexdigest()
        require(calculated == roster["roster_sha256"][group], "historical roster digest")
    require(set(corpus["records"]) == historical_ids(roster), "historical missing/extra")
    require(set(corpus["cde_records"]) == set(roster["cde_ids"]), "historical CDE missing/extra")
    require(len(roster["cde_ids"]) == 39, "historical CDE count")
    for key, record in corpus["records"].items():
        require(
            record["qualification"] == "not_qualified" and record["timing"] is None,
            "historical false qualification",
        )
        require(record["science"] == "historical_test_pass", "historical science changed")
        require(
            key == f"historical:{record['group']}:{record['pseudonym']}",
            "historical record identity",
        )
        require(record == reference["records"][key], "historical record mismatch")
    families = Counter()
    for key, record in corpus["cde_records"].items():
        require(
            record["qualification"] == "not_qualified" and record["timing"] is None,
            "CDE false qualification",
        )
        require(record["scientific_validator"] == "passed", "CDE invalid")
        require(key == f"historical-cde:{record['family']}:{record['case']}", "CDE record identity")
        families[record["family"]] += 1
        require(record == reference["cde_records"][key], "CDE record mismatch")
    require(dict(families) == {"C": 9, "D": 15, "E": 15}, "CDE counts")


def expected_names(roster: dict) -> set[str]:
    historical = read_json(HISTORICAL_ROSTER)
    return (
        {f"test_rust_max_hybrid_matrix_historical[{key}]" for key in historical_ids(historical)}
        | {f"test_rust_max_hybrid_matrix_historical_cde[{key}]" for key in historical["cde_ids"]}
        | {
            f"test_rust_max_hybrid_matrix_historical_negative[{key}]"
            for key in HISTORICAL_NEGATIVES
        }
        | {"test_rust_max_hybrid_matrix_historical_pin"}
        | {f"test_rust_max_hybrid_matrix_profile[{key}]" for key in roster["ids"]}
        | {f"test_rust_max_hybrid_matrix_negative[{key}]" for key in NEGATIVES}
        | {"test_rust_max_hybrid_matrix_source_and_corpus"}
    )


def validate_junit(root: ET.Element, roster: dict) -> None:
    cases = root.findall(".//testcase")
    actual = [case.get("name") for case in cases]
    require(len(actual) == len(set(actual)), "JUnit duplicate")
    require(set(actual) == expected_names(roster), "JUnit missing/extra")
    for case in cases:
        require(case.get("classname") == CLASS, "JUnit wrong class")
        require(
            not any(case.find(tag) is not None for tag in ("failure", "error", "skipped")),
            "JUnit not passed",
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--roster", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--junit", type=Path, required=True)
    args = parser.parse_args()
    require(digest(args.roster) == ROSTER_SHA, "roster digest")
    require(digest(CORPUS) == CORPUS_SHA, "reference digest")
    roster = read_json(args.roster)
    validate_roster(roster)
    corpus = read_json(args.corpus)
    validate_corpus(roster, corpus, read_json(CORPUS))
    require(
        digest(HISTORICAL_ROSTER) == HISTORICAL_ROSTER_SHA
        and digest(HISTORICAL_CORPUS) == HISTORICAL_CORPUS_SHA,
        "historical frozen digest",
    )
    validate_historical(
        read_json(HISTORICAL_ROSTER), read_json(HISTORICAL_CORPUS), read_json(HISTORICAL_CORPUS)
    )
    validate_junit(ET.parse(args.junit).getroot(), roster)
    print(
        f"MAX17A factual transcription: {len(roster['ids'])} profiles and "
        f"{len(expected_names(roster))} exact passing tests; no Auto qualification"
    )


if __name__ == "__main__":
    main()
