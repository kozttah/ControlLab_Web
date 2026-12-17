# WP-V2-P06-01-F1-CONTRACT · Parecer F9

Aceite de contrato, limites e arquivos nativos.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | O RPC emite o orçamento separado para ator (73) e crítico (207), conferido pela soma de pesos e vieses de duas topologias distintas. |
| 2. | Campos inválidos produzem erro de validação. Configurações acima do orçamento continuam com diagnóstico específico de recursos. |
| 3. | Contagens obtidas por álgebra, não pelo motor. Artefato nativo histórico fixado por SHA-256, com pesos construídos para saída conhecida. |
| 4. | Referência independente em `tests/oracles/test_meshless_architecture.py`, incluindo topologia inválida e matriz incompatível. |
| 5. | F1 alterou core/IO/testes F1; schema, fixture e oráculos ficaram sob responsabilidade F9. |
| 6. | Contrato exercitado tanto em CPython quanto pela preparação, treino e reabertura no Chromium/Pyodide de 390 px. |
| 7. | Campos opcionais. O padrão explícito [32,32] é canonizado sem os campos, mantendo identidade do arquivo antigo. Dimensões dos tensores são validadas no carregador. |
| 8. | 95 testes integrados em CPython e duas provas novas em Chromium; formatador e Ruff 0.11.13 passaram. |
| 9. | O resultado permanece uma aproximação experimental; não se inferem alcance nem estabilidade a partir do schema. |
| 10. | Importação de pesos de configuração incompatível invalida o snapshot; a comparação de parâmetros e cobertura continua obrigatória. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 90e251f013c51000380715a3769f7d48a2d7b0c1 (árvore candidata `40755b48415ec9bbcef87d3929276166efa08fb9`).
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
- Escopo: aceite dos pacotes produtores e liberação do candidato para a CI da main. Não conclui o pacote de fechamento.
