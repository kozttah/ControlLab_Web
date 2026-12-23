"""Freeze historical route decisions pending independent per-cell qualification.

Callbacks here are forbidden sentinels, not native execution witnesses.
The expected decisions are the documented prior policy, not a measured speedup.
"""

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.core.rpc import dispatch
from tests.unit.f1.test_rust_cov_rpc import forbidden, grid, meshless, req


# Historically admitted BOX routes remain available; no point/extra route gains
# automatic dispatch merely because the Worker supplies callable capabilities.
@pytest.mark.parametrize("kind", ["uniform", "adaptive"])
@pytest.mark.parametrize("point", [False, True])
@pytest.mark.parametrize("available", [False, True])
def test_max18a_grid_routes_frozen(kind, point, available):
    private = {
        "stages_attempted": True,
        "uniform_attempted": True,
        "adaptive_attempted": True,
    }
    if available:
        private.update(
            advance=forbidden,
            transport=forbidden,
            howard=forbidden,
            terminal_kernel=forbidden,
        )
    auto = resolve_kernel_route(
        "optimal_control.solve",
        "auto",
        grid_kind=kind,
        point_terminal=point,
        adapters=private,
    )
    explicit = resolve_kernel_route(
        "optimal_control.solve",
        "rust_wasm",
        grid_kind=kind,
        point_terminal=point,
        adapters=private,
    )
    assert auto.capabilities()["engine_effective"] == (
        "rust_wasm" if available and not point else "python"
    )
    assert not auto.force_unavailable
    assert explicit.capabilities()["engine_effective"] == ("rust_wasm" if available else "python")
    assert explicit.force_unavailable is not available
    assert not point or auto.fallback_reason == "auto_profile_not_promoted"


@pytest.mark.parametrize("point", [False, True])
@pytest.mark.parametrize("method", ["gpi", "direct_gpi", "harmonic_vi"])
@pytest.mark.parametrize("available", [False, True])
def test_max18a_training_frozen(point, method, available):
    private = {
        "stages_attempted": True,
        "point_gpi_attempted": True,
        "point_direct_gpi_attempted": True,
    }
    if available:
        group = dict(
            vi_fn=forbidden,
            domain_vi_fn=forbidden,
            vjp_fn=forbidden,
            network_forward=forbidden,
            network_vjp=forbidden,
            retained_rk4=True,
        )
        private.update(
            vi_fn=forbidden,
            vjp_fn=forbidden,
            rust_kernels=group,
            rust_gpi_kernels=group,
            rust_direct_gpi_kernels=group,
            terminal_kernel=forbidden,
        )

    def route(engine):
        return resolve_kernel_route(
            "optimal_control.meshless_train",
            engine,
            training_method=method,
            point_terminal=point,
            critic_only=method == "harmonic_vi",
            adapters=private,
        )

    auto, explicit = route("auto"), route("rust_wasm")
    historical_vi = not point and method == "harmonic_vi" and available
    assert auto.capabilities()["engine_effective"] == ("rust_wasm" if historical_vi else "python")
    assert not auto.force_unavailable
    assert explicit.capabilities()["engine_effective"] == ("rust_wasm" if available else "python")
    assert route("python").capabilities()["engine_effective"] == "python"
    assert auto.fallback_reason == (
        None
        if historical_vi
        else "wasm_unavailable"
        if not point and method == "harmonic_vi"
        else "auto_profile_not_promoted"
    )
    assert explicit.fallback_reason == (None if available else "wasm_unavailable")
    # BOX VI reports availability in the route, and the TRAIN RPC additionally
    # rejects an explicit Rust request that has no selected adapter.
    assert explicit.force_unavailable is (not available and (point or method != "harmonic_vi"))


@pytest.mark.parametrize(
    "operation", ["optimal_control.rollout", "optimal_control.meshless_diagnose"]
)
@pytest.mark.parametrize("point", [False, True])
def test_max18a_simulation_capability_does_not_promote(operation, point):
    private = {
        "stages_attempted": True,
        "sim_kernels": {"sim_fn": forbidden},
        "terminal_kernel": forbidden,
    }
    auto = resolve_kernel_route(operation, "auto", point_terminal=point, adapters=private)
    explicit = resolve_kernel_route(operation, "rust_wasm", point_terminal=point, adapters=private)
    assert auto.capabilities()["engine_effective"] == "python"
    assert auto.fallback_reason == "auto_profile_not_promoted"
    assert explicit.stage_adapter("sim_kernels") is private["sim_kernels"]


@pytest.mark.parametrize(
    "operation,problem", [("prepare", grid()), ("meshless_prepare", meshless())]
)
@pytest.mark.parametrize("selection", ["omitted", None, "auto", "python"])
def test_max18a_legacy_selection_without_abi(operation, problem, selection):
    payload = {"problem": problem}
    if selection != "omitted":
        payload["engine"] = selection
    r = dispatch(req(operation, **payload))
    assert r["error"] is None
    cap = r["result"]["engine_capabilities"]
    assert cap["engine_effective"] == "python"
    assert cap["engine_requested"] == ("python" if selection in ("omitted", None) else selection)


