# Handoff F9 — WP-PH16-03-F2-SISO-ENSAIO-ENGINE

Motor SISO discreto, PI por Euler explícito, limitação antes da carga, seis séries na grade por cenário, métricas e requisitos sem conversões implícitas. O validador de vínculos reutiliza as checagens de compatibilidade sem executar trajetória.

Ruff e mypy 1.15.0 passaram; 33 testes F2 passaram em CPython 3.12, NumPy 2.3.5 e SciPy 1.17.0. A F9 comparou oito casos racionais, atol=10⁻¹⁰; verificou as duas falhas numéricas isoladas, callbacks e cancelamento. Sem declaração de estabilidade ou desempenho geral.
[CI integrado (A–G e logs)](https://github.com/kozttah/ControlLab_Web/actions/runs/47845623646). Este registro não encerra o WP07.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | Interface exata da definição e resultado congelada no WP01. |
| 2. Diagnósticos | Limites, períodos e diagnóstico por célula conferidos. |
| 3. Caso analítico | Recorrências manuais e casos com/sem saturação, IAE sem a amostra terminal. |
| 4. Independência | F9 usou oráculo racional e cenário externo, não a saída do motor como esperado. |
| 5. Ownership | Alterações restritas a control_lab/statespace e testes F2. |
| 6. Runtimes | Verificação científica CPython; a execução Wasm do mesmo controlador é evidência complementar do gate integrado. |
| 7. Versões | Contrato 1.0.0 mantido. |
| 8. Evidências | 33 testes e confronto das oito trajetórias. |
| 9. Maturidade | Perfil beta, freio explícito sem anti-windup; não é certificação. |
| 10. Limites | Sem MIMO, multirrate, tempo contínuo ou TS/PDC; falhas identificam a combinação. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `4f175b48c26dfd48eed2343810d944c9db51fb78`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
