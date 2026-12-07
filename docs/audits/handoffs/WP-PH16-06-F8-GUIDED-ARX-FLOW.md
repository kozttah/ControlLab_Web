# Handoff F9 — WP-PH16-06-F8-GUIDED-ARX-FLOW

Roteiro da Galeria de Identificação com particionamento treino/holdout, ARX com atraso, validação em dados separados sem refit, revisão derivada explícita e acesso ao comparador.

Quatro testes específicos e typecheck passaram. A execução isolada F8 registrou 156/156 antes da agregação dos últimos testes do comparador. Chromium e Firefox reais confirmaram Galeria → partição → ARX → validar → planta discretizada por identificação (não por conversão implícita de Tₛ) → evento de comparação exato. A jornada integrada Chromium e Firefox confirmou dois PIs e o relatório HTML sem scripts.
[CI integrado (A–G e logs)](https://github.com/kozttah/ControlLab_Web/actions/runs/47845623646). Este registro não encerra o WP07.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | Identificação e derivação reutilizam contratos aprovados. |
| 2. Diagnósticos | Seleção obsoleta, atraso zero e feedthrough incompatível não disparam a comparação. |
| 3. Caso analítico | PRBS 300 pontos dividido em 210 treino e 90 holdout no roteiro. |
| 4. Independência | Separação verificada e sem reestimação na validação. |
| 5. Ownership | Alterações somente nos arquivos F8 da identificação e testes. |
| 6. Runtimes | Mesmo fluxo em Chromium e Firefox com Pyodide. |
| 7. Versões | Revisão e período preservados na passagem para Workspace. |
| 8. Evidências | Teste da jornada e confirmação ao trocar a sessão; relatório arquivado. |
| 9. Maturidade | Comparador permanece beta, retenção de diagnósticos. |
| 10. Limites | Holdout ausente ou seleção alterada exigem nova seleção/validação. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `4f175b48c26dfd48eed2343810d944c9db51fb78`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
