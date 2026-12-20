# WP-V2-P13-02-F1-CONTRACT · Parecer F9

Aceite do contrato versionado do grafo de expressões (`optimal-rust-ir/1.0`) e de capacidades/seleção do motor (`optimal-rust-abi/1.0`) para a Fase 13 (Migração Rust/WASM).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `control_lab/core/optimal_rust_contract.py` reaproveita `ParsedExpression` do parser validado e compila um grafo topológico plano com 25 opcodes numéricos permitidos e assinatura `ir_sha256`. |
| 2. | `validate_expression_graph` valida versão, tipos, unicidade de símbolos, opcodes permitidos, finitude (`NaN`/`Inf`), ordem topológica estrita (`a < i`, `b < i`, proibindo ciclos) e tetos de tamanho (`MAX_NODES=4096`, `MAX_SYMBOLS=64`, `MAX_OUTPUTS=64`) antes de qualquer alocação. |
| 3. | `engine_capabilities` separa identidade científica do problema da versão do binário (`ENGINE_ABI_VERSION`), registra `engine_requested`, `engine_effective` e `fallback_reason`, mantendo `python` como padrão até o aceite por perfil. |
| 4. | `tests/unit/f1/test_optimal_rust_contract.py` valida deduplicação de subexpressões, recusa fail-closed de opcodes inválidos, ciclos, `NaN`, digest adulterado, estouros de tamanho e roundtrip de `.ctrlab` legado sem artefatos WASM. |
| 5. | Alterações restritas a `control_lab/core/optimal_rust_contract.py`, `tests/unit/f1/test_optimal_rust_contract.py`, `docs/audits/handoffs/WP-V2-P13-02-F1-CONTRACT.md` e `PROJECT_STATE.json`. |
| 6. | Executado em CPython 3.12 com `ruff==0.11.13` (`format` e `check`) e `pytest`. |
| 7. | Compatibilidade retroativa de `.ctrlab` legado preservada sem exigir artefatos WASM locais. |
| 8. | Comando oficial `python3 -m pytest -q tests/unit/f1/test_optimal_rust_contract.py`: **3/3 passed** (0,91s). |
| 9. | O contrato de F1 não certifica a implementação numérica em Rust nem a integração no Worker (cobertos em P13-03..P13-10). |
| 10. | Nenhuma execução de texto livre em Rust: somente o IR topológico validado em Python é aceito pela fronteira. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `e327fbda469f9d7aedd6d19b0d016546b6f56afe`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
