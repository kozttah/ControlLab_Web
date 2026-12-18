"""Additive contract for the two-stage harmonic VI actor objective."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .optimal_control import _count, _invalid, _number, _object


@dataclass(frozen=True)
class LossWeights:
    r: float
    b: float
    c: float
    d: float
    e: float


@dataclass(frozen=True)
class ActorLossStage:
    epochs: int
    weights: LossWeights


@dataclass(frozen=True)
class ActorLoss:
    pretrain: ActorLossStage
    refinement: ActorLossStage
    horizon: int
    sigma: float

    @classmethod
    def from_dict(cls, value: Any, *, quadratic_cost: bool) -> ActorLoss:
        raw = _object(value, "actor_loss", {"pretrain", "refinement", "horizon", "sigma"})
        lam_half = 50.0 if quadratic_cost else 0.5
        defaults = {
            "pretrain": (80, LossWeights(1.0, lam_half, 0.0, 0.0, 0.0)),
            "refinement": (100, LossWeights(1.0, lam_half, 0.0, lam_half, 0.0)),
        }

        def parse_stage(name: str) -> ActorLossStage:
            field = f"actor_loss.{name}"
            e0, w0 = defaults[name]
            stage = _object(raw.get(name, {}), field, {"epochs", "weights"})
            epochs = _count(stage.get("epochs", e0), f"{field}.epochs", 0, 256)
            w = w0
            if "weights" in stage:
                terms = ("r", "b", "c", "d", "e")
                spec = _object(stage["weights"], f"{field}.weights", set(terms))
                vals = [_number(spec.get(k, 0), f"{field}.weights.{k}") for k in terms]
                if any(v < 0 for v in vals):
                    raise _invalid(f"{field}.weights", "Os pesos devem ser não negativos.")
                if epochs and not any(vals):
                    raise _invalid(f"{field}.weights", "Ative pelo menos um termo nesta etapa.")
                w = LossWeights(*vals)
            return ActorLossStage(epochs, w)

        pretrain, refinement = parse_stage("pretrain"), parse_stage("refinement")
        if not pretrain.epochs and not refinement.epochs:
            raise _invalid("actor_loss", "Ative pelo menos uma etapa do ator.")
        horizon = _count(raw.get("horizon", 16), "actor_loss.horizon", 1, 64)
        sigma = _number(raw.get("sigma", 0.12), "actor_loss.sigma")
        if sigma <= 0:
            raise _invalid("actor_loss.sigma", "Informe um valor positivo.")
        return cls(pretrain, refinement, horizon, sigma)
