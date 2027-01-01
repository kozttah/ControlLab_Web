"""Approximate harmonic GPI with an actor-only verification rollout."""

from __future__ import annotations

from dataclasses import replace
from itertools import product
from math import ceil
from time import perf_counter, perf_counter_ns

import numpy as np
from scipy.special import expit

from control_lab.core.meshless import DEFAULT_HIDDEN_LAYERS, parameter_count
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

from .meshless_greedy import greedy_action
from .sim_batch import SimulationBatch
from .meshless_model import MeshlessModel, harmonic_transport
from .terminal_meshless import resolve_meshless_terminal


def _hidden_layers(problem, role):
    # Legacy callers without explicit topology retain the original architecture.
    return getattr(problem, f"{role}_hidden_layers", DEFAULT_HIDDEN_LAYERS)


class Network:
    """Dense ReLU hidden layers; the task fixes the output activation."""

    def __init__(self, n, p, rng, actor=False, *, hidden_layers=DEFAULT_HIDDEN_LAYERS):
        self.actor = actor
        self.params = []
        sizes = (n, *hidden_layers, p)
        for a, b in zip(sizes[:-1], sizes[1:], strict=True):
            self.params.extend((rng.normal(0, np.sqrt(2 / (a + b)), (a, b)), np.zeros(b)))
        self.m = [np.zeros_like(p) for p in self.params]
        self.v = [np.zeros_like(p) for p in self.params]
        self.t = 0

    def forward(self, x):
        activations = [x]
        for weights, biases in zip(self.params[:-2:2], self.params[1:-2:2], strict=True):
            activations.append(np.maximum(0, activations[-1] @ weights + biases))
        raw = activations[-1] @ self.params[-2] + self.params[-1]
        return (np.tanh(raw) if self.actor else expit(raw)), activations, raw

    def epoch(self, x, target, batch, rng, cancelled):
        for start in range(0, len(x), batch):
            if cancelled():
                return False
            if start == 0:
                indices = rng.permutation(len(x))
            i = indices[start : start + batch]
            y, activations, _ = self.forward(x[i])
            delta = 2 * (y - target[i]) / y.size
            self.apply_output_gradient(y, activations, delta)
        return True

    def input_gradient(self, x):
        y, activations, _ = self.forward(np.asarray(x)[None, :])
        if y.size != 1:
            raise ValueError("input_gradient requires scalar output")
        delta = (1 - y * y) if self.actor else y * (1 - y)
        for layer in range(len(activations) - 1, 0, -1):
            delta = (delta @ self.params[2 * layer].T) * (activations[layer] > 0)
        return float(y[0, 0]), (delta @ self.params[0].T)[0]

    def apply_output_gradient(self, y, activations, delta):
        self.apply_gradients(self.parameter_gradients(y, activations, delta))

    def parameter_gradients(self, y, activations, delta, *, raw=False):
        if not raw:
            delta = delta * ((1 - y * y) if self.actor else y * (1 - y))
        # Compute all gradients before updating any layer (including its
        # outgoing weights, which are needed to backpropagate the delta).
        deltas = [delta]
        for layer in range(len(activations) - 1, 0, -1):
            delta = (delta @ self.params[2 * layer].T) * (activations[layer] > 0)
            deltas.append(delta)
        grads = [
            grad
            for inputs, layer_delta in zip(activations, reversed(deltas), strict=True)
            for grad in (inputs.T @ layer_delta, layer_delta.sum(0))
        ]
        return grads

    def apply_gradients(self, grads):
        self.t += 1
        for j, g in enumerate(grads):
            self.m[j] = 0.9 * self.m[j] + 0.1 * g
            self.v[j] = 0.999 * self.v[j] + 0.001 * g * g
            self.params[j] -= (
                0.001
                * (self.m[j] / (1 - 0.9**self.t))
                / (np.sqrt(self.v[j] / (1 - 0.999**self.t)) + 1e-8)
            )
            if not np.isfinite(self.params[j]).all():
                raise FloatingPointError("nonfinite meshless network")

    def export(self):
        return dict(
            weights=[p.tolist() for p in self.params[::2]],
            biases=[p.tolist() for p in self.params[1::2]],
        )


def _actor(model, network):
    return lambda x: np.asarray(
        model.denormalize_action(
            network.forward(np.asarray(model.normalize_state(np.asarray(x)))[None, :])[0][0]
        )
    )


def _network_from_weights(problem, model, role, weights):
    n = len(model.state_lower)
    is_actor = role == "actor"
    outputs = len(model.action_lower) if is_actor else 1
    ws = [np.asarray(a, dtype=float) for a in weights["weights"]]
    bs = [np.asarray(a, dtype=float) for a in weights["biases"]]
    hidden = _hidden_layers(problem, role)
    sizes = (n, *hidden, outputs)
    if (
        [w.shape for w in ws] != list(zip(sizes[:-1], sizes[1:], strict=True))
        or [b.shape for b in bs] != [(size,) for size in sizes[1:]]
        or not all(np.isfinite(a).all() for a in (*ws, *bs))
    ):
        raise ValueError(f"invalid meshless {role} weights")
    network = Network(n, outputs, np.random.default_rng(0), is_actor, hidden_layers=hidden)
    network.params = [p for pair in zip(ws, bs, strict=True) for p in pair]
    return network


def meshless_actor(problem, weights):
    """Reconstruct a physical-state policy from validated finite dense tensors."""
    model = MeshlessModel.from_problem(problem)
    return _actor(model, _network_from_weights(problem, model, "actor", weights))


def _inside(problem, x):
    if hasattr(problem, "terminal_controller"):
        return problem.contains_target(x)
    return bool(
        np.all(x >= np.asarray(problem.target_lower))
        and np.all(x <= np.asarray(problem.target_upper))
    )


def _dist(problem, x):
    if hasattr(problem, "terminal_controller"):
        local = problem.terminal_controller
        return max(0.0, np.sqrt(local.value(x)) - np.sqrt(local.rho))
    return float(
        np.linalg.norm(
            np.maximum(
                np.maximum(
                    np.asarray(problem.target_lower) - x, x - np.asarray(problem.target_upper)
                ),
                0,
            )
        )
    )


