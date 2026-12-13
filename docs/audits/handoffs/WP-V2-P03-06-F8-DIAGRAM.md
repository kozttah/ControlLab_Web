# WP-V2-P03-06-F8-DIAGRAM · Diagramas

Registro do parecer independente da F9 sobre a árvore `7881b9cba00a7f2fd477e1f0c7ca2d89b7b22029`. A [CI A–G do candidato auditado](https://github.com/kozttah/ControlLab_Web/actions/runs/49097860638) passou nos oito jobs, incluindo a jornada MIMO com Chromium e Firefox. A publicação e a Wiki são verificações separadas, no WP07.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Diagrama acompanha a topologia escolhida e explica a posição de Δ. |
| 2. | Projeto H∞ nominal continua separado da robustez de modelo. |
| 3. | Jornada inclui teclado, 390/1180 px, síntese e registro de controlador. |
| 4. | Exportação e abertura de .ctrlab em novo contexto sem LQR, seguidas de recálculo. |
| 5. | Testes exigem estados reais do Worker e não aceitam recertificação automática. |
| 6. | A referência independente, o PR e a CI estão no [handoff da bancada](ControlLab_Web_2.0_Fase3_MIMO_Entrega.md). |
| 7. | O caminho nominal e o envelope RPC 1.0 permanecem compatíveis; arquivo salvo não restaura certificado. |
| 8. | Fixture autocontida; build do navegador conferido e casos negativos preservados. |
| 9. | A [nota técnica](../../architecture/ControlLab_Web_2.0_Robustez_MIMO.md) descreve hipóteses, limites e condições suficientes. |
| 10. | O [manual](../../manual/Suplemento_Robustez_MIMO_2.0.md) documenta uso e recálculo; integração exclusiva na prévia 2.0. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: f094d58deb6b4489f1ed9db12baca95fff641929.
- Data (UTC): 2026-12-13.
- Veredito F9: accepted.

A condição do parecer para esta etapa (jornada completa do CI em Chromium e Firefox) foi satisfeita no run indicado acima.
