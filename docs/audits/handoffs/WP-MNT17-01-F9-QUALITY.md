# WP-MNT17-01-F9-QUALITY · Evidências de integração

**Frente:** F9 · **Escopo:** verificações estáticas e suíte web, sem mudança de API ou de comportamento científico.

- **Tipagem:** preservados `mypy -p control_lab`, resolução normal e verificação de imports internos. Um autoteste exige que um argumento de tipo incompatível ao chamar um modelo de outro módulo seja rejeitado com `arg-type`; não altera supressões ou contratos.
- **Formatação:** o fluxo já rejeitava blocos novos. Agora também executa `ruff format --check` em todo arquivo descoberto sem dívida, inclusive arquivos cujo último bloco foi removido. A baseline exata encolheu de 2.606 para 2.555 blocos (menos 51, em seis arquivos permitidos de F9), sem entradas novas. Comparada a AST Python, a limpeza mecânica é estruturalmente idêntica. No checkout validado: 153 arquivos com dívida; 86 atendem ao check estrito.
- **Web:** a análise AST existente captura também referências de escrita de markup extraídas por padrões de binding de `document`. O teste de integração diferencia esse caso de um `write` genérico. Inventário do produto permanece em 213 ocorrências. Não foi instalado um linter adicional: a lacuna concreta foi coberta pela guarda já em uso e testada sem ampliar a baseline. A análise continua sintática, não rastreia alias arbitrários e não substitui testes do navegador ou a revisão de dados externos.
- **CVXPY:** Job C confirma import no mesmo `python3` que Node usa e define `CL_REQUIRE_CVXPY=1`, preservando a exigência CI. O guia de manutenção explicita como obter a mesma exigência localmente.
- **Handoff:** dependências aceitas, caminhos do pacote respeitados, zero mudanças em fixtures/verdades de referência, formatos do produto e código produtor. Sem mudança de desempenho do motor ou nova evidência de release. Reverter o commit reverte os gates e a limpeza sem migração.

## Dívida Ruff restante por frente anterior à integração

| Frente / majoritariamente proprietária | Blocos |
| --- | ---: |
| F1 · Núcleo, IO, diagnósticos, testes unitários | 705 |
| F2 · Espaço de estados e testes unitários | 233 |
| F3 · Frequência e testes unitários | 263 |
| F4 · Identificação e testes unitários | 95 |
| F5 · Fuzzy e testes unitários | 355 |
| F6 · Otimização, solver experimental e testes unitários | 398 |
| F9 · Scripts, auditoria, setup e suítes não unitárias | 506 |
| **Total** | **2.555** |

F7/F8 não possuem dívida Python unitária equivalente. A regra é reduzir a dívida
ao tocar os módulos apropriados, sem reformatação em massa. O inventário não é
meta de divisão de código. A verificação exata de escopo consta na baseline
versionada `scripts/check_python_format_baseline.json`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Somente caminhos da F9 previstos no pacote; alterações Python de formatação verificadas por igualdade de AST. |
| 2. | Mypy em modo pacote com checagem inter-módulos; autoteste rejeita um argumento incompatível atravessando a fronteira. |
| 3. | A baseline Ruff continua aceitando apenas o débito legado exato, sem novos blocos. |
| 4. | Autotestes independentes cobrem arquivos limpos, dívida nova e dívida aposentada; oráculos científicos ficaram intactos. |
| 5. | O inventário AST reconhece referências de escrita de HTML em `document`; o principal fica em 213 até a refatoração F8. |
| 6. | A suíte Node exigiu CVXPY e executou 182 testes F8 sem saltos; 69 arquivos TypeScript tipados na frente. |
| 7. | Job C importa CVXPY explicitamente e precisa dos resultados do mesmo intérprete que os testes Node usam. |
| 8. | Sem schema, fixture, compilador científico ou ajuste de tolerância; não há ganho de desempenho declarado. |
| 9. | A análise de DOM não substitui rastreamento de aliases arbitrários nem verificação no navegador. |
| 10. | Integração podou exclusivamente o débito eliminado, incluindo as duas fachadas F1, e mantém os gates A–G. |

## 5. Registro de aceite

- Revisor independente: F9 (validação de integração).
- Commit SHA auditado: `bf9e4de39aeb2483a3640175dcb0edc732011a65`.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
