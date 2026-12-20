# WP-V2-P12-01-F9-ORACLES · Parecer F9

Aceite exclusivo das provas independentes de equivalência de etapas, preservação de identidade do crítico, ausência de atuação/diagnóstico no resultado só-crítico e rejeição de snapshots obsoletos, adulterados ou incompletos para a Fase 12 (`harmonic_vi`). Não aprova fechamento de contrato, motor, Worker, UI ou prévia publicada.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Provas independentes fixadas em `tests/oracles/test_actor_loss_integration.py` cobrindo isolamento só-crítico (`phase="critic"`), equivalência pareada 2-etapas vs combinado, edição exclusiva do ator e rejeição de snapshots inválidos. |
| 2. | Comprovado via interceptação de `Network.__init__` que `phase="critic"` não instancia ator, não produz `weights`/`weights_hash`/`diagnostic`/`diagnostic_hash` e mantém `actor_epochs == 0` e `trace_points == 0`. |
| 3. | Com mesmas sementes e orçamentos pareados, `phase="critic"` seguido de `phase="actor"` produz exatamente os mesmos pesos do crítico, `critic_weights_hash`, `critic_config_hash`, pesos do ator, `weights_hash`, `diagnostic_hash`, `status` e `runs` do caminho combinado. |
| 4. | Sem circularidade: nenhuma saída do código foi gravada como literal esperado; as provas comparam invariantes estruturais, igualdade entre caminhos pareados e oráculos analíticos preservados da Fase 10. |
| 5. | Alteração confinada a `tests/oracles/test_actor_loss_integration.py` e `docs/audits/handoffs/WP-V2-P12-01-F9-ORACLES.md`, dentro de `allowed_paths`, sem relaxar tolerâncias ou testes históricos. |
| 6. | Provas executadas em CPython 3.12; validação de contrato F1, etapas F6, Worker F7, UI F8 e navegadores reais (Chromium/Firefox) pertencem aos pacotes subsequentes `WP-V2-P12-02` a `WP-V2-P12-06`. |
| 7. | Schemas em `contracts/schemas/meshless_rpc.schema.json` conferidos: `phase` (`critic`/`actor`) e obrigatoriedade condicional de `weights` já respeitam compatibilidade retroativa. |
| 8. | Comando oficial `python3 -m pytest -q tests/oracles/test_actor_loss_oracles.py tests/oracles/test_actor_loss_integration.py tests/unit/f1/test_actor_loss_rpc.py::test_explicit_critic_then_actor_without_dummy_fit`: 16/16 passed (1.33s). SHA-256 `tests/oracles/test_actor_loss_integration.py`: `cb1174db3b12c2c1b8ba116909dc33b55beb6a21a585552a506ef50908d40ec6`; `tests/oracles/test_actor_loss_oracles.py`: `053e027376575cefb4fb4ea92ee14644be0133b6d0e64c213014ecf5cd205ec0`. |
| 9. | Equivalência de etapas não substitui auditoria de persistência `.ctrlab`, cancelamento por etapa no Worker, exibição dos atalhos A–F ou execução em Pyodide/navegador. |
| 10. | Rejeição de crítico obsoleto (`dt`, `critic_hidden_layers`), adulterado (perturbação de viés mantendo hash) e incompleto validada com `VALIDATION_ERROR`; cobertura de projetos legados e cancelamento real segue nos WPs P12-02..P12-06. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `e958937af8ab6fcd54a9a751404593f1c28e58a5`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