def diagnose_meshless_actor(
    problem, actor, options=None, *, progress=None, cancelled=None, sim_kernels=None
):
    """Run the same actor both before and after contact. No teacher is accepted."""
    return _diagnose_meshless(
        problem,
        actor,
        options or problem.test_battery,
        progress=progress,
        cancelled=cancelled,
        sim_kernels=sim_kernels,
    )


def diagnose_meshless_policy(
    problem, actor, critic_weights, *, progress=None, cancelled=None, sim_kernels=None
):
    """Evaluate the selected rollout rule with unchanged trained weights."""
    problem = resolve_meshless_terminal(problem, cancelled=cancelled)
    spec = problem.test_battery
    if getattr(spec, "action_selection", "actor") == "actor":
        return diagnose_meshless_actor(
            problem, actor, progress=progress, cancelled=cancelled, sim_kernels=sim_kernels
        )
    model = MeshlessModel.from_problem(problem)
    critic = _network_from_weights(problem, model, "critic", critic_weights)
    return _diagnose_meshless(
        problem,
        None,
        spec,
        critic=critic,
        model=model,
        progress=progress,
        cancelled=cancelled,
        sim_kernels=sim_kernels,
    )


def rollout_meshless_policy(
    problem, actor, critic_weights, initial_state, *, horizon=None, cancelled=None, sim_kernels=None
):
    """Inspect one arbitrary initial state without changing the diagnostic battery.

    An explicit horizon is an absolute observation duration, not a new arrival
    deadline or post-contact window. The diagnostic battery keeps its semantics.
    """
    if horizon is not None:
        if (
            isinstance(horizon, bool)
            or not isinstance(horizon, (int, float))
            or not np.isfinite(horizon)
            or horizon <= 0
        ):
            raise ValidationError("Informe um tempo de simulação positivo e finito.")
        ratio = horizon / problem.dt
        if not np.isfinite(ratio) or ratio > 4096:
            raise ResourceLimitError("A simulação excede 4096 intervalos de comando.")
    x = np.asarray(initial_state, dtype=float)
    if (
        x.shape != (len(problem.states),)
        or not np.isfinite(x).all()
        or np.any(x < np.array([s.lower for s in problem.states]))
        or np.any(x > np.array([s.upper for s in problem.states]))
    ):
        raise ValidationError("Condição inicial da simulação fora do domínio.")
    terminal = problem.terminal_lqr
    if terminal is not None and any(x[i] != terminal.point[i] for i in terminal.constant_indices):
        raise ValidationError("Use na partida as referências constantes da trimagem.")
    if cancelled is not None and cancelled():
        raise CancelledError("Simulação avulsa cancelada.")
    problem = resolve_meshless_terminal(problem, cancelled=cancelled)
    spec = replace(problem.test_battery, initial_states=(tuple(x),))
    model = MeshlessModel.from_problem(problem)
    critic = None
    if spec.action_selection == "enumeration":
        critic = _network_from_weights(problem, model, "critic", critic_weights)
        actor = None
    result = _diagnose_meshless(
        problem,
        actor,
        spec,
        critic=critic,
        model=model,
        cancelled=cancelled,
        sim_kernels=sim_kernels,
        allow_initial_contact=True,
        horizon=horizon,
    )
    if not result["rows"] or result["rows"][0]["stop_reason"] == "cancelled":
        raise CancelledError("Simulação avulsa cancelada.")
    return result["rows"][0]


def _enumeration_catalog(problem, model, points):
    inputs = len(model.action_lower)
    if points not in (3, 5) or points**inputs > 81:
        raise ValidationError("Invalid meshless action enumeration catalog")
    nominal = problem.nominal_action
    center = np.zeros(inputs) if nominal is None else model.normalize_action(np.asarray(nominal))
    normalized = sorted(
        product(np.linspace(-1.0, 1.0, points), repeat=inputs),
        key=lambda u: (float(np.sum((np.asarray(u) - center) ** 2)), u),
    )
    return [model.denormalize_action(np.asarray(u)) for u in normalized]