@pytest.mark.parametrize(
    "operation,problem", [("prepare", grid()), ("meshless_prepare", meshless())]
)
@pytest.mark.parametrize(
    "claim", ["qualified_profile", "hardware_fingerprint", "rust_terminal_rows"]
)
def test_max18a_serialized_claim_cannot_authorize_profile(operation, problem, claim):
    response = dispatch(req(operation, problem=problem, engine="auto", **{claim: True}))
    assert response["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("selection", ["auto", "rust_wasm", "python"])
def test_max18a_saved_engine_is_not_new_qualification(selection):
    from control_lab.io.meshless import export_meshless_ctrlab, load_meshless_ctrlab
    from control_lab.io.optimal_control import (
        export_optimal_control_ctrlab,
        load_optimal_control_ctrlab,
    )

    cases = [
        ("prepare", grid(), export_optimal_control_ctrlab, load_optimal_control_ctrlab),
        ("meshless_prepare", meshless(), export_meshless_ctrlab, load_meshless_ctrlab),
    ]
    for operation, problem, save, load in cases:
        restored = load(
            save(
                {"version": "1.0", "problem": problem, "engine_selection": selection},
                config_only=True,
            )
        )
        assert restored["engine_selection"] == selection
        assert "engine_provenance" not in restored
        response = dispatch(req(operation, problem=restored["problem"], engine=selection))
        assert response["error"] is None
        cap = response["result"]["engine_capabilities"]
        assert cap["engine_requested"] == selection
        assert cap["engine_effective"] == "python"
        assert not cap["wasm_available"]


@pytest.mark.parametrize("mode", ["joint-actor", "joint-enum", "refit-actor", "refit-enum"])
@pytest.mark.parametrize("terms", ["R", "B", "RB", "C", "RBC", "D", "RBCD", "E", "RBCDE"])
@pytest.mark.parametrize("point", [False, True])
@pytest.mark.parametrize("abi_available", [False, True])
def test_max18a_vi_joint_refit_loss_routes_frozen(mode, terms, point, abi_available):
    """All supported combinations retain their prior dispatch, not qualification."""
    private = {
        "stages_attempted": True,
        "point_joint_vi_attempted": True,
        "point_joint_vi_version": 1,
        "point_refit_rb_attempted": True,
        "point_refit_c_attempted": True,
        "point_refit_c_version": 1,
        "point_refit_d_attempted": True,
        "point_refit_d_version": 1,
        "point_refit_e_attempted": True,
        "point_refit_e_version": 1,
    }
    if abi_available:
        group = {
            "vi_fn": forbidden,
            "domain_vi_fn": forbidden,
            "vjp_fn": forbidden,
            "network_forward": forbidden,
            "network_vjp": forbidden,
            "retained_rk4": True,
        }
        private.update(
            vi_fn=forbidden,
            vjp_fn=forbidden,
            rust_kernels=group,
            terminal_kernel=forbidden,
        )
    refit = mode.startswith("refit-")

    def route(engine):
        return resolve_kernel_route(
            "optimal_control.meshless_train",
            engine,
            training_method="harmonic_vi",
            point_terminal=point,
            joint_vi=not refit,
            refit=refit,
            refit_enum=mode == "refit-enum",
            refit_rb=set(terms) <= set("RB"),
            refit_has_b="B" in terms,
            refit_c=terms in ("C", "RBC"),
            refit_d=terms in ("D", "RBCD"),
            refit_d_has_c="C" in terms,
            refit_e=terms in ("E", "RBCDE"),
            refit_e_combined=terms == "RBCDE",
            adapters=private,
        )

    auto, explicit, python = route("auto"), route("rust_wasm"), route("python")
    assert auto.capabilities()["engine_effective"] == (
        "rust_wasm" if not point and abi_available else "python"
    )
    assert auto.fallback_reason == (
        "auto_profile_not_promoted" if point else (None if abi_available else "wasm_unavailable")
    )
    assert not auto.force_unavailable
    assert python.capabilities()["engine_effective"] == "python"
    assert not python.force_unavailable
    assert explicit.capabilities()["engine_effective"] == (
        "rust_wasm" if abi_available else "python"
    )
    assert explicit.force_unavailable is (point and not abi_available)
    assert explicit.fallback_reason == (None if abi_available else "wasm_unavailable")
    if abi_available:
        if point:
            assert explicit.adapter["terminal_fn"] is forbidden
            assert explicit.required_execution_stage == ("critic_teacher" if refit else "critic_vi")
            assert explicit.strict_point_composition is (not refit or mode == "refit-enum")
        else:
            assert auto.adapter is private
            assert explicit.adapter is private["rust_kernels"]


@pytest.mark.parametrize("point", [False, True])
@pytest.mark.parametrize("method", ["gpi", "direct_gpi", "harmonic_vi"])
def test_max18a_explicit_train_missing_abi_refuses_at_rpc(point, method):
    raw = {
        **meshless(),
        "training_method": method,
        "training": {
            "updates": 1,
            "warmup": 0,
            "points": 96,
            "validation_points": 8,
            "batch_size": 16,
        },
        "actor_hidden_layers": [4],
        "critic_hidden_layers": [4],
    }
    if point:
        raw["target"] = {"kind": "point_lqr", "point": [0] * 6}
    bridge = {
        "stages_attempted": True,
        "point_gpi_attempted": True,
        "point_direct_gpi_attempted": True,
    }
    options = {"phase": "critic"} if method == "harmonic_vi" else {}
    response = dispatch(
        req("meshless_train", problem=raw, engine="rust_wasm", **options),
        meshless_rust_kernels=bridge,
    )
    assert response["result"] is None
    assert response["error"]["code"] == "UNSUPPORTED_MODEL"
    assert response["error"]["parameters"]["reason"] == "wasm_unavailable"
