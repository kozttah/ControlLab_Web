"""MAX17A factual audit of already independently verified historical reports."""

from copy import deepcopy
import xml.etree.ElementTree as ET

import pytest

from tests.performance import check_rust_max_hybrid_matrix as gate

ROSTER = gate.read_json(gate.ROSTER)
CORPUS = gate.read_json(gate.CORPUS)


def rows(source):
    path = gate.ROOT / ROSTER["sources"][source]["path"]
    return [
        [item.strip() for item in line.strip("|").split("|")]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("|")
    ]


def number(text):
    return float(text.replace(",", "."))


POINT_LABELS = {
    "uniform-1d": "Malha uniforme 1D",
    "adaptive-local-2d": "Malha adaptativa local 2D",
    "vi-gn-off": "VI, crítico sem GN",
    "vi-gn-on": "VI, crítico com GN",
    "refit-rb": "Refit ator R+B",
    "gpi-gn-off": "GPI convencional sem GN",
    "gpi-gn-on": "GPI convencional com GN",
    "direct-b1": "GPI direta B1",
    "direct-b5": "GPI direta B5",
}


@pytest.mark.parametrize("key", ROSTER["ids"], ids=ROSTER["ids"])
def test_rust_max_hybrid_matrix_profile(key):
    record = CORPUS["records"][key]
    name = record["profile"]
    series = record["series"]
    if series == "box":
        (row,) = [r for r in rows("box") if r[0] == f"`{name}`" and len(r) == 6]
        vals = row[1:]
        assert record["run"] == 51142215672
        assert record["terminal"] == "not_applicable"
    elif series == "point":
        (row,) = [r for r in rows("point") if r[0] == POINT_LABELS[name] and len(r) == 8]
        lo, hi = row[5].split("–")
        vals = [row[3], row[4], lo, hi, row[-1]]
        assert record["run"] == 51225621957
        assert record["terminal"] == "rust_verified"
        if name in ("vi-gn-off", "vi-gn-on", "adaptive-local-2d"):
            ratio, iqr, run = {
                "vi-gn-off": (1.003575957, 0.010630293, 51248209251),
                "vi-gn-on": (1.001757725, 0.002913886, 51248209251),
                "adaptive-local-2d": (1.005628, 0.001736, 51238679485),
            }[name]
            memory = record["cgroup"]
            assert (memory["ratio_rust_python"], memory["iqr"], memory["run"]) == (ratio, iqr, run)
            assert memory["status"] == "measured"
        elif name in ("refit-rb", "direct-b1", "direct-b5"):
            assert record["cgroup"]["status"] == "ND"
    elif series == "vant":
        label = "Desligado" if name == "gn-off" else "Ligado"
        (row,) = [r for r in rows("vant") if r[0] == label and len(r) == 11]
        vals = row[4:9]
        assert record["run"] == 51165464167
        assert record["terminal"] == "not_applicable"
    else:
        # Exact historical nodeids are frozen by the original independent workflow.
        source = gate.ROOT / ROSTER["sources"]["ring"]["path"]
        assert f'"{name}"' in source.read_text(encoding="utf-8")
        if "trim_cap_refused" in name:
            assert record["science"] == "typed_refusal"
        elif name == "test_offline_fixed_roster":
            assert record["science"] == "offline_roster_pass"
        elif "20d4-harmonic_vi" in name:
            source = gate.ROOT / ROSTER["sources"]["ring_retry"]["path"]
            profile = name.split("[")[1][:-1]
            if "frozen_refit" in name:
                profile += "-refit"
            assert f'"{profile}"' in source.read_text(encoding="utf-8")
            assert record["run"] == 51220346722
            assert record["science"] == "retest_pass"
        else:
            assert record["run"] == 51189959298
            assert record["science"] == "functional_pass"
        assert record["timing"] is None
        return
    assert record["timing"] == {
        "median": number(vals[0]),
        "iqr": number(vals[1]),
        "minimum": number(vals[2]),
        "maximum": number(vals[3]),
        "above_1_5": int(vals[4].split("/")[0]),
        "pairs": 5,
    }


def test_rust_max_hybrid_matrix_source_and_corpus():
    assert gate.digest(gate.ROSTER) == gate.ROSTER_SHA
    assert gate.digest(gate.CORPUS) == gate.CORPUS_SHA
    gate.validate_roster(ROSTER)
    gate.validate_corpus(ROSTER, CORPUS, CORPUS)
    box = [x for x in CORPUS["records"].values() if x["series"] == "box"]
    assert sum(r["timing"]["above_1_5"] for r in box) == 117
    assert sum(r["timing"]["median"] >= 3 for r in box) == 16
    assert sum(r["timing"]["median"] >= 10 for r in box) == 4
    ring = [x["science"] for x in CORPUS["records"].values() if x["series"] == "ring"]
    assert ring.count("typed_refusal") == 6 and ring.count("retest_pass") == 4
    assert ring.count("functional_pass") == 16 and ring.count("offline_roster_pass") == 1


def valid_junit():
    root = ET.Element("testsuite")
    for name in sorted(gate.expected_names(ROSTER)):
        ET.SubElement(root, "testcase", name=name, classname=gate.CLASS)
    return root