def _diagnose_meshless(
    problem,
    actor,
    spec,
    *,
    critic=None,
    model=None,
    progress=None,
    cancelled=None,
    sim_kernels=None,
    allow_initial_contact=False,
    horizon=None,
):
    cancel = cancelled or (lambda: False)
    problem = resolve_meshless_terminal(problem, cancelled=cancelled)
    local = getattr(problem, "terminal_controller", None)
    if model is None:
        model = MeshlessModel.from_problem(problem)
    sim = None if sim_kernels is None else SimulationBatch.bind(problem, sim_kernels, cancel)
    catalog = _enumeration_catalog(problem, model, spec.action_points) if critic is not None else []
    candidate_evaluations = 0
    rows = []
    partial = False
    decision_count = 0
    decision_seconds = 0.0
    horizon_holds = max(1, ceil(horizon / problem.dt)) if horizon is not None else None
    for j, initial in enumerate(spec.initial_states):
        if cancel():
            partial = True
            break
        x = np.asarray(initial, dtype=float)
        t = cost = outside = 0.0
        max_distance = _dist(problem, x)
        first = (
            0.0 if (local is not None or allow_initial_contact) and _inside(problem, x) else None
        )
        actions, states, times = [], [x.tolist()], [0.0]
        exits = returns = 0
        was_inside = first is not None
        controls = []
        reason = "arrival_timeout"
        transition_status = None
        phase_elapsed = 0.0
        post_steps = 0
        while True:
            if horizon is not None:
                if t >= horizon:
                    reason = "simulation_horizon"
                    break
                # Schedule nominal holds from the origin; only the last hold
                # is shortened, avoiding cumulative rounding or an extra hold.
                hold_index = len(actions) + 1
                next_t = horizon if hold_index == horizon_holds else hold_index * problem.dt
                step = problem.dt if next_t < horizon else min(problem.dt, horizon - t)
                next_elapsed = phase_elapsed + step
            else:
                phase_limit = spec.arrival_timeout if first is None else spec.post_contact_window
                remaining = phase_limit - phase_elapsed
                if remaining <= 0.0:
                    if first is not None and post_steps:
                        reason = "observation_complete"
                    elif first is not None:
                        reason = "numerical_failure"
                    break
                step = min(problem.dt, remaining)
                next_t = t + step
                next_elapsed = phase_limit if step == remaining else phase_elapsed + step
            if (
                not np.isfinite(next_t)
                or next_t <= t
                or next_elapsed <= phase_elapsed
                or step / spec.substeps <= 0.0
            ):
                reason = "numerical_failure"
                break
            if cancel():
                partial, reason = True, "cancelled"
                break
            started = perf_counter()
            local_active = (
                local is not None and problem.terminal_lqr.use_local_lqr and _inside(problem, x)
            )
            if catalog and not local_active:
                # The policy selects a command for its nominal hold. An
                # observation ending mid-hold must not change that decision.
                selection_step = problem.dt if horizon is not None else step
                best = None
                best_score = float("inf")
                try:
                    batch = (
                        None
                        if sim is None
                        else sim.meshless(model, x, catalog, selection_step, spec.substeps, True)
                    )
                    for i, command in enumerate(catalog):
                        if cancel():
                            raise CancelledError("Enumeração sem malha cancelada.")
                        candidate_evaluations += 1
                        candidate = (
                            batch[i]
                            if batch is not None
                            else model.transition(
                                x,
                                command,
                                substeps=spec.substeps,
                                stop_at_target=False,
                                duration=selection_step,
                                accumulate_cost=True,
                                cancel_check=cancel,
                            )
                        )
                        if candidate.status != "ok":
                            continue
                        w = (
                            problem.terminal_value(candidate.x_next)
                            if (candidate.terminal and local is not None)
                            else 0.0
                        )
                        if not candidate.terminal:
                            norm = np.asarray(model.normalize_state(candidate.x_next))
                            w = float(critic.forward(norm[None, :])[0][0, 0])
                            if not np.isfinite(w):
                                continue
                        q = harmonic_transport(w, candidate.cost)
                        if q < best_score:
                            best = command, candidate
                            best_score = q
                except CancelledError:
                    partial, reason = True, "cancelled"
                    break
                decision_seconds += perf_counter() - started
                decision_count += 1
                if best is None:
                    reason = "no_admissible_action"
                    break
                u, tr = best
                if step != selection_step:
                    try:
                        tr = (
                            sim.meshless(model, x, [u], step, spec.substeps, True)[0]
                            if sim is not None
                            else model.transition(
                                x,
                                u,
                                substeps=spec.substeps,
                                stop_at_target=False,
                                duration=step,
                                accumulate_cost=True,
                                cancel_check=cancel,
                            )
                        )
                    except CancelledError:
                        partial, reason = True, "cancelled"
                        break
            else:
                try:
                    u = np.asarray(local.action(x) if local_active else actor(x), dtype=float)
                except (ValueError, TypeError, ArithmeticError):
                    partial, reason = True, "infrastructure_error"
                    break
                decision_seconds += perf_counter() - started
                decision_count += 1
                if (
                    u.shape != model.action_lower.shape
                    or not np.isfinite(u).all()
                    or np.any(u < model.action_lower)
                    or np.any(u > model.action_upper)
                ):
                    reason = "invalid_action"
                    break
                if sim is not None:
                    try:
                        tr = sim.meshless(model, x, [u], step, spec.substeps, first is None)[0]
                    except CancelledError:
                        partial, reason = True, "cancelled"
                        break
                else:
                    tr = model.transition(
                        x,
                        u,
                        substeps=spec.substeps,
                        stop_at_target=False,
                        duration=step,
                        accumulate_cost=first is None,
                    )
            if tr.status != "ok":
                transition_status = tr.status
                reason = "numerical_failure" if tr.status == "invalid_cost" else tr.status
                break
            x = tr.x_next
            t = next_t
            phase_elapsed = next_elapsed
            inside = _inside(problem, x)
            actions.append(u.tolist())
            if local is not None:
                controls.append("lqr" if local_active else "external")
            times.append(t)
            states.append(x.tolist())
            max_distance = max(max_distance, _dist(problem, x))
            if first is None:
                cost += tr.cost
                if inside:
                    first = t
                    phase_elapsed = 0.0
            else:
                post_steps += 1
                exits += int(was_inside and not inside)
                returns += int(not was_inside and inside)
                outside += step if not inside else 0.0
            was_inside = inside
        complete = first is not None and (
            reason == "observation_complete"
            or (
                horizon is not None
                and reason == "simulation_horizon"
                and phase_elapsed >= spec.post_contact_window
            )
        )
        rows.append(
            dict(
                initial_state=list(initial),
                arrival_time=first,
                arrival_cost=cost if first is not None else None,
                reached=first is not None,
                window_completed=complete,
                stayed=complete and exits == 0,
                outside_time=outside,
                exits=exits,
                returns=returns,
                final_in_target=was_inside,
                max_distance=max_distance,
                transition_status=transition_status,
                stop_reason=reason,
                reason=reason,
                states=states,
                actions=actions,
                times=times,
            )
        )
        if local is not None:
            rows[-1].update(
                control_modes=controls,
                switches=sum(a != b for a, b in zip(controls[:-1], controls[1:], strict=True)),
                final_target_value=local.value(x),
                terminal_cost=(
                    problem.terminal_value(np.asarray(states[times.index(first)]))
                    if first is not None
                    else None
                ),
            )
        if progress:
            progress({"phase": "test", "completed": j + 1, "total": len(spec.initial_states)})
        if partial:
            break
    occurrences = any(not r["stayed"] for r in rows)
    result = dict(
        status=(
            "incomplete"
            if partial
            else "completed_with_issues"
            if occurrences
            else "completed_without_issues"
        ),
        rows=rows,
        runs=rows,
        requested=len(spec.initial_states),
        executed=len(rows),
        arrived=sum(r["reached"] for r in rows),
        windows_completed=sum(r["window_completed"] for r in rows),
        uninterrupted=sum(r["stayed"] for r in rows),
        seed=spec.seed,
        arrival_timeout=spec.arrival_timeout,
        post_contact_window=spec.post_contact_window,
        substeps=spec.substeps,
        decisions=decision_count,
        mean_actor_latency_seconds=decision_seconds / decision_count if decision_count else None,
    )

    if catalog:
        result.update(
            action_selection="enumeration",
            action_points=spec.action_points,
            mean_decision_latency_seconds=result["mean_actor_latency_seconds"],
            candidate_evaluations=candidate_evaluations,
        )
        result["mean_actor_latency_seconds"] = None
    return result


