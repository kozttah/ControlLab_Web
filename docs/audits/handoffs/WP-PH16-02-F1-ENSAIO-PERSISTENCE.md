# Handoff F9 — WP-PH16-02-F1-ENSAIO-PERSISTENCE

Definição e resultado canônicos, RPCs de PI e execução, arquivo .ctrlab passivo, revisão exata e reexecução com identidade de resultado separada. O importador valida referências e coerência antes de trocar a sessão, sem resolver a trajetória.

Ruff passou, mypy em 22 arquivos sem erros e 262 testes F1 em CPython. A F9 repetiu os 16 casos dedicados, incluindo mutações com hashes recalculados (dt, dimensões, feedthrough, sinal, unidades, x0, r, d, u e requisitos) e arquivo legado. A validação rejeitou insumos incompatíveis ou resultados incoerentes; falhas numéricas em configurações válidas são arquiváveis.
[CI integrado (A–G e logs)](https://github.com/kozttah/ControlLab_Web/actions/runs/47845623646). Este registro não encerra o WP07.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | DTOs do WP01, validação estrita e RPCs em uso no Worker. |
| 2. Diagnósticos | Diagnósticos sem confundir falha parcial e aceite de requisito. |
| 3. Caso analítico | Arquivo com referência conhecida e série alterada de forma controlada. |
| 4. Independência | F9 testou independentemente mutações com hashes válidos. |
| 5. Ownership | Escopo F1 core/io/diagnostics e testes; nenhum fixture ouro alterado. |
| 6. Runtimes | CPython e evidência complementar de reabertura no navegador. |
| 7. Versões | Tipo aditivo e schema 1.0.0; arquivos legados preservados. |
| 8. Evidências | 262 testes F1, incluídos 16 dedicados, mais mypy e Ruff. |
| 9. Maturidade | Reexecução conserva as evidências anteriores; não promete estabilidade. |
| 10. Limites | Cotas do pacote e referências incompletas ou incompatíveis são rejeitadas. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `4f175b48c26dfd48eed2343810d944c9db51fb78`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
