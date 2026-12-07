# Handoff F7/F9 — WP-PH15-05H-F7-COMPOSE-PDC-OBSERVER-BRIDGE

## Contrato

`composePdcObserver` chama `core.compose_pdc_observer` via RPC 1.0. Aceita PDC e observador inline ou referências exatas e escopadas por projeto e tipo. A resposta preserva o DTO DynamicController e o aviso de que a aproximação nominal não garante estabilidade conjunta. O cliente não registra o resultado implicitamente. No Mock, a entrada consta como beta; sem engine, a operação falha com SOLVER_UNAVAILABLE em vez de simular uma lei de controle.

## Verificações

- `npm --prefix web run typecheck`: passou.
- `node scripts/run_web_tests.mjs --scope f7`: **97/97**, 13 arquivos e nenhuma omissão.
- F9 repetiu os casos focados CPython/Mock: 2/2. Referências históricas retornam o material original; revisões ausentes, outro projeto, alias ambíguo e tipo incorreto falham com diagnóstico. A validação manual das matrizes do ensaio deu Ac=-40 ou -4 conforme a polaridade.
- Chromium 158 com cliente e Web Worker reais: duas refs canônicas retornaram a realização esperada, revisão inexistente retornou VALIDATION_ERROR e o teste confirmou que a chamada não registra um novo controlador.
- `git diff --check` limpo. Nenhum schema, fixture ouro, workflow ou implementação científica foi alterado.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | Payload e retorno tipados; nomes e formas preservam RPC 1.0. |
| 2. Diagnósticos | Falhas de alias, escopo, revisão, tipo e ausência de backend tipadas. |
| 3. Caso analítico | Teste usa matrizes e resultados esperados calculados à mão. |
| 4. Independência | F9 repetiu testes e revisou o contrato da ponte separadamente. |
| 5. Ownership | Diferenças somente em ponte, worker, teste F7 e handoff. |
| 6. Runtimes | Testes em CPython e navegador real com Worker/Pyodide. |
| 7. Versionamento | Operação aditiva, sem migração de schemas. |
| 8. Evidências | Comandos, versões e resultados na seção de verificações. |
| 9. Maturidade | Beta no catálogo Mock; sem controlador sintético. |
| 10. Limites | A UI/registro explícito são escopo do 05I; nenhum teste prova estabilidade conjunta. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `58af0384bf918c2301462359c017555486ae65c6`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
- Escopo: T-PH15-02 e parte de transporte de T-PH15-05.