def estimate_meshless_gpi_resources(problem, options=None):
    """Conservative working-set estimate, not measured worker memory."""
    spec = options or problem.training
    n, m = len(problem.states), len(problem.actions)
    actor_hidden = _hidden_layers(problem, "actor")
    critic_hidden = _hidden_layers(problem, "critic")
    pc = parameter_count(n, 1, critic_hidden)
    pa = parameter_count(n, m, actor_hidden)
    # Only one network is backpropagated at any moment. Account for its
    # forward activations, deltas, matmul temporaries and ReLU masks, while
    # retaining the original conservative padding for small networks.
    batch_layer_slots = max(320, 5 * sum(actor_hidden), 5 * sum(critic_hidden))
    batch = min(spec.points, spec.batch_size)
    diagnostic_steps = len(problem.test_battery.initial_states) * (
        2
        + ceil(
            (problem.test_battery.arrival_timeout + problem.test_battery.post_contact_window)
            / problem.dt
        )
    )
    cache = spec.points * (8 * n + 256)
    arrays = 8 * (
        spec.points * (5 * n + 4 * m + 16)
        + spec.validation_points * (4 * n + 4 * m + 16)
        + batch * (batch_layer_slots + n + m)
        + 6 * (pc + pa)
    )
    trajectories = diagnostic_steps * (n + m + 3) * 160
    return dict(
        estimated_peak_bytes=3 * (cache + arrays + trajectories),
        transition_cache_bytes=cache,
        diagnostic_steps=diagnostic_steps,
        actor_parameters=pa,
        critic_parameters=pc,
    )


