# WP-MNT17-03-F9-ERRORS · Capturas abrangentes no Python

**Frente:** F9 · **Fase:** V2.0 · **Base examinada:** `1f230846e6ec6709d23449a2ede380b6b2c33aab` · **Resultado:** auditoria aceita após integração. Este pacote é análise e prevenção de regressão; não muda código científico, formatos, casos de referência nem semântica RPC.

O [inventário revisado](../broad-exceptions-baseline.json) registra caminho, símbolo, linha desta base, classe, frente e justificativa para as **32** ocorrências atuais (não usar a contagem histórica como baseline). Todos os casos são `except Exception`; não foram encontradas capturas nuas ou de `BaseException` no produto examinado. Classificação pela consequência, não só pela presença de `return`:

| Ocorrências | Classificação | Evidência e ação proposta |
| ---: | --- | --- |
| 6 | Fronteira com falha explícita | F1: dispatcher (2) e reutilização canônica (1) retornam falha com tipo e sem resultado. F4: `fit_subspace` distingue erro numérico e interno. F6: `verify` distingue essas classes; CVXPY inclui `numerical_error`, `raw_status` e aviso. Preservar na refatoração. |
| 14 | Falha explícita, tipo potencialmente enganoso | F4 (11): `handle_id_failure` entrega `VALIDATION_ERROR` mesmo para exceção inesperada. F6 (3): `solve`, `recover_controller` e solver educacional tratam exceção inesperada como inconclusão numérica. Propor pacotes corretivos separados para distinguir erro interno de entrada ou de não convergência, com teste de injeção de falha e preservação de `raise_on_error`. |
| 5 | Metadado opcional sem diagnóstico | F6: versões ausentes viram `None`; não alteram matriz, objetivo ou certificado. Propor capturar apenas `PackageNotFoundError` (e qualquer exceção esperada que se documente) e reservar diagnóstico para metadado quebrado. |
| 3 | Detecção de dependência com fallback silencioso | F6: importação de Clarabel/CVXPY e consulta a solvers disponíveis podem confundir pacote ausente com pacote quebrado. Propor estado/aviso distinto para falha inesperada de importação/detecção, mantendo a opção offline. |
| 2 | Rejeição silenciosa de candidato | F3: `_solve_hinf_care` ignora falha do primeiro/tentativas ARE ou interrompe o refinamento Lyapunov e pode usar um candidato anterior. Esse candidato passa por testes de estabilidade e resíduo, mas uma exceção inesperada pode ficar oculta. Propor testar falha algébrica esperada e falha inesperada separadamente; preservar a melhor solução certificada registrando o motivo. |
| 2 | Telemetria opcional silenciada | F6: callbacks de progresso, diretivas primal-dual/HSDE. `iter_log` é escrito antes da chamada; o erro do callback não muda o cálculo, mas deve ser rastreável. Propor aviso único de falha na telemetria sem abortar a solução nem confundir com erro numérico. |

Em sondagem CPython com `handle_id_failure(RuntimeError("audit-probe"))`, o resultado foi `failure`, `data=None`, `VALIDATION_ERROR`; com `raise_on_error=True`, foi levantada `ValidationError` encadeada ao `RuntimeError`. Isso confirma erro de classificação, não um resultado bem-sucedido. Nos fallbacks acima, o diagnóstico decorre da leitura dos blocos e chamadores, não de uma alegação de erro matemático observado.

## Guarda e evidências

- `python scripts/audit_broad_exceptions.py`: 32 capturas revisadas, nenhuma nova ou modificada. `--json` produz um inventário bruto para revisão, sem sobrescrever o baseline.
- `python scripts/project_governance.py && python -m pytest tests/integration/test_audit2_governance.py -q`: **17 passaram**; 188 pacotes aceitos e 215 registrados antes da integração deste trabalho.
- `python -m pytest tests/oracles/test_broad_exception_audit.py -q`: **3 passaram**; inclui formas nuas, `BaseException`, tupla, `builtins`, exceção específica excluída e regressão de duplicação/modificação.
- A guarda está na suíte de oráculos do fechamento, e pode ser chamada pela futura consolidação de CI. Não muda workflow neste pacote. A chave conta ocorrências pelo AST da cláusula, permitindo mudanças de linha, remoção ou movimentação sem alteração de semântica; aumentar o número ou editar a cláusula requer revisão. Não é análise de fluxo: não resolve aliases, nomes dinâmicos, `contextlib.suppress` ou falhas antes da cláusula; não substitui testes comportamentais/F9.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Escopo restrito a auditoria e guardas. |
| 2. | Inventário verificou cada fronteira da base. |
| 3. | Sonda de RuntimeError não produziu falso sucesso. |
| 4. | Oráculo AST cobre formas amplas e específicas sem usar código científico. |
| 5. | Nenhum valor esperado de produto alterado. |
| 6. | Guarda importável e executável no ambiente CPython. |
| 7. | Sem alteração de schema ou persistência. |
| 8. | Regressões de edição e duplicação foram verificadas. |
| 9. | Nenhuma alegação de execução em produção ou mudança científica. |
| 10. | Os diagnósticos e próximos testes por frente estão no inventário. |

## 5. Registro de aceite

- Revisor independente: F9 (validação de integração).
- Commit SHA auditado: `763868bf2851159c6f5e629835c2aa0d7e2ff7cd` (candidato) e `f2584cb060ca894f18519d1d1af43408792a5060` (integração).
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Reverificado no checkout integrado: 22 testes de governança, baseline e oráculos passaram; a guarda reconheceu 32 capturas e a checagem de formatação passou. Escopo do aceite: revisão de exceções e proteção estática. O CI A–G permanece obrigatório para deploy.
