# Handoff F8/F9 — WP-PH15-05I-F8-WORKSPACE-COMPOSE-PDC-OBSERVER-UI

## Uso

No Workspace, abra **Interconectar → Compor PDC + Observador TS**, selecione um PDC e um observador TS registrados e escolha **Compor e registrar**. As revisões das fontes são explícitas. O diálogo verifica período, dimensões e revisão da planta; o motor confirma as hipóteses e fornece o aviso de estabilidade. O controlador dinâmico resultante tem selo dedicado em **Controladores Projetados**. É uma realização nominal mais os dados passivos da lei agendada, não uma execução não linear ou certificação da malha. Para evitar confusão, não aparece como controlador LTI no seletor genérico de Interconexão.

## Testes

- TypeScript, build e inventário/integridade de 46 assets aprovados.
- Suíte F8: **152/152**; quatro casos dedicados, incluindo incompatibilidades, retorno sem aviso e fechamento/reabertura com seleção idêntica durante a execução. F9 reproduziu essa última condição em seu próprio ensaio.
- Chromium 158, Worker/Pyodide real: seleção, aviso, cálculo e registro do controlador; Ac conferido contra o caso analítico. Com largura de 390 px, o período incompatível foi rejeitado sem registrar nem criar rolagem lateral no modal.
- O editor de observador conserva `measured_B_vertices` nos dados da fonte, quando calcula a decomposição.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | Usa DTOs canônicos e referências do 05H, sem redefini-los. |
| 2. Diagnósticos | Incompatibilidade e rejeição explícitas; texto dinâmico escapado. |
| 3. Caso analítico | Matrizes e sinal são checados no exemplo sintético. |
| 4. Independência | F9 reviu fluxo, isolamento da modalidade e obsolescência de respostas. |
| 5. Ownership | UI e testes F8; não houve mudança de contratos, ouro ou CI. |
| 6. Runtimes | Suíte F8 e Chromium com Python/Wasm real. |
| 7. Versões | Mantém ID e revisão canônicos; referências históricas exatas. |
| 8. Evidência | Comandos e resultados acima. |
| 9. Maturidade | Selo experimental no composto e aviso antes e depois da execução. |
| 10. Limites | Controlador nominal com regras e modelos em metadados; sem análise conjunta implícita. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `9aadc5df98ba2eb4000262d380d0f7eb3d1d5248`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
- Escopo: T-UI-01 e T-PH15-05, composição no Workspace.