def train_meshless_gpi(
    problem,
    options=None,
    *,
    progress=None,
    cancelled=None,
    rust_gpi_kernels=None,
    rust_direct_gpi_kernels=None,
    sim_kernels=None,
):
    """Optionally inject distinct conventional/direct GPI kernels without ctypes."""
    from .gpi_batch import GPI_BATCH_ROWS, GPIBatch

    method = getattr(problem, "training_method", "gpi")
    direct = method == "direct_gpi"
    if rust_direct_gpi_kernels is not None and not direct:
        raise ValidationError("Kernels de adjunto em lotes são exclusivos da GPI direta.")
    if rust_gpi_kernels is not None and method != "gpi":
        raise ValidationError("Kernels GPI em lotes são exclusivos da GPI convencional.")
    if getattr(problem, "training_method", "gpi") == "harmonic_vi":
        if options is not None:
            raise ValidationError("A VI usa os parâmetros persistidos no problema.")
        from .actor_loss_train import train_harmonic_vi

        return train_harmonic_vi(
            problem, progress=progress, cancelled=cancelled, sim_kernels=sim_kernels
        )
    unresolved = problem
    terminal_report = {}
    ellipsoid = (
        rust_gpi_kernels is not None
        and rust_gpi_kernels.get("ellipsoid_gpi") is True
        and getattr(problem, "terminal_lqr", None) is not None
    )
    direct_ellipsoid = (
        rust_direct_gpi_kernels is not None
        and rust_direct_gpi_kernels.get("ellipsoid_direct_gpi") is True
        and getattr(problem, "terminal_lqr", None) is not None
    )
    ellipsoid = ellipsoid or direct_ellipsoid
    terminal_kernels = rust_direct_gpi_kernels if direct_ellipsoid else rust_gpi_kernels
    if ellipsoid and not callable(terminal_kernels.get("terminal_fn")):
        raise ValidationError("Composição GPI LQR requer kernel terminal.")
    problem = resolve_meshless_terminal(
        problem,
        cancelled=cancelled,
        rust_report=terminal_report,
        terminal_kernel=terminal_kernels["terminal_fn"] if ellipsoid else None,
    )
    spec = options or problem.training
    cancel = cancelled or (lambda: False)
    if not 0 <= spec.warmup <= spec.updates:
        raise ValidationError("warmup cannot exceed total critic updates")
    resources = estimate_meshless_gpi_resources(problem, spec)
    ceiling = 256_000_000 if getattr(problem, "profile", "desktop") == "mobile" else 1_400_000_000
    # Extra host/bridge buffers are bounded by the physical candidate block,
    # independent of the number of collocation points.
    gpi_batch_bytes = (
        8
        * 3
        * min(spec.batch_size, GPI_BATCH_ROWS)
        * (12 * len(problem.states) + 8 * len(problem.actions) + 32)
        if rust_gpi_kernels is not None
        else 0
    )
    if rust_direct_gpi_kernels is not None:
        from .direct_gpi_batch import direct_workspace_bound

        gpi_batch_bytes = direct_workspace_bound(problem, spec)
    if direct_ellipsoid:
        from .ellipsoid_direct import ellipsoid_direct_workspace_bound

        gpi_batch_bytes = ellipsoid_direct_workspace_bound(problem, spec)
    elif ellipsoid:
        from .ellipsoid_gpi import ELLIPSOID_RETAIN_BYTES

        gpi_batch_bytes += 3 * ELLIPSOID_RETAIN_BYTES
    full_gn_requested = (
        rust_gpi_kernels is not None
        and rust_gpi_kernels.get("conventional_gn_full_proposal") is True
    )
    if full_gn_requested and not callable(rust_gpi_kernels.get("gpi_gn_propose_fn")):
        raise ValidationError("Proposta GN GPI completa em Rust requer gpi_gn_propose_fn.")
    full_gn = full_gn_requested and problem.use_gauss_newton
    batch_gn = (
        rust_gpi_kernels is not None
        and not full_gn
        and rust_gpi_kernels.get("conventional_gn_batches") is True
        and problem.use_gauss_newton
    )
    if batch_gn or full_gn:
        # Live suspended stencils or Rust GN scratch retain Jacobian, residuals and inputs.
        n, m = len(problem.states), len(problem.actions)
        gpi_batch_bytes += min(spec.batch_size, GPI_BATCH_ROWS) * (
            16_384 + 8 * 3 * (2 * n + m + 3) * m
        )
    if resources["estimated_peak_bytes"] + gpi_batch_bytes > ceiling:
        raise ResourceLimitError("Orçamento sem malha insuficiente para treino e bateria.")
    largest_network = max(resources["actor_parameters"], resources["critic_parameters"])
    coverage_error = "effective training sample count must exceed parameters of each network"
    if spec.points <= largest_network:
        raise ValidationError(coverage_error)
    model = MeshlessModel.from_problem(problem)
    if rust_direct_gpi_kernels is not None:
        from .direct_gpi_batch import DirectGPIBatch

        if direct_ellipsoid:
            from .ellipsoid_direct import EllipsoidDirect

            batch = EllipsoidDirect(problem, model, rust_direct_gpi_kernels, cancel, spec)
        else:
            batch = DirectGPIBatch(problem, model, rust_direct_gpi_kernels, cancel, spec)
        actor_kernels = rust_direct_gpi_kernels
    elif rust_gpi_kernels is not None:
        if ellipsoid:
            from .ellipsoid_gpi import EllipsoidGPI

            batch = EllipsoidGPI(problem, model, rust_gpi_kernels, cancel)
        else:
            batch = GPIBatch(problem, model, rust_gpi_kernels, cancel)
        actor_kernels = rust_gpi_kernels
    else:
        batch = None
        actor_kernels = None
    trace_breakdown = (
        rust_gpi_kernels is not None and rust_gpi_kernels.get("trace_breakdown") is True
    )
    trace_state: dict[str, int] | None = (
        batch.trace
        if (batch is not None and getattr(batch, "trace", None) is not None)
        else ({} if trace_breakdown else None)
    )
    rng = np.random.default_rng(spec.seed)
    samples = model.sample_splits(spec.points, spec.validation_points, 1, spec.seed)
    x, val = np.asarray(samples["train"]), np.asarray(samples["validation"])
    normx = np.asarray(model.normalize_state(x))
    n, m = normx.shape[1], model.action_lower.size
    if len(x) <= largest_network:
        raise ValidationError(coverage_error)
    critic = Network(n, 1, rng, hidden_layers=_hidden_layers(problem, "critic"))
    actor_hidden = _hidden_layers(problem, "actor")
    if batch is None:
        actor = Network(n, m, rng, True, hidden_layers=actor_hidden)
    else:
        from .actor_network import AcceleratedActor

        if not all(callable(actor_kernels.get(k)) for k in ("network_forward", "network_vjp")):
            raise ValidationError("A GPI Rust requer os kernels forward/VJP do ator.")
        actor = AcceleratedActor(
            n,
            m,
            rng,
            actor_hidden,
            {
                **actor_kernels,
                "counters": batch.counters,
                "ellipsoid_pre_adam_guard": ellipsoid or batch_gn or full_gn,
            },
            cancel,
        )
    if direct and (problem.use_gauss_newton or spec.warmup):
        raise ValidationError("GPI direta exige GN desativado e aquecimento supervisionado zero.")
    batch_score = None
    if direct:
        from .reverse_objective import adjoint_problem_score

        action_scale = (model.action_upper - model.action_lower) / 2
        if rust_direct_gpi_kernels is not None:
            batch_score = batch.bind_score(critic)
        else:
            score_action = adjoint_problem_score(problem, model, critic, cancel=cancel)
    direct_actor_updates = 0

    def direct_actor_epoch_inner():
        nonlocal direct_actor_updates
        valid_count = 0
        total = 0.0
        order = rng.permutation(len(x))
        for start in range(0, len(x), spec.batch_size):
            if cancel():
                return None
            ids = order[start : start + spec.batch_size]
            try:
                y, activations, _ = actor.forward(normx[ids])
                gradients = np.zeros_like(y)
                if batch_score is None:
                    for k, i in enumerate(ids):
                        result = score_action(x[i], model.denormalize_action(y[k]))
                        valid_count += int(result.valid)
                        total += result.value
                        if result.valid:
                            gradients[k] = result.du * action_scale / len(ids)
                else:
                    commands = model.denormalize_action(y)
                    for a in range(0, len(ids), batch.width):
                        segment = slice(a, a + batch.width)
                        result = batch_score(x[ids[segment]], commands[segment])
                        valid_count += int(result.valid.sum())
                        for value in result.value:
                            total += float(value)
                        gradients[segment] = result.du * action_scale / len(ids)
                if direct_ellipsoid and cancel():
                    return None
                if np.any(gradients):
                    if direct_ellipsoid:
                        parameter_grads = actor.parameter_gradients(y, activations, gradients)
                        if cancel():
                            return None
                        actor.apply_gradients(parameter_grads)
                    else:
                        actor.apply_output_gradient(y, activations, gradients)
            except CancelledError:
                return None
        direct_actor_updates += 1
        return {
            "actor_updates": direct_actor_updates,
            "actor_objective": total / len(x),
            "actor_invalid": len(x) - valid_count,
        }

    def direct_actor_epoch():
        if not direct_ellipsoid:
            return direct_actor_epoch_inner()
        counters = actor.kernels["counters"]
        actor.kernels["counters"] = batch.actor_counters
        try:
            return direct_actor_epoch_inner()
        finally:
            actor.kernels["counters"] = counters

    policy = _actor(model, actor)
    nominal = np.asarray(
        problem.nominal_action
        if problem.nominal_action is not None
        else (model.action_lower + model.action_upper) / 2
    )
    if len(val) == 0:
        raise ValidationError("validation requires at least one sample")
    history = []
    start = perf_counter()

    def logit(y):
        if hasattr(problem, "terminal_controller") and _inside(problem, y):
            return float(np.log(max(problem.terminal_controller.value(y), 1e-300)))
        _, _, raw = critic.forward(np.asarray(model.normalize_state(y))[None, :])
        return float(raw[0, 0])

    cost = problem.cost
    stage_factor = None
    quad_stage_tuple = None
    if all(
        hasattr(cost, name)
        for name in ("q", "r", "constant", "state_reference", "action_reference")
    ):

        def factor(matrix):
            d, q = np.linalg.eigh(np.asarray(matrix, dtype=float))
            return np.sqrt(np.maximum(d, 0))[:, None] * q.T

        lq, lr = factor(cost.q), factor(cost.r)
        xr, ur = np.asarray(cost.state_reference), np.asarray(cost.action_reference)
        quad_stage_tuple = (problem.dt, float(cost.constant), lq, lr, xr, ur)

        def stage_factor(xi, u, yi, integrated):
            h = problem.dt
            return np.concatenate(
                (
                    [np.sqrt(h * cost.constant)],
                    np.sqrt(h / 2) * (lq @ (xi - xr)),
                    np.sqrt(h / 2) * (lq @ (yi - xr)),
                    np.sqrt(h) * (lr @ (u - ur)),
                )
            )

    def value(y):
        if _inside(problem, y):
            return problem.terminal_value(y) if hasattr(problem, "terminal_controller") else 0.0
        return float(critic.forward(np.asarray(model.normalize_state(y))[None, :])[0][0, 0])

    failure_kinds = ("domain_exit", "invalid_action", "invalid_cost", "numerical_failure")
    phase_failures = {
        phase: dict.fromkeys(failure_kinds, 0) for phase in ("proposal", "greedy", "fixed")
    }
    teacher_no_candidate = 0

    def record_transition(tr, phase):
        if tr.status != "ok":
            kind = tr.status if tr.status in failure_kinds else "numerical_failure"
            phase_failures[phase][kind] += 1
            return None
        return tr.x_next, tr.cost, tr.terminal

    def step(xi, u, phase):
        try:
            tr = model.transition(xi, u)
        except FloatingPointError:
            phase_failures[phase]["numerical_failure"] += 1
            return None
        return record_transition(tr, phase)

    def greedy_terminal(tr):
        if tr is not None and hasattr(problem, "terminal_controller"):
            if problem.terminal_lqr.terminal_value == "quadratic":
                # Let the greedy implementation use the terminal extension
                # instead of its built-in zero for a terminal flag.
                return tr[0], tr[1], False
        return tr

    def greedy_step(xi, u):
        return greedy_terminal(step(xi, u, "greedy"))

    block = min(spec.batch_size, GPI_BATCH_ROWS)

    def policy_rows(points):
        return model.denormalize_action(actor.forward(model.normalize_state(points))[0])

    def candidates_for(points, proposal):
        # The established candidate order (actor, nominal, optional reflected)
        # and all finitedifference/GN decisions remain in greedy_action.
        if batch is None:
            for xi in points:
                if cancel():
                    raise CancelledError("GPI cancelada.")
                old = policy(xi)
                candidates = [nominal]
                if proposal:
                    reflected = np.clip(2 * nominal - old, model.action_lower, model.action_upper)
                    successor = step(xi, reflected, "proposal")
                    if successor is not None and _dist(problem, successor[0]) < _dist(problem, xi):
                        candidates.append(reflected)
                yield xi, old, candidates, lambda u: greedy_step(xi, u)
            return
        for start_row in range(0, len(points), block):
            chunk = points[start_row : start_row + block]
            old_rows = policy_rows(chunk)
            reflected = np.clip(2 * nominal - old_rows, model.action_lower, model.action_upper)
            nominal_rows = np.broadcast_to(nominal, old_rows.shape)
            size = len(chunk)
            # Reflection propagation is also reusable on acceptance; the
            # logical per-phase accounting still records both evaluations.
            commands = np.concatenate(
                (old_rows, nominal_rows, reflected) if proposal else (old_rows, nominal_rows)
            )
            steps = batch.transitions(np.tile(chunk, (3 if proposal else 2, 1)), commands)
            for i, (xi, old) in enumerate(zip(chunk, old_rows, strict=True)):
                batch.check()
                candidates = [nominal]
                prepared = [steps[i], steps[size + i]]
                if proposal:
                    tr = steps[2 * size + i]
                    successor = record_transition(tr, "proposal")
                    if successor is not None and _dist(problem, successor[0]) < _dist(problem, xi):
                        candidates.append(reflected[i])
                        prepared.append(tr)
                pending = iter(
                    tr
                    for u, tr in zip((old, *candidates), prepared, strict=True)
                    if np.all(np.isfinite(u))
                    and np.all(model.action_lower <= u)
                    and np.all(u <= model.action_upper)
                )

                def score_step(u, xi=xi, pending=pending):
                    tr = next(pending, None)
                    # GN needs its own incumbent-specific stencil and line
                    # search; don't replace it with the VI's different search.
                    if tr is None:
                        batch.check()
                        batch.record("python_gn_rk4_rows", 1)
                        return greedy_step(xi, u)
                    return greedy_terminal(record_transition(tr, "greedy"))

                yield xi, old, candidates, score_step

    def candidate_results(points, proposal):
        rows = candidates_for(points, proposal)

        def residual_for(xi):
            if stage_factor is None:
                return None
            return lambda u, y, g: stage_factor(xi, u, y, g)

        if not batch_gn and not full_gn:
            for xi, old, candidates, score_step in rows:
                t_g0 = (
                    perf_counter_ns()
                    if (trace_state is not None and problem.use_gauss_newton)
                    else 0
                )
                res = greedy_action(
                    model.action_lower,
                    model.action_upper,
                    old,
                    candidates,
                    score_step,
                    value,
                    use_gauss_newton=problem.use_gauss_newton,
                    logit=logit,
                    stage_residual=residual_for(xi),
                )
                if trace_state is not None and problem.use_gauss_newton:
                    trace_state["host_gn_j_solve_ns"] = (
                        trace_state.get("host_gn_j_solve_ns", 0) + perf_counter_ns() - t_g0
                    )
                yield old, res
            return
        from itertools import islice

        from .conventional_gn_batch import (
            drive_gn_requests,
            pack_critic_mlp,
            run_full_gpi_gn_batch,
        )
        from .meshless_greedy import greedy_action_requests

        def transitions(x, u):
            counts = batch.counters
            before_rows = counts.get("rust_rk4_rows", 0)
            before_batches = counts.get("rust_rk4_batches", 0)
            before_rechecks = counts.get("python_rk4_classification_rows", 0)
            if type(batch) is GPIBatch:
                results = batch.transitions(x, u, gn_trial_or_stencil=True)
            else:
                results = batch.transitions(x, u)
            rechecks = counts.get("python_rk4_classification_rows", 0) - before_rechecks
            if rechecks:
                batch.record("gn_scalar_recheck_rows", rechecks)
            native_rows = counts.get("rust_rk4_rows", 0) - before_rows
            native_batches = counts.get("rust_rk4_batches", 0) - before_batches
            if native_rows:
                batch.record("gn_batched_rk4_rows", native_rows)
                batch.record("gn_batched_rk4_batches", native_batches)
            return [greedy_terminal(record_transition(tr, "greedy")) for tr in results]

        if full_gn:
            critic_mlp_packed = pack_critic_mlp(critic, model)
            gn_propose_fn = rust_gpi_kernels["gpi_gn_propose_fn"]

            def terminal_override(y):
                if hasattr(problem, "terminal_controller") and _inside(problem, y):
                    return (
                        float(problem.terminal_value(y)),
                        float(np.log(max(problem.terminal_controller.value(y), 1e-300))),
                    )
                return None

            while chunk := list(islice(rows, block)):
                outcomes = run_full_gpi_gn_batch(
                    lo=model.action_lower,
                    hi=model.action_upper,
                    chunk=chunk,
                    transitions=transitions,
                    value=value,
                    logit=logit,
                    gn_propose_fn=gn_propose_fn,
                    check=batch.check,
                    quad_stage=quad_stage_tuple,
                    critic_mlp=critic_mlp_packed,
                    terminal_override=terminal_override
                    if hasattr(problem, "terminal_controller")
                    else None,
                    record=batch.record,
                    trace=trace_state,
                )
                accepted = sum(result.gn_accepted for result in outcomes)
                if accepted:
                    batch.record("gn_accepted_rows", accepted)
                yield from zip((row[1] for row in chunk), outcomes, strict=True)
            return

        while chunk := list(islice(rows, block)):
            sessions = [
                greedy_action_requests(
                    model.action_lower,
                    model.action_upper,
                    old,
                    candidates,
                    score_step,
                    value,
                    use_gauss_newton=True,
                    logit=logit,
                    stage_residual=residual_for(xi),
                )
                for xi, old, candidates, score_step in chunk
            ]
            driver_kwargs = {"record": batch.record}
            if trace_state is not None:
                driver_kwargs["trace"] = trace_state
            outcomes = drive_gn_requests(
                np.asarray([row[0] for row in chunk]),
                sessions,
                transitions,
                batch.check,
                **driver_kwargs,
            )
            accepted = sum(result.gn_accepted for result in outcomes)
            if accepted:
                batch.record("gn_accepted_rows", accepted)
            yield from zip((row[1] for row in chunk), outcomes, strict=True)

    def improve(points, proposal=True):
        nonlocal teacher_no_candidate
        actions, q, selected = [], [], []
        gn_count = 0
        try:
            for old, result in candidate_results(points, proposal):
                valid = result.action is not None
                selected.append(valid)
                teacher_no_candidate += int(not valid)
                actions.append(model.normalize_action(result.action if valid else old))
                q.append(result.score if valid else 1.0)
                gn_count += int(result.gn_gain > 0)
        except CancelledError:
            return None
        return np.asarray(actions), np.asarray(q)[:, None], np.asarray(selected), gn_count

    def evaluation(points, cache=None):
        if cache is None:
            cache = []
            if batch is None:
                for xi in points:
                    if cancel():
                        return None
                    cache.append(step(xi, policy(xi), "fixed"))
            else:
                try:
                    for i in range(0, len(points), block):
                        chunk = points[i : i + block]
                        cache.extend(
                            record_transition(tr, "fixed")
                            for tr in batch.transitions(chunk, policy_rows(chunk))
                        )
                except CancelledError:
                    return None
        targets = [
            1.0
            if tr is None
            else harmonic_transport(
                0.0 if tr[2] and not hasattr(problem, "terminal_controller") else value(tr[0]),
                tr[1],
            )
            for tr in cache
        ]
        return np.asarray(targets)[:, None], cache

    def note(phase, i, gn=0, metrics=None):
        nonlocal history
        ev = evaluation(val)
        if ev is None:
            return False
        residual = ev[0].ravel() - np.asarray([value(v) for v in val])
        row = dict(
            phase=phase,
            iteration=i,
            rms=float(np.sqrt(np.mean(residual**2))),
            maximum=float(np.max(abs(residual))),
            gn_accepted=gn,
            teacher_no_candidate=teacher_no_candidate,
            transition_failures={k: v.copy() for k, v in phase_failures.items()},
            validation_terminal_fraction=float(np.mean([tr is not None and tr[2] for tr in ev[1]])),
            validation_invalid=sum(tr is None for tr in ev[1]),
        )
        if metrics is not None:
            row.update(metrics)
        history.append(row)
        if progress:
            progress(dict(row, completed=i, total=spec.updates))
        return True

    def actor_epoch(teacher):
        ua, _, valid, _ = teacher
        if valid.sum() <= resources["actor_parameters"]:
            raise ValidationError("effective actor coverage after exclusions is insufficient")
        try:
            return actor.epoch(normx[valid], ua[valid], spec.batch_size, rng, cancel)
        except CancelledError:
            return False

    stopped = False
    for i in range(spec.warmup):
        teacher = improve(x)
        if (
            teacher is None
            or not critic.epoch(normx, teacher[1], spec.batch_size, rng, cancel)
            or not actor_epoch(teacher)
            or not note("warmup", i + 1, teacher[3])
        ):
            stopped = True
            break
    cache = None
    remaining = spec.updates - spec.warmup
    for i in range(remaining if not stopped else 0):
        ev = evaluation(x, cache)
        if ev is None or not critic.epoch(normx, ev[0], spec.batch_size, rng, cancel):
            stopped = True
            break
        cache = ev[1]
        gn = 0
        metrics = None
        if (i + 1) % spec.block_size == 0 or i + 1 == remaining:
            if direct:
                count = 2 * (i % spec.block_size + 1)
                for _ in range(count):
                    metrics = direct_actor_epoch()
                    if metrics is None:
                        stopped = True
                        break
                if stopped:
                    break
            else:
                teacher = improve(x)
                if teacher is None or not actor_epoch(teacher):
                    stopped = True
                    break
                gn = teacher[3]
            cache = None
        if not note("training", spec.warmup + i + 1, gn, metrics):
            stopped = True
            break
    training_seconds = perf_counter() - start
    probes = None
    if not stopped and direct:
        if batch is not None:
            actor.kernels = None  # independent validation policy; fixed RK4 still batched
        actor_eval = evaluation(val)
        if actor_eval is None and batch is not None:
            stopped = True
        if actor_eval is not None:
            residual = actor_eval[0].ravel() - np.asarray([value(xi) for xi in val])
            predictions = np.asarray([model.normalize_action(policy(xi)) for xi in val])
            probes = dict(
                points=len(val),
                admissible=sum(tr is not None for tr in actor_eval[1]),
                bellman_rms=float(np.sqrt(np.mean(residual**2))),
                bellman_max=float(np.max(abs(residual))),
                saturation_fraction=float(np.mean(abs(predictions) >= 0.99)),
            )
    if not stopped and not direct:
        teaching = improve(val)
        actor_eval = evaluation(val)
        if ellipsoid and (teaching is None or actor_eval is None):
            stopped = True
        if teaching is not None and actor_eval is not None:
            actions, scores, valid, gn_count = teaching
            if ellipsoid:
                actor.kernels = None  # Pure forward also avoids late cancellation in probes.
            predictions = np.asarray([model.normalize_action(policy(xi)) for xi in val])
            residual = actor_eval[0].ravel() - np.asarray([value(xi) for xi in val])
            probes = dict(
                points=len(val),
                admissible=int(valid.sum()),
                gn_accepted=gn_count,
                bellman_rms=float(np.sqrt(np.mean(residual**2))),
                bellman_max=float(np.max(abs(residual))),
                local_defect_rms=float(
                    np.sqrt(np.mean((scores.ravel() - np.asarray([value(xi) for xi in val])) ** 2))
                ),
                q_actor_minus_teacher=float(np.mean((actor_eval[0] - scores)[valid]))
                if np.any(valid)
                else None,
                action_rmse=float(np.sqrt(np.mean((predictions[valid] - actions[valid]) ** 2)))
                if np.any(valid)
                else None,
                saturation_fraction=float(np.mean(abs(predictions) >= 0.99)),
            )
    if batch is not None:
        actor.kernels = None  # Actor inference in diagnostics remains the Python reference.
    critic_weights = critic.export()
    terminal_evidence = {}
    if ellipsoid:
        from .terminal_lqr import terminal_lqr_evidence

        batch.counters.update(terminal_report)
        diagnostic_problem = resolve_meshless_terminal(
            unresolved,
            controller=problem.terminal_controller.reference,
        )
        terminal_evidence["target_lqr"] = terminal_lqr_evidence(problem.terminal_controller)
        if direct_ellipsoid:
            batch.actor_counters.update(batch.actor_terminal)
            terminal_evidence["gpi_kernel_stages"] = {
                "critic_fixed": dict(batch.counters),
                "actor_direct": dict(batch.actor_counters),
            }
    else:
        diagnostic_problem = problem
    t_diag = perf_counter_ns() if trace_state is not None else 0
    battery = (
        dict(
            status="incomplete",
            rows=[],
            runs=[],
            executed=0,
            requested=len(problem.test_battery.initial_states),
        )
        if stopped
        else diagnose_meshless_policy(
            diagnostic_problem,
            policy,
            critic_weights,
            progress=progress,
            cancelled=cancel,
            sim_kernels=None if ellipsoid else sim_kernels,
        )
    )
    if trace_state is not None:
        trace_state["diagnose_ns"] = trace_state.get("diagnose_ns", 0) + perf_counter_ns() - t_diag
    trace_payload = {}
    if trace_breakdown and trace_state is not None:
        has_host_cost = bool(problem.cost is not None)
        has_host_terminal = ellipsoid
        executed_full_gn = bool(
            batch is not None and batch.counters.get("gn_full_proposal_j_solve_rows", 0) > 0
        )
        if not problem.use_gauss_newton:
            gn_mode = "off"
            full_signed = False
        elif full_gn:
            if stopped or not executed_full_gn:
                gn_mode = "incomplete_cancelled"
            elif has_host_cost and has_host_terminal:
                gn_mode = "partial_native_with_host_cost_and_terminal"
            elif has_host_cost:
                gn_mode = "partial_native_with_host_cost"
            elif has_host_terminal:
                gn_mode = "partial_native_with_host_terminal"
            else:
                gn_mode = "native_j_solve_with_host_callbacks"
            # Per FASE_13_RUST_MAX (06-F6-TRACE), incumbent selection and transition
            # callbacks still traverse host Python until resident integration (08-10),
            # so full capability is not signed while any host parcel remains.
            full_signed = False
        elif batch_gn:
            gn_mode = "batched_rk4_host_j_solve"
            full_signed = False
        else:
            gn_mode = "scalar_host"
            full_signed = False
        gn_rust_only_ns = int(trace_state.get("rust_gn_proposal_only_ns", 0)) if full_gn else 0
        trace_payload["gpi_trace_breakdown"] = {
            "rust_kernel_ns": int(trace_state.get("rust_kernel_ns", 0)) + gn_rust_only_ns,
            "rust_gn_proposal_ns": gn_rust_only_ns,
            "classification_cost_ns": int(trace_state.get("classification_cost_ns", 0)),
            "callbacks_ns": int(trace_state.get("callbacks_ns", 0)),
            "diagnose_ns": int(trace_state.get("diagnose_ns", 0)),
            "host_gn_j_solve_ns": int(trace_state.get("host_gn_j_solve_ns", 0)),
            "gn_proposal_mode": gn_mode,
            "full_capability_signed": full_signed,
        }
    return dict(
        **terminal_evidence,
        **trace_payload,
        status="cancelled" if stopped or battery["status"] == "incomplete" else "completed",
        use_gauss_newton=problem.use_gauss_newton,
        seed=spec.seed,
        history=history,
        actor=actor.export(),
        critic=critic_weights,
        diagnostic=battery,
        battery=battery,
        training_seconds=training_seconds,
        model_revision=problem.model_revision,
        validation=probes,
        transition_failures=phase_failures,
        teacher_no_candidate=teacher_no_candidate,
        resources=resources,
        **(
            {
                "gpi_kernel_counts": (
                    {
                        key: batch.counters.get(key, 0) + batch.actor_counters.get(key, 0)
                        for key in batch.counters.keys() | batch.actor_counters.keys()
                    }
                    if direct_ellipsoid
                    else batch.counters
                ),
                "gpi_batch_workspace_bound_bytes": gpi_batch_bytes,
            }
            if batch is not None
            else {}
        ),
    )
