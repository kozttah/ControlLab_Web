# Parecer F9 · WP-P13-COV-01-F9-BASE

Aceite exclusivamente da linha de base pré-porte, sem promover capacidade de execução ou desempenho. Evidências e reproduções em [FASE_13_COV_BASE.md](../FASE_13_COV_BASE.md). Candidato do autor ef3af0ec3b4140de7e02dff9b511d0000ebf6b7b, árvore 2b3b6b51d653c993fcc3f029df63007486ed5be1, idêntica à árvore do commit integrado abaixo.

## Checklist do Apêndice E

| Item | Área | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | Grid no navegador | O seletor envia Rust ao RPC de síntese; o Worker preserva a escolha no pedido. | CONFORME |
| 2 | Diagnóstico | Motor efetivo | Seis pedidos Rust executaram um transporte e um Howard Python cada, sem execução Rust. | CONFORME |
| 3 | Referência | Oráculos | Três oráculos reproduzidos: tempo mínimo 1D em duas resoluções e recuperação afim fora dos nós. | CONFORME |
| 4 | Independência | Revisão | Autor e revisor em cópias distintas; revisor conferiu árvore e regenerou a evidência. | CONFORME |
| 5 | Ownership | F9 | Seis arquivos de testes, scripts de medição e evidências nos caminhos autorizados; motor intacto. | CONFORME |
| 6 | Ambiente | Worker real | Chromium 158 no canal de prévia local; build 7e09d5c, sem mudança de código de produção até o candidato. | CONFORME |
| 7 | Compatibilidade | VI aceita | Governança e 18 regressões RPC/VI aprovadas sem editar aceite histórico. | CONFORME |
| 8 | Evidências | Paridade pré-porte | 48 execuções Python com mesmas entradas, nós, níveis e diagnóstico; só variaram os tempos. | CONFORME |
| 9 | Maturidade | Desempenho | Python quente 64,88 ms de mediana na repetição do perfil navegador; plano não atribui ganho ao pedido Rust. | CONFORME |
| 10 | Limites | Escopo | Não verificou Firefox nem desempenho novo em GPI, LQR ou perdas; o fallback histórico não é requisito futuro. | CONFORME |

## 5. Revisão independente

- Commit SHA auditado (árvore preservada): `7f7e1471c8e27fe7d6717ec3d0999509ed171459`.
- Revisor independente: F9, em sessão separada da autoria.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a linha de base pré-porte.
