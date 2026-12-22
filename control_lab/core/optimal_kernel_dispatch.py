"""Request-scoped routing for trusted optimal-control Worker adapters.

The route describes eligible *future* work, never proof that a kernel ran.
Serialized RPC input supplies the preference, not the callbacks.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from .optimal_rust_contract import engine_capabilities

_GRID = frozenset(("optimal_control.prepare", "optimal_control.solve", "optimal_control.rollout"))
_TRAIN = frozenset(("optimal_control.meshless_prepare", "optimal_control.meshless_train"))
_DIAGNOSE = "optimal_control.meshless_diagnose"


@dataclass(frozen=True)
class KernelRoute:
    operation: str
    requested: str
    available: bool
    supported_stages: tuple[str, ...]
    fallback_reason: str | None
    adapter: Mapping[str, Any] | None = None
    force_unavailable: bool = False
    stage_adapters: Mapping[str, Any] | None = None
    required_execution_counts: tuple[str, ...] = ()
    required_execution_stage: str | None = None
    required_stage_counts: tuple[tuple[str, str], ...] = ()
    strict_point_composition: bool = False

    def stage_adapter(self, name: str) -> Any:
        return None if self.stage_adapters is None else self.stage_adapters.get(name)

    def new_simulation(self) -> dict[str, Any] | None:
        sim = self.stage_adapter("sim_kernels")
        return None if sim is None else {"sim_fn": sim["sim_fn"], "counters": {}}

    def require_execution(self, stages: list[dict[str, Any]]) -> None:
        checks = (
            *((self.required_execution_stage, key) for key in self.required_execution_counts),
            *self.required_stage_counts,
        )
        strict_d = self.adapter is not None and self.adapter.get("ellipsoid_refit_d") is True
        strict_c = self.adapter is not None and self.adapter.get("ellipsoid_refit_c") is True
        strict_e = self.adapter is not None and self.adapter.get("ellipsoid_refit_e") is True
        if strict_d or strict_e or self.strict_point_composition:
            self._require_d_provenance(stages)
        if strict_e:
            self._require_e_provenance(stages)
        if self.strict_point_composition:
            self._require_point_stages(stages)
        missing = [
            key
            for stage, key in checks
            if not any(
                (
                    not (strict_c or strict_d or strict_e or self.strict_point_composition)
                    or row.get("executed_in_rust") is True
                )
                and row["operation_counts"].get(key, 0) > 0
                and (stage is None or row["stage"] == stage)
                for row in stages
            )
        ]
        no_rust = self.stage_adapters is not None and not any(
            row["executed_in_rust"] for row in stages
        )
        if missing or no_rust:
            from control_lab.diagnostics import UnsupportedModelError

            raise UnsupportedModelError(
                "Rust/WASM forçado não executou todas as operações exigidas neste perfil.",
                parameters={
                    "engine": self.requested,
                    "reason": "no_wasm_execution",
                    **({"missing_execution_counts": missing} if missing else {}),
                },
            )

    def _require_point_stages(self, stages: list[dict[str, Any]]) -> None:
        """Verify attribution on the newly qualified joint/enum routes only."""
        principal = self.required_execution_stage
        expected = {principal, "actor_refine", "diagnose"}
        names = [row.get("stage") for row in stages]
        invalid = len(names) != len(expected) or set(names) != expected
        adapter = self.adapter or {}
        # These are the native counters actually emitted by the point VI,
        # terminal runtime, and active actor loss callbacks. New bridge
        # telemetry is not automatically entitled to scientific-stage credit.
        physical = {
            "rust_domain_rk4_batches",
            "rust_domain_rk4_rows",
            "rust_vi_batches",
            "rust_vi_rows",
            "rust_vi_compose_rows",
            "rust_saved_rk4_rows",
            "rust_actor_vjp_batches",
            "rust_actor_vjp_rows",
            "rust_terminal_batches",
            "rust_terminal_rows",
        }
        network = {
            "rust_actor_mlp_forward_batches",
            "rust_actor_mlp_forward_rows",
            "rust_actor_mlp_vjp_batches",
            "rust_actor_mlp_vjp_rows",
        }
        c_keys = {
            "rust_c_visited_domain_rk4_rows",
            "rust_c_objective_saved_rk4_rows",
            "rust_c_actor_mlp_vjp_rows",
            "rust_c_terminal_rows",
            "rust_c_objective_terminal_rows",
        }
        d_keys = {
            "rust_d_rollout_rows",
            "rust_d_retained_vjp_rows",
            "rust_d_actor_input_vjp_rows",
            "rust_d_actor_param_vjp_rows",
            "rust_d_terminal_rows",
            "rust_d_trajectory_adjoint_rows",
            "rust_actor_mlp_input_vjp_rows",
            "rust_actor_mlp_param_vjp_rows",
            "rust_actor_trajectory_batches",
            "rust_actor_trajectory_rows",
        }
        e_keys = {
            "rust_e_score_rk4_rows",
            "rust_e_actor_raw_vjp_rows",
            "rust_e_terminal_rows",
            "rust_score_rk4_batches",
            "rust_score_rk4_rows",
            "rust_score_admitted_rk4_rows",
            "rust_actor_mlp_raw_param_vjp_rows",
        }
        actor_keys = physical | network
        if adapter.get("ellipsoid_refit_c") is True:
            actor_keys |= c_keys
        if adapter.get("ellipsoid_refit_d") is True:
            actor_keys |= d_keys
        if adapter.get("ellipsoid_refit_e") is True:
            actor_keys |= e_keys
        for row in stages:
            name = row.get("stage")
            counts = row["operation_counts"]
            rust = any(v > 0 for k, v in counts.items() if k.startswith(("rust_", "wasm_")))
            host = any(v > 0 for k, v in counts.items() if k.startswith("python_"))
            effective = "hybrid" if rust and host else "rust_wasm" if rust else "python"
            invalid |= (
                row.get("engine_requested") != "rust_wasm"
                or row.get("wasm_available") is not True
                or row.get("executed_in_rust") is not rust
                or row.get("mixed_path") is not (rust and host)
                or row.get("engine_effective") != effective
                or row.get("fallback_reason")
                != ("not_dispatched_to_wasm" if name == "diagnose" else None)
                or (name != "diagnose" and not rust)
                or (name == "diagnose" and rust)
            )
            allowed = (
                actor_keys if name == "actor_refine" else physical if name == principal else set()
            )
            invalid |= any(
                key.startswith(("rust_", "wasm_")) and key not in allowed for key in counts
            )

            # Every native batch is a nonempty callback. VI and score calls
            # use the domain wrapper, with C visitation counted independently.
            def n(key: str) -> int:
                return counts.get(key, 0)

            # Point objectives and score batches cap rows at 128;
            # the MLP bridge chunks at 512, terminal classify_many at 8192.
            # Boundary_many is reached by the bounded point objective.
            for stem, width in (
                ("rust_domain_rk4", 128),
                ("rust_vi", 128),
                ("rust_actor_vjp", 128),
                ("rust_terminal", 8192),
                ("rust_actor_mlp_forward", 512),
                ("rust_actor_mlp_vjp", 512),
                ("rust_actor_trajectory", 128),
                ("rust_score_rk4", 128),
            ):
                batches, rows = n(stem + "_batches"), n(stem + "_rows")
                invalid |= not (batches <= rows <= width * batches)
            domain, vi = n("rust_domain_rk4_rows"), n("rust_vi_rows")
            saved, vjp = n("rust_saved_rk4_rows"), n("rust_actor_vjp_rows")
            invalid |= not (saved <= vjp <= vi <= domain)
            invalid |= vjp + n("vjp_rejected_rows") > vi
            invalid |= n("rust_actor_vjp_batches") > n("rust_vi_batches")
            invalid |= n("rust_vi_batches") + n("rust_score_rk4_batches") > n(
                "rust_domain_rk4_batches"
            )
            invalid |= vi + n("rust_score_rk4_rows") + n("rust_c_visited_domain_rk4_rows") > domain
            invalid |= n("rust_d_rollout_rows") > vi
            invalid |= n("rust_vi_compose_rows") > vi or (
                n("rust_vi_compose_rows") > 0 and not callable(adapter.get("compose_fn"))
            )
            invalid |= n("rust_actor_trajectory_rows") > 0 and not callable(
                adapter.get("trajectory_adjoint")
            )
            invalid |= n("rust_actor_trajectory_batches") > n("rust_actor_mlp_vjp_batches")
            if name == "actor_refine":
                # R-only has no physical actor calls; E-only uses the score
                # transport, not physical VI/VJP/retained actor adjoints.
                if ("actor_refine", "rust_domain_rk4_rows") not in self.required_stage_counts:
                    invalid |= any(n(key) > 0 for key in physical)
                elif ("actor_refine", "rust_saved_rk4_rows") not in self.required_stage_counts:
                    invalid |= any(
                        n(key) > 0
                        for key in physical
                        - {
                            "rust_domain_rk4_batches",
                            "rust_domain_rk4_rows",
                            "rust_terminal_batches",
                            "rust_terminal_rows",
                        }
                    )
        if invalid:
            self._invalid_point_provenance()

    def require_point_provenance(
        self, provenance: Mapping[str, Any], stages: list[dict[str, Any]]
    ) -> None:
        if not self.strict_point_composition:
            return
        self._require_point_stages(stages)
        totals: dict[str, int] = {}
        for row in stages:
            for k, v in row["operation_counts"].items():
                totals[k] = totals.get(k, 0) + v
        if (
            provenance.get("engine_requested") != "rust_wasm"
            or provenance.get("engine_effective") != "hybrid"
            or provenance.get("wasm_available") is not True
            or provenance.get("executed_in_rust") is not True
            or provenance.get("execution_verified") is not True
            or provenance.get("mixed_path") is not True
            or provenance.get("fallback_reason") != "not_dispatched_to_wasm"
            or provenance.get("operation_counts") != totals
            or any(
                type(v) is not int or v < 0 for v in provenance.get("operation_counts", {}).values()
            )
            or provenance.get("stages") != {row["stage"]: row for row in stages}
        ):
            self._invalid_point_provenance()
        published = list(provenance["stages"].values())
        self._require_d_provenance(published)
        self._require_point_stages(published)

    def _invalid_point_provenance(self) -> None:
        from control_lab.diagnostics import UnsupportedModelError

        raise UnsupportedModelError(
            "Proveniência VI conjunta/refit enumerativo Rust/WASM inconsistente.",
            parameters={"engine": self.requested, "reason": "no_wasm_execution"},
        )

    def _require_d_provenance(self, stages: list[dict[str, Any]]) -> None:
        """Check D attribution before ordinary required-stage validation."""
        bounds = {
            "rust_d_rollout_rows": "rust_domain_rk4_rows",
            "rust_d_retained_vjp_rows": "rust_saved_rk4_rows",
            "rust_d_actor_input_vjp_rows": "rust_actor_mlp_input_vjp_rows",
            "rust_d_actor_param_vjp_rows": "rust_actor_mlp_param_vjp_rows",
            "rust_d_terminal_rows": "rust_terminal_rows",
            "rust_d_trajectory_adjoint_rows": "rust_actor_trajectory_rows",
            "rust_c_visited_domain_rk4_rows": "rust_domain_rk4_rows",
            "rust_c_objective_saved_rk4_rows": "rust_saved_rk4_rows",
            "rust_c_actor_mlp_vjp_rows": "rust_actor_mlp_vjp_rows",
            "rust_c_terminal_rows": "rust_terminal_rows",
            "rust_c_objective_terminal_rows": "rust_c_terminal_rows",
        }
        names = set()
        for row in stages:
            stage = row["stage"]
            counts = row["operation_counts"]
            invalid = stage in names or any(type(v) is not int or v < 0 for v in counts.values())
            for key, aggregate in bounds.items() if not invalid else ():
                count = counts.get(key, 0)
                if count and (
                    stage != "actor_refine"
                    or row.get("executed_in_rust") is not True
                    or count > counts.get(aggregate, 0)
                    or (
                        key.startswith("rust_c_")
                        and (self.adapter or {}).get("ellipsoid_refit_c") is not True
                    )
                ):
                    invalid = True
            if not invalid:
                for c_key, d_key, aggregate in (
                    (
                        "rust_c_visited_domain_rk4_rows",
                        "rust_d_rollout_rows",
                        "rust_domain_rk4_rows",
                    ),
                    (
                        "rust_c_objective_saved_rk4_rows",
                        "rust_d_retained_vjp_rows",
                        "rust_saved_rk4_rows",
                    ),
                    ("rust_c_terminal_rows", "rust_d_terminal_rows", "rust_terminal_rows"),
                ):
                    invalid |= counts.get(c_key, 0) + counts.get(d_key, 0) > counts.get(
                        aggregate, 0
                    )
                # D uses separate flag-2 and flag-4 VJP calls; C's VJP occurs
                # outside D's counter snapshots. These rows cannot overlap.
                total_vjp = counts.get("rust_actor_mlp_vjp_rows", 0)
                invalid |= (
                    counts.get("rust_actor_mlp_input_vjp_rows", 0)
                    + counts.get("rust_actor_mlp_param_vjp_rows", 0)
                    + counts.get("rust_c_actor_mlp_vjp_rows", 0)
                    > total_vjp
                )
                invalid |= (
                    counts.get("rust_d_actor_input_vjp_rows", 0)
                    + counts.get("rust_d_actor_param_vjp_rows", 0)
                    + counts.get("rust_c_actor_mlp_vjp_rows", 0)
                    > total_vjp
                )
                # Every completed D reverse hold belongs to its rollout;
                # each parameter VJP belongs to one retained reverse hold.
                # Input VJP can be retried after a refused fused pullback.
                retained = counts.get("rust_d_retained_vjp_rows", 0)
                invalid |= retained > counts.get("rust_d_rollout_rows", 0)
                invalid |= counts.get("rust_d_actor_param_vjp_rows", 0) > retained
                invalid |= counts.get("rust_actor_mlp_param_vjp_rows", 0) > counts.get(
                    "rust_saved_rk4_rows", 0
                )
                invalid |= counts.get("rust_actor_trajectory_rows", 0) > min(
                    counts.get("rust_saved_rk4_rows", 0),
                    counts.get("rust_actor_mlp_input_vjp_rows", 0),
                )
                fused = counts.get("rust_d_trajectory_adjoint_rows", 0)
                invalid |= fused > min(
                    counts.get("rust_d_actor_input_vjp_rows", 0),
                    counts.get("rust_d_retained_vjp_rows", 0),
                )
            if invalid:
                from control_lab.diagnostics import UnsupportedModelError

                raise UnsupportedModelError(
                    "Proveniência de refit D Rust/WASM inconsistente.",
                    parameters={"engine": self.requested, "reason": "no_wasm_execution"},
                )
            names.add(stage)

    def _require_e_provenance(self, stages: list[dict[str, Any]]) -> None:
        """Score-specific completed work and disjoint callback totals."""
        combined = (self.adapter or {}).get("ellipsoid_refit_d") is True
        for row in stages:
            counts = row["operation_counts"]

            def n(key: str) -> int:
                return counts.get(key, 0)

            score = n("rust_e_score_rk4_rows")
            raw = n("rust_e_actor_raw_vjp_rows")
            terminal = n("rust_e_terminal_rows")
            admitted = n("rust_score_admitted_rk4_rows")
            attempted = n("rust_score_rk4_rows")
            raw_total = n("rust_actor_mlp_raw_param_vjp_rows")
            invalid = bool(
                (score or raw or terminal or admitted or attempted or raw_total)
                and (row["stage"] != "actor_refine" or row.get("executed_in_rust") is not True)
            )
            # Completed score rows are admitted endpoints, while raw VJP
            # includes every sampled row, including trajectories that violate.
            invalid |= not (0 <= score <= admitted <= attempted)
            invalid |= not (score <= raw <= raw_total and raw <= n("python_e_rng_rows"))
            invalid |= attempted + n("rust_c_visited_domain_rk4_rows") + n(
                "rust_d_rollout_rows"
            ) > n("rust_domain_rk4_rows")
            invalid |= terminal + n("rust_c_terminal_rows") + n("rust_d_terminal_rows") > n(
                "rust_terminal_rows"
            )
            # Raw flag-3 calls run only inside E, disjoint from the D-specific
            # flag-2/4 aggregates and the C-specific policy VJP.
            invalid |= raw_total + n("rust_actor_mlp_input_vjp_rows") + n(
                "rust_actor_mlp_param_vjp_rows"
            ) + n("rust_c_actor_mlp_vjp_rows") > n("rust_actor_mlp_vjp_rows")
            if not combined:
                invalid |= any(
                    value > 0
                    for key, value in counts.items()
                    if key.startswith(("rust_c_", "rust_d_"))
                    or key
                    in (
                        "rust_actor_mlp_input_vjp_rows",
                        "rust_actor_mlp_param_vjp_rows",
                        "rust_actor_trajectory_rows",
                    )
                )
            if invalid:
                from control_lab.diagnostics import UnsupportedModelError

                raise UnsupportedModelError(
                    "Proveniência de refit E Rust/WASM inconsistente.",
                    parameters={"engine": self.requested, "reason": "no_wasm_execution"},
                )

    def capabilities(self) -> dict[str, Any]:
        report = engine_capabilities(
            requested=self.requested,
            wasm_available=self.available,
            supported_stages=self.supported_stages,
        )
        report["engine_effective"] = (
            "rust_wasm" if self.adapter is not None or self.stage_adapters is not None else "python"
        )
        report["fallback_reason"] = self.fallback_reason
        return report


def _new_route(
    operation: str,
    requested: str,
    adapters: Mapping[str, Any] | None,
    *,
    terminal: bool = False,
    simulation: bool = False,
    gpi: str | None = None,
    simulation_required: bool = False,
    strict: bool = True,
) -> KernelRoute:
    supplied = adapters or {}
    selected: dict[str, Any] = {}
    if terminal and callable(supplied.get("terminal_kernel")):
        selected["terminal_kernel"] = supplied["terminal_kernel"]
    sim = supplied.get("sim_kernels")
    if simulation and isinstance(sim, Mapping) and callable(sim.get("sim_fn")):
        selected["sim_kernels"] = sim
    if gpi is not None:
        group = supplied.get(gpi)
        required: tuple[str, ...] = ("vi_fn", "network_forward", "network_vjp")
        direct = gpi == "rust_direct_gpi_kernels"
        if direct:
            required += ("vjp_fn",)
        if (
            isinstance(group, Mapping)
            and all(callable(group.get(key)) for key in required)
            and (not direct or group.get("retained_rk4") is True)
        ):
            selected[gpi] = group
    names = {
        "terminal_kernel": "terminal_evaluation",
        "sim_kernels": "simulate",
        "rust_gpi_kernels": "gpi",
        "rust_direct_gpi_kernels": "direct_gpi",
    }
    available = bool(selected)
    complete = (
        ("sim_kernels" in selected if simulation_required else True)
        and ("terminal_kernel" in selected if terminal and not simulation_required else True)
        and (gpi in selected if gpi is not None else True)
        and available
    )
    forced = requested == "rust_wasm"
    reason = None
    if forced and not complete:
        reason = "wasm_unavailable"
    elif requested == "auto":
        reason = "auto_profile_not_promoted"
    return KernelRoute(
        operation,
        requested,
        available,
        tuple(names[key] for key in selected) if complete else (),
        reason,
        force_unavailable=forced and not complete and strict,
        stage_adapters=selected if forced and complete else None,
    )


def bind_conventional_gn_batches(
    route: KernelRoute,
    *,
    training_method: str,
    use_gauss_newton: bool,
    phase: str | None,
    point_terminal: bool,
    adapters: Mapping[str, Any] | None,
) -> KernelRoute:
    """Bind optional propagation batching only to an already admitted conventional GPI."""
    supplied = adapters or {}
    attempted = supplied.get("conventional_gn_batches_attempted") is True
    group = route.stage_adapter("rust_gpi_kernels")
    eligible = (
        route.operation == "optimal_control.meshless_train"
        and route.requested == "rust_wasm"
        and training_method == "gpi"
        and use_gauss_newton
        and phase is None
    )
    if group is None:
        if attempted and eligible and route.fallback_reason is None:
            return replace(route, fallback_reason="gpi_gn_unavailable")
        return route
    # CPython callers may already inject F6-only test adapters explicitly.
    # A marked production Worker may opt in only through its separate marker.
    embedded_flag = group.get("conventional_gn_batches") is True
    explicit_injection = supplied.get("stages_attempted") is not True and embedded_flag
    copied = {k: v for k, v in group.items() if k != "conventional_gn_batches"}
    transport = "domain_vi_fn" if point_terminal else "vi_fn"
    complete = callable(copied.get(transport)) and (
        not point_terminal
        or (
            copied.get("ellipsoid_gpi") is True
            and copied.get("retained_rk4") is True
            and callable(copied.get("terminal_fn"))
        )
    )
    if eligible and complete and (attempted or explicit_injection):
        copied["conventional_gn_batches"] = True
    elif not embedded_flag and not (attempted and eligible):
        return route
    reason = route.fallback_reason
    if attempted and eligible and not complete:
        reason = reason or "gpi_gn_unavailable"
    return replace(
        route,
        fallback_reason=reason,
        stage_adapters={**(route.stage_adapters or {}), "rust_gpi_kernels": copied},
    )


def resolve_kernel_route(
    operation: str,
    requested: str,
    *,
    training_method: str | None = None,
    grid_kind: str | None = None,
    point_terminal: bool = False,
    critic_only: bool = False,
    refit: bool = False,
    joint_vi: bool = False,
    refit_enum: bool = False,
    refit_rb: bool = False,
    refit_has_b: bool = False,
    refit_c: bool = False,
    refit_d: bool = False,
    refit_d_has_c: bool = False,
    refit_e: bool = False,
    refit_e_combined: bool = False,
    adapters: Mapping[str, Any] | None = None,
) -> KernelRoute:
    """Admit only already verified production routes, independently of adapter presence."""
    wants_rust = requested in ("auto", "rust_wasm")
    if operation == "optimal_control.rollout":
        return _new_route(
            operation,
            requested,
            adapters,
            terminal=point_terminal,
            simulation=True,
            simulation_required=True,
            # Standalone CPython and previous bridges retain their historical rollout.
            strict=adapters is not None and adapters.get("stages_attempted") is True,
        )
    if operation in _GRID:
        if point_terminal:
            if operation == "optimal_control.prepare":
                return KernelRoute(
                    operation,
                    requested,
                    False,
                    (),
                    "terminal_setup_uses_python_reference" if wants_rust else None,
                )
            # The uniform box transport kernel is not the interface for a
            # resolved LQR terminal. Use the same arbitrary-mesh advance as
            # adaptive grids, then assemble host stencils and use native Howard.
            supplied = adapters or {}
            point_keys = ("advance", "howard", "terminal_kernel")
            complete = grid_kind in ("uniform", "adaptive") and all(
                callable(supplied.get(key)) for key in point_keys
            )
            forced = requested == "rust_wasm"
            point_selected = forced and complete
            return KernelRoute(
                operation,
                requested,
                complete,
                ("advance", "howard", "terminal_evaluation") if complete else (),
                "auto_profile_not_promoted"
                if requested == "auto"
                else ("wasm_unavailable" if forced and not complete else None),
                adapter=supplied if point_selected else None,
                force_unavailable=forced
                and not complete
                and supplied.get("stages_attempted") is True,
                stage_adapters={"terminal_kernel": supplied["terminal_kernel"]}
                if point_selected
                else None,
                required_execution_counts=(
                    "rust_advance_calls",
                    "python_stencil_transport_tables",
                    "rust_howard_solves",
                    "rust_terminal_rows",
                )
                if point_selected
                else (),
            )
        eligible = (
            operation != "optimal_control.rollout"
            and grid_kind in ("uniform", "adaptive")
            and not point_terminal
        )
        adaptive = grid_kind == "adaptive"
        keys = ("advance", "howard") if adaptive else ("transport", "howard")
        marker = "adaptive_attempted" if adaptive else "uniform_attempted"
        ready = (
            eligible and adapters is not None and all(callable(adapters.get(key)) for key in keys)
        )
        attempted = eligible and adapters is not None and adapters.get(marker) is True
        reason = (
            "wasm_unavailable"
            if not ready and (requested == "rust_wasm" or (attempted and requested == "auto"))
            else None
        )
        return KernelRoute(
            operation,
            requested,
            ready,
            keys if ready else (),
            reason,
            adapters if ready and wants_rust else None,
            force_unavailable=attempted and requested == "rust_wasm" and not ready,
        )
    if operation == _DIAGNOSE:
        return _new_route(
            operation,
            requested,
            adapters,
            terminal=point_terminal,
            simulation=True,
            simulation_required=True,
            strict=adapters is not None and adapters.get("stages_attempted") is True,
        )
    if operation not in _TRAIN:
        raise ValueError(f"Operação sem contrato de roteamento: {operation}.")
    if point_terminal:
        supplied = adapters or {}
        direct_gpi = training_method == "direct_gpi"
        point_gpi_key = "rust_direct_gpi_kernels" if direct_gpi else "rust_gpi_kernels"
        point_attempt = "point_direct_gpi_attempted" if direct_gpi else "point_gpi_attempted"
        if (
            training_method in ("gpi", "direct_gpi")
            and requested == "rust_wasm"
            and supplied.get(point_attempt) is True
        ):
            raw_gpi = supplied.get(point_gpi_key)
            gpi: Mapping[str, Any] = raw_gpi if isinstance(raw_gpi, Mapping) else {}
            terminal_fn = supplied.get("terminal_kernel")
            gpi_required: tuple[str, ...] = ("domain_vi_fn", "network_forward", "network_vjp")
            if direct_gpi:
                gpi_required += ("vjp_fn",)
            gpi_ready = (
                gpi.get("retained_rk4") is True
                and callable(terminal_fn)
                and all(callable(gpi.get(key)) for key in gpi_required)
            )
            gpi_marker = "ellipsoid_direct_gpi" if direct_gpi else "ellipsoid_gpi"
            gpi_physical = ("rust_domain_rk4_rows", "rust_terminal_rows")
            return KernelRoute(
                operation,
                requested,
                gpi_ready,
                (
                    ("critic_fixed", "actor_direct", "terminal_evaluation")
                    if direct_gpi
                    else ("gpi", "terminal_evaluation")
                )
                if gpi_ready
                else (),
                None if gpi_ready else "wasm_unavailable",
                force_unavailable=not gpi_ready,
                stage_adapters={
                    point_gpi_key: {**gpi, gpi_marker: True, "terminal_fn": terminal_fn}
                }
                if gpi_ready
                else None,
                required_execution_counts=(
                    gpi_physical
                    if direct_gpi
                    else (*gpi_physical, "rust_actor_mlp_forward_rows", "rust_actor_mlp_vjp_rows")
                )
                if gpi_ready
                else (),
                required_execution_stage=("critic_fixed" if direct_gpi else "gpi")
                if gpi_ready
                else None,
            )
        vi = supplied.get("rust_kernels")
        terminal = supplied.get("terminal_kernel")
        vi_map: Mapping[str, Any] = vi if isinstance(vi, Mapping) else {}
        joint_selected = joint_vi and not refit and (refit_rb or refit_c or refit_d or refit_e)
        composed = refit or joint_selected
        strict_point = joint_selected or (
            refit and refit_enum and (refit_rb or refit_c or refit_d or refit_e)
        )
        rb_selected = (
            composed
            and refit_rb
            and (joint_selected or strict_point or supplied.get("point_refit_rb_attempted") is True)
        )
        e_selected = composed and refit_e
        d_selected = composed and (refit_d or (e_selected and refit_e_combined))
        c_selected = composed and (refit_c or (d_selected and (refit_d_has_c or e_selected)))
        if (
            training_method == "harmonic_vi"
            and (critic_only or rb_selected or c_selected or d_selected or e_selected)
            and requested == "rust_wasm"
        ):
            required: tuple[str, ...] = ("domain_vi_fn", "vjp_fn")
            if rb_selected or c_selected or d_selected or e_selected:
                required += ("network_forward", "network_vjp")
            physical = ("rust_domain_rk4_rows", "rust_saved_rk4_rows", "rust_terminal_rows")
            actor_counts = (
                "rust_actor_mlp_forward_rows",
                "rust_actor_mlp_vjp_rows",
                *(physical if refit_has_b or c_selected or d_selected else ()),
                *(
                    ("rust_domain_rk4_rows", "rust_terminal_rows")
                    if e_selected and not d_selected
                    else ()
                ),
                *(
                    (
                        "rust_c_visited_domain_rk4_rows",
                        "rust_c_objective_saved_rk4_rows",
                        "rust_c_actor_mlp_vjp_rows",
                        "rust_c_terminal_rows",
                        "rust_c_objective_terminal_rows",
                    )
                    if c_selected
                    else ()
                ),
                *(
                    (
                        "rust_d_rollout_rows",
                        "rust_d_retained_vjp_rows",
                        "rust_d_actor_input_vjp_rows",
                        "rust_d_actor_param_vjp_rows",
                        "rust_d_terminal_rows",
                    )
                    if d_selected
                    else ()
                ),
                *(
                    ("rust_e_score_rk4_rows", "rust_e_actor_raw_vjp_rows", "rust_e_terminal_rows")
                    if e_selected
                    else ()
                ),
            )
            complete = (
                vi_map.get("retained_rk4") is True
                and all(callable(vi_map.get(key)) for key in required)
                and callable(terminal)
                and (
                    not joint_selected
                    or (
                        supplied.get("point_joint_vi_attempted") is True
                        and type(supplied.get("point_joint_vi_version")) is int
                        and supplied["point_joint_vi_version"] == 1
                    )
                )
                and (
                    not (strict_point and rb_selected and not joint_selected)
                    or supplied.get("point_refit_rb_attempted") is True
                )
                and (
                    joint_selected
                    or not c_selected
                    or d_selected
                    or (
                        supplied.get("point_refit_c_attempted") is True
                        and type(supplied.get("point_refit_c_version")) is int
                        and supplied["point_refit_c_version"] == 1
                    )
                )
                and (
                    joint_selected
                    or not d_selected
                    or e_selected
                    or (
                        supplied.get("point_refit_d_attempted") is True
                        and type(supplied.get("point_refit_d_version")) is int
                        and supplied["point_refit_d_version"] == 1
                    )
                )
                and (
                    joint_selected
                    or not e_selected
                    or (
                        supplied.get("point_refit_e_attempted") is True
                        and type(supplied.get("point_refit_e_version")) is int
                        and supplied["point_refit_e_version"] == 1
                    )
                )
            )
            return KernelRoute(
                operation,
                requested,
                complete,
                (
                    ("vi" if joint_selected else "critic_teacher", "actor", "terminal_evaluation")
                    if rb_selected or c_selected or d_selected or e_selected
                    else ("vi", "terminal_evaluation")
                )
                if complete
                else (),
                None if complete else "wasm_unavailable",
                adapter={
                    **{k: v for k, v in vi_map.items() if k != "ellipsoid_joint_vi"},
                    **({"ellipsoid_joint_vi": True} if joint_selected else {}),
                    "terminal_fn": terminal,
                    "ellipsoid_refit_rb": rb_selected
                    and not (c_selected or d_selected or e_selected),
                    "ellipsoid_refit_c": c_selected,
                    "ellipsoid_refit_d": d_selected,
                    "ellipsoid_refit_e": e_selected,
                }
                if complete
                else None,
                force_unavailable=not complete,
                strict_point_composition=strict_point and complete,
                required_execution_counts=(
                    *physical,
                    *(("rust_actor_vjp_rows",) if strict_point else ()),
                )
                if complete
                else (),
                required_execution_stage=(
                    "critic_teacher"
                    if not joint_selected
                    and (rb_selected or c_selected or d_selected or e_selected)
                    else "critic_vi"
                )
                if complete
                else None,
                required_stage_counts=tuple(("actor_refine", key) for key in actor_counts)
                if complete and (rb_selected or c_selected or d_selected or e_selected)
                else (),
            )
        partial = _new_route(
            operation, requested, adapters, terminal=True, simulation=not critic_only
        )
        if partial.stage_adapter("terminal_kernel") is not None:
            return replace(partial, fallback_reason="main_method_uses_python_for_point_target")
        return partial
    if not point_terminal and training_method in ("gpi", "direct_gpi"):
        group = "rust_gpi_kernels" if training_method == "gpi" else "rust_direct_gpi_kernels"
        if adapters is not None and (group in adapters or adapters.get("stages_attempted") is True):
            return _new_route(operation, requested, adapters, gpi=group, simulation=not critic_only)
    vi_adapters = adapters
    if requested == "rust_wasm" and adapters is not None:
        enhanced = adapters.get("rust_kernels")
        if isinstance(enhanced, Mapping) and all(
            callable(enhanced.get(key)) for key in ("vi_fn", "vjp_fn")
        ):
            vi_adapters = enhanced
    available = vi_adapters is not None and all(
        callable(vi_adapters.get(name)) for name in ("vi_fn", "vjp_fn")
    )
    eligible = training_method == "harmonic_vi"
    stages = (
        (("vi",) if critic_only else (("critic_teacher", "actor") if refit else ("vi", "actor")))
        if eligible and available
        else ()
    )
    reason = None
    if wants_rust and not stages:
        reason = (
            "unsupported_meshless_profile"
            if not eligible and (available or requested == "auto" or operation.endswith("_prepare"))
            else "wasm_unavailable"
        )
    selected = vi_adapters if wants_rust and stages else None
    sim = _new_route(operation, requested, adapters, simulation=not critic_only)
    return KernelRoute(
        operation,
        requested,
        available,
        stages,
        reason,
        selected,
        stage_adapters=sim.stage_adapters if selected is not None else None,
    )
