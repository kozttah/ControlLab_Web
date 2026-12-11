# Handoff F9 — WP-V2-P01-04-F9-SUITES

Consolidação de duas redundâncias demonstráveis sem retirar cobertura científica, casos negativos, controles de segurança nem jornadas. As dependências F9 manutenção herdada, F1 limpeza e F8 limpeza estão aceitas na base. Código de produto, deploy, schemas, fixtures e tolerâncias ficaram fora do diff.

## Mapa antes/depois

| Item removido (node ID) | Evidência substituta e equivalência |
| --- | --- |
| tests/integration/test_governance_and_ownership.py::test_project_state_governance_and_handoff_invariants | tests/integration/test_audit2_governance.py::test_actual_repository_governance_and_audit2_first_selection lê o mesmo PROJECT_STATE e executa validate_state no mesmo root, além da seleção; o comando normativo também executa o validador. Mantidos CODEOWNERS, conflitos de aceite, histórico, ciclos, bloqueadores e validação das evidências. |
| tests/oracles/test_build_pipeline.py::test_build_runtime_lock_closes_transitive_dependencies | tests/oracles/test_build_independent_assets.py::test_independent_runtime_lock_has_complete_transitive_closure preserva versão, seis ativos do runtime, hash do pacote/arquivo, hash de 64 dígitos, tamanho positivo e contém fechamento por DFS a partir das raízes. A checagem direta de dependências em todos os pacotes e a exigência do prefixo jsDelivr exato eram requisitos do teste removido e foram incorporadas explicitamente ao substituto, sem afrouxar nenhuma asserção. |

A coleta comparada por ID mostra **456 → 454** na aceitação (integração 30 → 29, oráculos 418 → 417, segurança 8 → 8); nenhuma outra diferença. O grupo complementar ficou com os **mesmos 110 IDs**: E2E 82, Wasm 26, metamórfico 1 e desempenho 1. Nada foi removido desses grupos nem de testes unitários de produtores. Não havia testes científicos com equivalência total demonstrada; foram mantidos. A proteção cobre listas de IDs e conteúdo das asserções preservadas, não alega cobertura de linhas ou ganho de tempo.

Em ensaio negativo local com cópias temporárias, o substituto rejeitou dependência não travada, ativo duplicado, divergência de hash pacote/arquivo e host HTTPS alternativo com o mesmo caminho da CDN. A versão oficial do lock passou e não foi alterada.

## Checklist do Apêndice E

| Item | Evidência independente |
| --- | --- |
| 1. | Apenas três arquivos de testes no ownership F9; contratos e dados normativos intocados. |
| 2. | Nenhum diagnóstico, erro tipado, status ou proveniência de produto mudou. O caminho de governança de falha permanecia independente e foi mantido. |
| 3. | Nenhum algoritmo alterado. Oráculos científicos e negativos preservados; quatro mutações de dados verificaram a própria suficiência do substituto estrutural. |
| 4. | Mapa auditável por ID e diferença exata de coleta, com paridade dos conjuntos restantes e proteção explícita da CDN e da dependência de cada entrada. |
| 5. | Proibida alteração de tolerâncias, mocks, fixtures, gates e workflows; diff limpo, Ruff check local passou. |
| 6. | Comando exato da frente abrange integrações, oráculos e segurança, incluindo Chromium/Pyodide de segurança. Jornadas E2E e Wasm não foram cortadas. |
| 7. | Sem migração, esquema ou mudança de API, persistência ou pacote científico. |
| 8. | Comando python scripts/project_governance.py && python -m pytest -q tests/integration/ tests/oracles/ tests/security/: 454 passaram sem skips em 103,30 s; governança confirmou 203 aceites em 215 pacotes. Coleta: 454 IDs no gate e 110 IDs complementares preservados. |
| 9. | Sem alteração de maturidade, classificações experimentais, CSP ou risco científico. |
| 10. | Não surgiram novas limpezas de produto autorizadas por esta análise; a limitação PNG já conhecida continua indicada no handoff da manutenção herdada. O CI no pacote integrado permanece obrigatório. |

## 5. Registro da revisão

- Revisor independente: F9 (auditoria de suítes sem alteração científica dos produtores).
- Commit SHA auditado: 9e508dad0bc251b89627ac57dd80ebeb660d56fa.
- Base: 1a15fe87d69743f66c336b344a934104933c428d.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
