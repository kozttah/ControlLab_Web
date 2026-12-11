"""Modelos científicos canônicos imutáveis por revisão (CL-DIR-001 Seção 4.1, 4.3, Apêndice B)."""

from ._model_base import (
    _ImmutableModelBase as _ImmutableModelBase,
)
from ._model_base import (
    _normalize_provenance_mapping as _normalize_provenance_mapping,
)
from ._models_experiment import (
    Experiment as Experiment,
)
from ._models_fuzzy import (
    PREMISE_MODES as PREMISE_MODES,
)
from ._models_fuzzy import (
    TS_MODEL_KINDS as TS_MODEL_KINDS,
)
from ._models_fuzzy import (
    FuzzySystem as FuzzySystem,
)
from ._models_fuzzy import (
    TSStateSpace as TSStateSpace,
)
from ._models_identification import (
    Dataset as Dataset,
)
from ._models_identification import (
    IdentifiedModel as IdentifiedModel,
)
from ._models_linear import (
    StateSpace as StateSpace,
)
from ._models_linear import (
    TransferFunction as TransferFunction,
)

__all__ = [
    "StateSpace",
    "TransferFunction",
    "Dataset",
    "IdentifiedModel",
    "TSStateSpace",
    "FuzzySystem",
    "Experiment",
    "TS_MODEL_KINDS",
    "PREMISE_MODES",
]
