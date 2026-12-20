# Parecer independente F9 · WP-P13-PERF-02-F1-RPC

A árvore avaliada, `404c33c12a7a398966c5eed4395278a7d23ae068`, contém o patch F1 em cima de `7f4074918890f6767007281fc54f7fcc2acc5898`. Comparei os arquivos preparados com o escopo e verifiquei `git diff --cached --check`.

**Cadeia exata:** 17/17 em `python -m pytest -q tests/unit/f1/test_rust_execution_contract.py tests/unit/f1/test_rust_meshless_rpc.py`, sem skips. **Contraprova F9:** usei os dois kernels Rust nativos, com instrumentação nos callbacks internos reais, por meio do `dispatch` de produção Python, sem mockar o treino. Rodaram crítico isolado, reajuste com seu snapshot congelado e treino conjunto. As três requisições forçadas produziram 27.085 chamadas VI e 14.285 VJPs ao todo, com proveniência positiva em cada etapa esperada e zero atualizações VI atribuídas ao crítico reutilizado. Python explícito/padrão e automático conservador não acionaram os callbacks. Ausência ou presença de adaptador não chamável falhou sem treino forçado; cancelamento anterior ao treino não acionou callback. A suíte exata inclui cancelamento durante treino, recuperação do lock e recusa de execução forçada sem contadores efetivos.

## Checklist do Apêndice E

| Item | Área | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | Contrato | Testes de contrato e três chamadas pelo despacho, respeitando assinatura do snapshot e adaptador interno. | CONFORME |
| 2 | Proveniência | Caminhos reais | Contadores nativos observados; estágios distinguidos; recusa por ausência de adaptador ou execução, e cancelamento explícito. | CONFORME |
| 3 | Oráculos | Controle negativo | Valores esperados: zero callbacks quando Python/auto ou não elegível; execução real positiva apenas por etapa chamada. | CONFORME |
| 4 | Independência | Auditoria | F9 executou o treino real com adaptador nativo independente e instrumentação externa às contagens retornadas pelo despacho. | CONFORME |
| 5 | Ownership | F1 | Mudanças nos RPCs F1, teste novo associado e handoff; nenhuma alteração de ouro ou de tolerâncias. | CONFORME |
| 6 | Ambiente | Perfil anunciado | CPython com Rust nativo aprovado; a ligação e validação Pyodide/Worker pertencem a WP03. | CONFORME |
| 7 | Compatibilidade | Schemas | Sem mudança de versão ou funções no JSON. Python padrão, explícito e automático conservador verificados. | CONFORME |
| 8 | Evidência | Reexecução | Cadeia exata 17/17; valores, configuração e delimitação do teste independente registrados. | CONFORME |
| 9 | Maturidade | UI | Nenhum rótulo da UI nem habilitação automática mudou. | N/A |
| 10 | Limites | Riscos | O teste nativo não qualifica execução Web, ganho nem dispositivo; escopo endereçado pelos WPs 03 e 07. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9, sem autoria do patch.
- Commit SHA auditado: `e768d85fa6078d2057cb4d1931630092d3eef6b6` (árvore `404c33c12a7a398966c5eed4395278a7d23ae068`).
- Data (UTC): 2026-12-20.
- Veredito F9: accepted no escopo WP-P13-PERF-02-F1-RPC.
