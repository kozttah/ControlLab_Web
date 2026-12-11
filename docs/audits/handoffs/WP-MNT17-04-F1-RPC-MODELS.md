# WP-MNT17-04-F1-RPC-MODELS · Handoff F9

**Escopo.** Modularização da fachada de modelos e do roteador RPC (F1, CL-DIR-001 §4 e Apêndice E). Base `1f230846e6ec6709d23449a2ede380b6b2c33aab`; candidato `c3ba2a4f3b59f5ef29d7dd0f5648d6a03d006749`. Os contratos F1/F7/F8 permanecem em v1.0; entradas, saídas, hipóteses matemáticas, limites de maturidade e envelopes de erro não foram ampliados.

Separação coesa: fachadas `models.py` e `rpc.py` agora têm 47 e 614 linhas, respectivamente. Modelos de identificação, lineares, fuzzy e de experimentos têm módulos próprios; o catálogo e o roteamento de operações usam um único registro. Foram verificados os 10 elementos de topo anteriores de modelos e 49 de RPC em AST, normalizando apenas a ordem dos nomes em imports locais. O comparativo antes/depois tem 90 respostas RPC (82 operações registradas com entradas mínimas, sete êxitos preenchidos e uma operação desconhecida) e quatro projetos dos manuais; normaliza apenas timestamps voláteis. Ambos os arquivos têm SHA-256 `f7fec6c53795b93b8235549a475e620c02c774c6ad27c983cac4da6871553ff4`. Não é uma demonstração exaustiva de equivalência.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Fachadas e nomes de operação preservados. F9 validou os 90 envelopes comparados com `rpc_response.schema.json`; a referência de TS e as operações de capacidades seguem com a mesma superfície pública. |
| 2. | Resposta de frequência com sucesso e a mesma operação com dados ausentes verificadas por F9: status, diagnósticos, proveniência, avisos e erro continuam no envelope. A operação desconhecida foi comparada com a base. |
| 3. | Não houve nova otimização; fixtures analíticas existentes continuaram aplicáveis. F9 inspecionou igualdade estrutural das definições transferidas sem substituir essas referências. |
| 4. | F9 executou confrontação independente em três frequências por meio da forma fechada (G(s)=1/(s+2)), tolerância relativa de (10^{-13}) para partes real e imaginária, e verificou que entrada incompleta não produz falso sucesso. |
| 5. | Os 17 caminhos alterados pertencem a `control_lab/core/` ou `tests/unit/f1/`. Não houve alteração de fixtures, mocks ou valores de referência existentes. `git diff --check` limpo. |
| 6. | Evidências da frente: 12 testes de reidratação e modelagem TS executados no Chromium/Pyodide real; F9 repetiu F1 e as fixtures ouro em CPython (300 testes passaram). Sem alegação de paridade completa de navegador neste pacote. |
| 7. | Nenhum schema mudou. Quatro projetos `.ctrlab` de documentação (ANFIS, identificação, H∞ MIMO e PDC) preservaram tipos, JSON, identidade, imutabilidade e hashes dos datasets no round-trip. |
| 8. | Execução da frente: 288 F1, 51 testes de oráculos, mypy (101 fontes), build verificada (46 ativos). F9 confrontou os arquivos no wheel produzido com os bytes do checkout candidato, além de validar o hash do corpus. |
| 9. | Nenhuma maturidade de método foi promovida; o catálogo de capacidades e os resultados do ensaio diferencial permaneceram iguais. Sem alegação de aceleração ou benchmark de desempenho. |
| 10. | Restrição de cobertura registrada acima. A integração F9 deve podar somente dívidas de formatação Ruff removidas mecanicamente dos arquivos de origem, verificar a guarda e manter CI A–G antes de publicar. |

## 5. Registro de aceite

- Revisor independente: F9, revisão de integração.
- Commit SHA auditado: `c3ba2a4f3b59f5ef29d7dd0f5648d6a03d006749`.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Aceite restrito à refatoração de F1 com compatibilidade demonstrada no escopo acima. Não implica aceite de fase, bypass de gate ou deploy.
