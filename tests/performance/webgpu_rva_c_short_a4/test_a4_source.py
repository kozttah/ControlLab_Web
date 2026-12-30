"""Offline provenance regressions; no browser, Worker or native GPU."""

import pytest

import a4_source as sg


def test_historical_recipe_and_manifest():
    old = sg.base_identity()
    build = sg.historical_recipe()
    assert len(old) == 376
    for path, role in sg.a3.OVERLAYS.items():
        raw = sg.git("show", sg.BASE + ":" + path)
        corrected = build(role, raw)
        assert sg.sha(corrected) == old[path]
        assert len(corrected) - len(raw) == 43
        with pytest.raises(ValueError):
            build(role, corrected)
    assert sg.verify(environment=False, history=False)["paths"] == 397


def test_new_gate_disallows_wrong_base_and_pin(monkeypatch):
    monkeypatch.setattr(sg, "BASE_TREE", "0" * 40)
    with pytest.raises(ValueError, match="base_tree"):
        sg.verify(environment=False, history=False)


def test_new_gate_rejects_changed_guard(monkeypatch):
    build = sg.historical_recipe()
    monkeypatch.setattr(sg, "historical_recipe", lambda: lambda role, raw: build(role, raw) + b"x")
    with pytest.raises(ValueError, match="base_or_overlay_exact"):
        sg.verify(environment=False, history=False)


def test_node_historical_expectations_exact():
    import node_gate as node

    for name, pin in node.PINNED.items():
        raw = (node.F7 / name).read_bytes()
        assert sg.sha(raw) == pin
        adapted = node.overlay_expectation(name, raw)
        assert adapted != raw
        with pytest.raises(ValueError, match="historical_test_pin"):
            node.overlay_expectation(name, raw + b" ")
