"""Exportação, importação passiva e avaliador estrutural `.pvm` v1.0.0 para PathView.

Esta fachada mantém a API do módulo original. Conversão de modelos,
empacotamento, inspeção passiva e simulação numérica têm módulos próprios.

Normas (CL-DIR-001 Seções 9.3, 10.4, 12.2, 13.3, Apêndice D e Gate G-0D):
- Importação 100% passiva: nunca executa `codeContext.code`, `eval`, `exec` nem expressões
  Python em `params`.
- Registro oficial fixado e lowering escalar (`pvm_official`), com status transparente
  `external_pathview_verified: False` para cada arquivo recém-gerado, cuja execução externa não ocorreu.
- Topologia explícita sem fan-in proibido, com exposição de `x` para realimentação de
  estados quando `C != I`, `Adder` com sinais explícitos para `feedback_sign`,
  produto matricial `Function` para `K`/`N`, `Clip` opcional e controlador dinâmico
  completo em `StateSpace` oficial (nunca colapsado em ganho estático).
- `MatrixGain`, `DynamicController` e `Saturation` são somente a representação
  numérica legada interna. A saída oficial usa Source/StateSpace/Function/Adder/Clip/Scope
  e portas escalares; o adaptador valida parâmetros e conexões antes de reagrupá-los.
- `extract_lti_from_pvm` e `simulate_pvm_graph` usam essa projeção numérica validada,
  sem avaliar expressões importadas, e resolvem loops com `np.linalg.solve` (nunca `inv`).
- A exportação oficial discreta de taxa única usa um registrador síncrono compartilhado.
  O perfil explícito legacy_numeric serve apenas ao avaliador interno.
"""

from ._pvm_common import (
    DEFAULT_MAX_PVM_BYTES,
    DEFAULT_PVM_TIMESTAMP,
    PATHVIEW_BLOCK_REGISTRY,
    PATHVIEW_SPEC_VERSION,
    TS_PDC_RUNTIME_PROFILE,
)
from ._pvm_conversion import make_pvm
from ._pvm_inspection import import_pvm, load_pvm, validate_pvm_structure
from ._pvm_numeric import extract_lti_from_pvm, simulate_pvm_graph
from ._pvm_packaging import export_pvm
from ._pvm_pathsim import generate_pathsim_script
from .pvm_official import OFFICIAL_PARAMS, PATHVIEW_COMMIT

__all__ = [
    "PATHVIEW_SPEC_VERSION",
    "PATHVIEW_COMMIT",
    "OFFICIAL_PARAMS",
    "DEFAULT_PVM_TIMESTAMP",
    "DEFAULT_MAX_PVM_BYTES",
    "TS_PDC_RUNTIME_PROFILE",
    "PATHVIEW_BLOCK_REGISTRY",
    "make_pvm",
    "export_pvm",
    "validate_pvm_structure",
    "import_pvm",
    "load_pvm",
    "generate_pathsim_script",
    "extract_lti_from_pvm",
    "simulate_pvm_graph",
]
