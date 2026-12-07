# Handoff F9 — WP-PH16-05-F8-WORKSPACE-COMPARISON

Comparador A/B no Workspace, execução por cenário, revisões, requisitos com unidades, gráficos, tabela, CSV, relatório e arquivamento/reexecução no .ctrlab sem exigir projeto LQR. A interface não recalcula o motor.

Typecheck integrado e 26 testes focados passaram, incluindo nova formatação, escape, fingerprint da fonte e temporização legada isolada. Chromium real aprovou o fluxo móvel e o replay; Firefox real aprovou o mesmo percurso no build integrado anterior. O arquivo restaurou duas evidências distintas e manteve a planta inicial mesmo após registro de uma revisão nova. A revisão final também testou a restauração atômica das opções legadas de PathView e confirmou que o primeiro snapshot já preserva essas opções.
[CI integrado (A–G e logs)](https://github.com/kozttah/ControlLab_Web/actions/runs/47845623646). Este registro não encerra o WP07.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | Consome DTOs tipados assinados por referências exatas. |
| 2. Diagnósticos | Rótulos honestos, troca de versão e resultado parcial explícitos. |
| 3. Caso analítico | Degrau escalar confrontado com os valores manuais de 0,25 e 0,5. |
| 4. Independência | F9 auditou dados e reabertura em navegador. |
| 5. Ownership | Ownership F8 e nenhum ouro alterado. |
| 6. Runtimes | UI validada com Worker/Pyodide em navegador real. |
| 7. Versões | Compatibilidade com sessões .ctrlab anteriores. |
| 8. Evidências | Teste móvel, tabela, CSV, relatório, réplica com IDs distintos. |
| 9. Maturidade | Beta na interface, sem promessa de robustez. |
| 10. Limites | Recusa mudanças de conteúdo de fontes entre execução e arquivamento. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `4f175b48c26dfd48eed2343810d944c9db51fb78`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