@pytest.mark.parametrize("mutation", gate.NEGATIVES, ids=gate.NEGATIVES)
def test_rust_max_hybrid_matrix_negative(mutation, tmp_path):
    corpus = deepcopy(CORPUS)
    key = "point:vi-gn-off"
    record = corpus["records"][key]
    if mutation.startswith("junit_"):
        root = valid_junit()
        first = root[0]
        if mutation == "junit_missing":
            root.remove(first)
        elif mutation == "junit_extra":
            ET.SubElement(root, "testcase", name="extra", classname=gate.CLASS)
        elif mutation == "junit_duplicate":
            root.append(deepcopy(first))
        elif mutation == "junit_failure":
            ET.SubElement(first, "failure")
        elif mutation == "junit_skip":
            ET.SubElement(first, "skipped")
        else:
            first.set("classname", "external")
        with pytest.raises(ValueError):
            gate.validate_junit(root, ROSTER)
        return
    if mutation == "source_mutation":
        altered = deepcopy(ROSTER)
        altered["sources"]["box"]["sha256"] = "0" * 64
        with pytest.raises(ValueError, match="source mutation"):
            gate.validate_roster(altered)
        return
    if mutation == "duplicate" or mutation == "nonfinite":
        path = tmp_path / "bad.json"
        path.write_text('{"a": 1, "a": 2}' if mutation == "duplicate" else '{"a": NaN}')
        with pytest.raises(ValueError):
            gate.read_json(path)
        return
    if mutation == "missing":
        del corpus["records"][key]
    elif mutation == "extra":
        corpus["records"]["invented"] = record
    elif mutation == "terminal_only":
        record["principal"] = "not_applicable"
    elif mutation == "false_auto":
        record["auto"] = "rust"
    elif mutation == "wrong_series":
        record["run"] = 51142215672
    elif mutation == "wrong_ratio":
        record["timing"]["median"] = 7.8
    elif mutation == "false_memory":
        record["rss_pss"]["status"] = "measured"
    elif mutation == "false_cold":
        record["cold"]["status"] = "measured"
    elif mutation == "false_refusal":
        record["science"] = "typed_refusal"
    elif mutation == "adaptive_conflation":
        corpus["records"]["box:adaptive-local-2d"]["solution"]["indicator"] = "converged"
    elif mutation == "wrong_qualification":
        record["qualification"] = "qualified"
    elif mutation == "terminal_only_counters":
        record["pair_counters"][0]["critic_vi"]["rust_vi_rows"] = 0
    elif mutation == "wrong_memory_absolute":
        record["cgroup"]["absolute_bytes"]["python"]["median_peak_bytes"] -= 4096
    elif mutation == "wrong_cold_contrast":
        corpus["cold_incremental"]["contrast"] = "Python/Rust"
    elif mutation == "wrong_artifact":
        corpus["evidence_pins"]["point"]["artifact_id"] = 0
    elif mutation == "wrong_dto":
        record["dto"]["sha256"] = corpus["records"]["point:vi-gn-on"]["dto"]["sha256"]
    elif mutation == "wrong_manifest":
        corpus["manifest"] = "0" * 64
    else:
        pytest.fail(f"unhandled mutation {mutation}")
    with pytest.raises(ValueError):
        gate.validate_corpus(ROSTER, corpus, CORPUS)


HIST_ROSTER = gate.read_json(gate.HISTORICAL_ROSTER)
HIST_CORPUS = gate.read_json(gate.HISTORICAL_CORPUS)


@pytest.mark.parametrize("key", sorted(gate.historical_ids(HIST_ROSTER)))
def test_rust_max_hybrid_matrix_historical(key):
    r = HIST_CORPUS["records"][key]
    assert r["science"] == "historical_test_pass"
    assert r["pseudonym"] in HIST_ROSTER["groups"][r["group"]]
    assert r["qualification"] == "not_qualified"
    assert r["timing"] is None


@pytest.mark.parametrize("key", HIST_ROSTER["cde_ids"])
def test_rust_max_hybrid_matrix_historical_cde(key):
    r = HIST_CORPUS["cde_records"][key]
    assert r["scientific_validator"] == "passed"
    assert r["qualification"] == "not_qualified"
    assert r["timing"] is None
    assert r["arms"]
    assert len(r["raw_sha256"]) == 64 and len(r["sidecar_sha256"]) == 64


def test_rust_max_hybrid_matrix_historical_pin():
    assert gate.digest(gate.HISTORICAL_ROSTER) == gate.HISTORICAL_ROSTER_SHA
    assert gate.digest(gate.HISTORICAL_CORPUS) == gate.HISTORICAL_CORPUS_SHA
    gate.validate_historical(HIST_ROSTER, HIST_CORPUS, HIST_CORPUS)
    categories = [r["category"] for r in HIST_CORPUS["records"].values()]
    assert categories.count("abi_capability_absence") == 28
    assert categories.count("resource_guard") == 4
    assert categories.count("persistence_replay") == 2
    assert categories.count("cancel_restart") == 8
    assert categories.count("analytic_oracle") == 7


@pytest.mark.parametrize("mutation", gate.HISTORICAL_NEGATIVES)
def test_rust_max_hybrid_matrix_historical_negative(mutation):
    corpus = deepcopy(HIST_CORPUS)
    key = next(iter(corpus["records"]))
    cde_key = next(iter(corpus["cde_records"]))
    if mutation == "missing_record":
        del corpus["records"][key]
    elif mutation == "extra_record":
        corpus["records"]["extra"] = corpus["records"][key]
    elif mutation == "false_qualification":
        corpus["records"][key]["qualification"] = "qualified"
    elif mutation == "wrong_category":
        corpus["records"][key]["category"] = "invented"
    elif mutation == "missing_cde":
        del corpus["cde_records"][cde_key]
    elif mutation == "forged_cde":
        corpus["cde_records"][cde_key]["scientific_validator"] = "not_run"
    elif mutation == "wrong_pin":
        corpus["pin"]["artifact_id"] = 0
    else:
        pytest.fail("Unhandled mutation")
    with pytest.raises(ValueError):
        gate.validate_historical(HIST_ROSTER, corpus, HIST_CORPUS)
