# WP-V2-P13-11-F9-CLOSE · Parecer F9

Fechamento da Fase 13 (Migração do motor de controle ótimo para Rust/WASM em cinco etapas) na branch `main`, com 299/299 WorkPackages aceitos pela F9, manutenção do motor Python como padrão reversível até medições em hardware físico (desktop legado e celular físico) e preservação integral da linha `stable` e da vetorização Python (`1cdf914`).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Todas as cinco etapas da Fase 13 concluídas e auditadas (`WP-V2-P13-01` a `WP-V2-P13-10`): oráculos analíticos e tolerâncias congeladas, contrato IR `optimal-rust-ir/1.0`, crate Rust zero-deps (`tape`, `vi`, `actor`, `howard`, `transport`), runtime WASM sob demanda no Worker (`OptimalWasmRuntime`), apresentação de motor efetivo/fallback na UI e auditoria de paridade real no Chromium. |
| 2. | Binário `optimal_control_rust.wasm` (alvo `wasm32-unknown-unknown`, SHA-256 `2574f6e082495a5282c1dfcb50acde3f2332e408a1c09fb5af730d7af5c9d345`, `Cargo.lock` sem dependências externas) validado em `cargo test --locked` (9/9), Node `WebAssembly.instantiate` (`tests/unit/f7/optimal_wasm_runtime.test.ts`) e Chromium real (`tests/wasm/test_optimal_rust_parity.py`). |
| 3. | Reversibilidade comprovada: o motor padrão permanece `python` (`engine_capabilities()`), com fallback explícito e sem migração de projeto (`tests/e2e/test_optimal_rust.py`); arquivos `.ctrlab` antigos e novos reabrem sem artefatos WASM locais. |
| 4. | Decisão por perfil conforme Matriz de Qualificação (item 4): **Python mantido como padrão** em desktop e mobile, registrando explicitamente a indisponibilidade de computador antigo físico e celular físico na VM de nuvem para habilitar ativação automática. |
| 5. | Alterações finais restritas a `docs/audits/handoffs/WP-V2-P13-11-F9-CLOSE.md` e `PROJECT_STATE.json`, sem alterar `stable` nem os caminhos científicos vetorizados (`1cdf914`). |
| 6. | Verificações finais executadas: `python3 scripts/check_python_format.py` (244 arquivos em estrito `ruff==0.11.13`), `ruff check control_lab tests` (0 erros), `python3 scripts/project_governance.py` (`299/299`) e `python3 -m pytest -q tests/e2e/test_optimal_rust.py tests/e2e/test_optimal_control_e2e.py tests/e2e/test_actor_loss_close.py` (**11/11 passed** em 78,40s). |
| 7. | Manifesto local `web/dist/release-manifest.json` SHA-256 `f0ae31738fdc45a965836ed85e507ebe76d8669d2cf885be99a776b0de23c876`; prévia 2.0 publicada na revisão de Fase 12 (`50562670407`) e linha estável intacta; sem promoção automática para `stable`. |
| 8. | Todos os comandos oficiais de `WP-V2-P13-01` a `WP-V2-P13-11` aprovados com saída 0. |
| 9. | Limitações registradas com transparência: a ativação padrão de Rust/WASM por perfil depende de medições pareadas em computador antigo físico e celular físico conforme item 3 da Matriz de Qualificação. |
| 10. | Revisão documental (Seção 5 do `AGENTS.md`): `README.md`, `docs/README.md`, `docs/manual/Suplemento_Controle_Otimo_2.0.{md,pdf}` (atualizados em `d288412`) e a [Wiki do GitHub](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico/452a27f02a484f62cf57d600e2204631dc81d875) (revisão `452a27f02a484f62cf57d600e2204631dc81d875`) não exigem alteração de jornada do usuário nesta entrega porque Python permanece como motor padrão da interface e os manuais já refletem o fluxo em duas etapas da Fase 12; toda a arquitetura e critérios da Fase 13 estão registrados em `docs/architecture/ControlLab_Web_2.0_Migracao_Rust_WASM.md`. |

## Publicação e observação em dispositivos físicos

- **CI A–G (com compilação Rust/WASM integrada em `f518252`):** [50568784430](https://github.com/kozttah/ControlLab_Web/actions/runs/50568784430) — `success` integral (A, B core/sdp + `cargo test --locked`, C + WASM em Node, D + WASM real no Chromium, E, F e G reprodutível com `wasm/optimal_control_rust.wasm`).
- **Publisher Pages (prévia 2.0):** [50571101182](https://github.com/kozttah/ControlLab_Web/actions/runs/50571101182) — `success` (35s, prévia atualizada em `/preview/`, `stable` intacta).
- **Teste em dispositivos físicos (relato do mantenedor em 2026-12-20 sobre a prévia publicada):**
  - **Computador legado (ano 2017):** executou e funcionou corretamente.
  - **Celular físico:** executou com redução do número de nós das redes, sendo ainda suficiente para as trajetórias de teste convergirem corretamente.
  - **Nota de governança:** registro qualitativo de uso real na prévia; Python permanece como motor padrão reversível até eventual bateria instrumentada pareada alternada por perfil.

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `82988dacf05577c6ad67903b69dab63e881a535b`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
