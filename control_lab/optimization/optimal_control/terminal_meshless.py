"""Resolve the point target once, leaving the persisted problem untouched."""

from control_lab.diagnostics import ValidationError

from .terminal_lqr import build_terminal_lqr
from .terminal_runtime import RuntimeTerminalLQR


class MeshlessTerminalProblem:
    def __init__(self, source, controller):
        self._source = source
        self.terminal_controller = controller
        self.target_lower, self.target_upper = controller.bounding_box()

    def __getattr__(self, name):
        return getattr(self._source, name)

    def contains_target(self, state):
        return self.terminal_controller.contains(state)

    def terminal_value(self, state):
        return self.terminal_controller.harmonic_value(state, self.terminal_lqr.terminal_value)


def resolve_meshless_terminal(
    problem, *, controller=None, terminal_kernel=None, rust_report=None, cancelled=None
):
    if (
        isinstance(problem, MeshlessTerminalProblem)
        or getattr(problem, "terminal_lqr", None) is None
    ):
        return problem
    if controller is None:
        controller = build_terminal_lqr(problem, cancelled=cancelled)
    if terminal_kernel is not None and not isinstance(controller, RuntimeTerminalLQR):
        controller = RuntimeTerminalLQR(
            controller,
            terminal_kernel,
            [v.lower for v in problem.actions],
            [v.upper for v in problem.actions],
            rust_report,
        )
    fixed = problem.terminal_lqr.constant_indices
    if any(
        x[i] != controller.trim.x[i] for x in problem.test_battery.initial_states for i in fixed
    ):
        raise ValidationError("Use nas partidas as referências constantes da trimagem.")
    return MeshlessTerminalProblem(problem, controller)
