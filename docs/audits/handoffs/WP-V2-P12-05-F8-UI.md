# WP-V2-P12-05-F8-UI · Parecer F9

Aceite da separação dos comandos de treino na interface (`Treinar crítico (VI harmônica)` e `Treinar/refinar ator`), preservação dos IDs e fórmulas e alinhamento dos rótulos dos atalhos `A`–`F` conforme a Seção 13.2.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `web/features/optimal_control/view.ts` expõe o rótulo `VI harmônica + refinamento do ator` e separa os comandos de treino do crítico e do ator sem exigir ator na primeira etapa nem criar diagnóstico fictício. |
| 2. | `web/features/optimal_control/actor_loss.ts` atualizado com os termos exatos da tabela da Seção 13.2 para os atalhos `A`, `B`, `C`, `C+`, `D2`, `D4`, `D8`, `D16`, `E` e `F`, preservando os códigos (`value`) e as fórmulas exibidas. |
| 3. | Alteração exclusiva na perda/arquitetura do ator mantém o crítico compatível em sessão; alterações científicas da VI invalidam a associação conforme exercitado no E2E real. |
| 4. | `tests/e2e/test_actor_loss_close.py` (3/3) comprovou em navegador real com Worker Pyodide o treino separado em duas etapas, seleção de atalhos (`D4`, `A`) e reabertura sem pesos fictícios. |
| 5. | Alterações restritas a `web/features/optimal_control/actor_loss.ts` e `docs/audits/handoffs/WP-V2-P12-05-F8-UI.md`, dentro de `allowed_paths`, sem tocar oráculos ou contratos. |
| 6. | Executado com `npm --prefix web run build`, `typecheck` (154 arquivos TS), `lint:dom-sinks` (205 sítios legados, zero novos), suíte completa web (58 arquivos de teste) e Playwright/Pyodide (`tests/e2e/test_actor_loss_close.py`). |
| 7. | Compatibilidade retroativa de layouts, seletores e projetos legados preservada em toda a suíte web. |
| 8. | Comando oficial `npm --prefix web run typecheck && npm --prefix web test && python3 -m pytest -q tests/e2e/test_actor_loss_close.py`: PASS (58/58 arquivos web + 3/3 E2E em 32.13s). |
| 9. | Aceite de F8 não substitui a bateria completa nos dois navegadores (Chromium e Firefox), recursos e fechamento documental do `WP-V2-P12-06-F9-CLOSE`. |
| 10. | Atalhos `A`–`F` exibem explicitamente `pré-treino → refinamento` onde as etapas diferem e mantêm as sugestões dependentes do custo. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `d3dc4738977244d0468dd40656eb827229d9dcb9`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
