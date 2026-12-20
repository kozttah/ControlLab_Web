# WP-V2-P12-06-F9-CLOSE · Parecer F9

Fechamento da Fase 12 (`VI harmônica + refinamento do ator` em duas etapas) para a prévia 2.0, mantendo a linha estável intacta e preservando integralmente a vetorização Python/desktop e o bloqueio independente da linha de base da Fase 11.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Fluxo em duas etapas (`phase="critic"` e `phase="actor"`) entregue de ponta a ponta em F1, F6, F7 e F8, com atalhos `A`–`F` alinhados à tabela da Seção 13.2 e preservação da operação combinada e da vetorização (`1cdf914`). |
| 2. | Provas independentes (`WP-V2-P12-01-F9-ORACLES`) e testes F1/F6/F7 confirmam ausência de ator e de diagnóstico fictício no resultado só-crítico, imutabilidade dos pesos do crítico, orçamento conservador por etapa e recusa fail-closed de snapshots obsoletos, adulterados ou incompletos. |
| 3. | Comparação pareada com mesmas sementes e orçamentos comprova equivalência exata entre o fluxo em duas etapas e o fluxo combinado, tanto em CPython quanto no Worker Pyodide real. |
| 4. | Todos os cinco pacotes produtores e de oráculos (`WP-V2-P12-01` a `WP-V2-P12-05`) auditados com pareceres assinados e nenhum relaxamento de tolerâncias ou testes históricos. |
| 5. | Alterações de fechamento confinadas a `docs/audits/handoffs/WP-V2-P12-06-F9-CLOSE.md` e `PROJECT_STATE.json`, dentro dos limites de governança. |
| 6. | Comando oficial de fechamento aprovado integralmente nos **dois navegadores reais** com Pyodide Worker: **Chromium** (34/34 + 6/6 = 40/40) e **Firefox** (34/34 + 6/6 = 40/40); recursos RSS/PSS (`tests/performance/test_optimal_control_budget.py`): 2/2 (9,76s); **CI A–G** [50560424149](https://github.com/kozttah/ControlLab_Web/actions/runs/50560424149) aprovado integralmente (A, B core_no_sdp, B sdp_available, C, D, E, F e G). |
| 7. | Compatibilidade retroativa verificada: projetos legados reabrem sem adquirir campos VI ou inventar pesos; `.ctrlab` de ensaio completo preserva `critic_weights_hash`, `weights_hash` e `diagnostic.status`. |
| 8. | `python3 scripts/project_governance.py` aprovado; manifest local `web/dist/release-manifest.json` SHA-256 `6b7c9a0d2a8f60593b1469a74b0966c7060b0838e6b99042261aa56cf0a61192`; `web/dist/app/main.js` SHA-256 `7893c8e9071a5294224ebf2471a37746e4cace28a7a1d74a97ba1098714486dc`. |
| 9. | O fechamento da Fase 12 não encerra, substitui ou dispensa o gate da linha de base histórica da Fase 11 (`WP-V2-P11-01-F9-BASELINE`), nem promove a linha `stable`. |
| 10. | Revisão documental concluída: `README.md`, `docs/README.md`, `docs/manual/Suplemento_Controle_Otimo_2.0.md` e `docs/manual/Suplemento_Controle_Otimo_2.0.pdf` (atualizados no commit `d288412`) e a [Wiki do GitHub](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico/452a27f02a484f62cf57d600e2204631dc81d875) (revisão `452a27f02a484f62cf57d600e2204631dc81d875`) refletem o treino em duas etapas, os rótulos publicados e os limites vigentes. |

## Publicação

- **CI A–G:** [50560424149](https://github.com/kozttah/ControlLab_Web/actions/runs/50560424149) (todos os jobs verdes).
- **Publisher Pages:** [50562670407](https://github.com/kozttah/ControlLab_Web/actions/runs/50562670407) (job `156016543102`, 21s) publicou a prévia 2.0 a partir dos bytes testados do commit auditado e verificou ambas as identidades de canal (`preview` atualizada, `stable` intacta).

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `50fdc59c0ec60480f0a6e4194196991edbbde4f6`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
