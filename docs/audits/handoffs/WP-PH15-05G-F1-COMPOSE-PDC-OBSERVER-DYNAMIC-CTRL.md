# Handoff F1/F9 — WP-PH15-05G-F1-COMPOSE-PDC-OBSERVER-DYNAMIC-CTRL

## Contrato e resultados

A operação beta no motor `core.compose_pdc_observer` aceita exatamente um `pdc` (ou `pdc_ref`) e um `observer` (ou `observer_ref`), com `options` vazio. Referências em CPython são escopadas por projeto, id e revisão; a ponte Web fica no 05H. O retorno é `warning` com `result.controller` e `result.separation_warning`; hipóteses inválidas retornam erro tipado.

As matrizes nominais são médias aritméticas nas bases adequadas. O controlador `y → u` tem `Ac = Am + s·Bm·K − L·Cm`, `Bc = L`, `Cc = K`, `Dc = 0`. O motor de interconexão aplica o sinal `s` à saída do controlador; ele não está embutido em `Cc`. A realização não inclui porta de referência. Os ganhos, modelos, regras e necessidades de estimação ficam na proveniência passiva. A avaliação da lei agendada depende da revisão exata do modelo fonte; DTO legado sem `B_i` informa que essa base deve ser recuperada da planta. Não se declara reconstruibilidade de premissa nem estabilidade conjunta.

- Ruff 0.11.13, mypy 1.15.0 e toda a suíte F1: **239 testes passaram**, 12 novos casos. Os envelopes RPC e controlador passaram no schema existente.
- F9, independentemente: 12 avaliações MIMO do estado derivado e saída, com portas invertidas e erro absoluto zero; cadeia real em CPython de derivação TS, síntese do observador e composição canônica passou e preservou duas matrizes de atuação medidas.
- Chromium 158/Pyodide: Web Worker de teste carregou a wheel de produção e chamou o dispatcher para ambos os sinais e para `dt` incompatível; matrizes analíticas e aviso corresponderam, e o terceiro caso retornou `HYPOTHESIS_VIOLATED`. O cliente de produto e as referências Web não foram antecipados no 05G.
- Build artefactual: inventário e integridade dos 46 assets verificados.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato e consumidores | DTO canônico e RPC 1.0 compatíveis; ponte F7 cabe ao 05H. |
| 2. Diagnósticos e proveniência | Falhas de premissa, dimensão e período tipadas; retorno nominal com aviso. |
| 3. Caso analítico | Matrizes esperadas explícitas para polaridades positiva e negativa antes da implementação. |
| 4. Oráculo independente | F9 expandiu diretamente a lei MIMO e verificou cadeia real do motor. |
| 5. Ownership | Implementação/testes estritamente F1; schemas, fixtures ouro e CI inalterados. |
| 6. CPython e Pyodide | Suite F1 e chamada ao dispatcher da wheel em navegador real. |
| 7. Versão e migração | Mudança aditiva; objetos canônicos existentes continuam válidos. |
| 8. Evidência | Comandos, versões, contagens e resultados acima; as matrizes analíticas estão nos testes. |
| 9. Maturidade | Candidata beta; não promove estabilidade, estimação ou simulação certificada. |
| 10. Limites | Validação em malha fechada e resolução de premissas explicitamente não garantidas; bridge e interface nos pacotes seguintes. |

## 5. Registro de aceite

- Revisor independente: frente F9 (oráculo e cadeia CPython); Maestro (evidência Pyodide e integração).
- Commit SHA auditado: `3cb8dec141cdc7884f081dde4e17e0f1522750cc`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
- Escopo: T-PH15-01 e T-PH15-05 para o motor de composição do 05G.
