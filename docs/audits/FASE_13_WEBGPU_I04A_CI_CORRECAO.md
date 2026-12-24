# Fase 13 — I04A: correção dos gates de CI (F9)

**24/12/2026 UTC — parecer corretivo, não normativo.** A correção preserva o aceite histórico de I04A, sem alterar PROJECT_STATE, orçamento, requisitos de aceitação ou o escopo da frente. Não é uma nova qualificação WebGPU.

Base `0f1234d7f88924d76a516976bc016b74d1d1af71` (produto `40ff7c4c47970ed9aa426716dfd7402049c5d1e3`); candidato independente `a050745d03f58389d7ff6f00da768cb57027eb2f`, árvore `6784f3cbcb35853e543281414071cd7d924f4588`. A comparação delimita três arquivos F6, identificados pelos blobs Git:

- `control_lab/optimization/optimal_control/harmonic_vi.py`: `2208197c44a6e42b88cc45364703fe4e105fc426`;
- `control_lab/optimization/optimal_control/webgpu_batch_continuation.py`: `e45894c52f48763f66a77c288791e58c53b3f8b0`;
- `tests/unit/f6/test_webgpu_batch_continuation.py`: `42d8d9803039315070067e0509c3f985df928123`.

## Causa demonstrada

CI 51502776098, também repetida em 51504389000, falhou em A, B core e B SDP depois de I04A. F9 verificou os ZIPs de evidência B (CRC e SHA256): core artefato 17735027388 `15baa544cc9f52569d253f578f5526c9ee7b05126c0c75f1103568ea1c02a6ce`; SDP artefato 17734588438 `4bbb5ec16b2b194787c24ef176459015e10a75a31b787815c1b51202a4110ad0`. Os JUnit contêm, respectivamente, 2.125 e 1.402 testes, cada um com uma única falha em `tests.oracles.test_broad_exception_audit::test_core_broad_handlers_are_individually_reviewed`, sem erro ou omissão. Não reproduzimos logs brutos. Na fonte original F9 reproduziu a captura abrangente nova `Group.replay` (`BaseException`) e a falha da auditoria.

Em A, F9 reproduziu localmente `mypy -p control_lab` (mypy 1.15.0), cinco erros em 175 arquivos, todos em `harmonic_vi.py`: 319, retorno de gerador anotado como VITargets; 322, 328, 329, 351, uso de yield from incompatível com o tipo anotado. A correção separa a anotação do retorno gerador e a união de callbacks, discriminando o ramo por cast sem operação numérica adicional. Não modifica a ordem de invocação de teacher, os critérios de parada, o algoritmo nem o caminho batch/scalar. Em `Group.replay`, substitui a captura ampla por `try/finally` condicionado ao sucesso: se a avaliação ou reconstrução falhar, fecha a capacidade e propaga a exceção, inclusive KeyboardInterrupt. A proteção não é enfraquecida; o baseline de exceções não muda. O novo teste injeta KeyboardInterrupt e confirma que replay subsequente é rejeitado.

## Revalidação F9 local

CPython 3.12.16 local, NumPy 2.3.5, SciPy 1.17.0, mypy 1.15.0, Ruff 0.11.13 (não é a imagem integral do CI com Python 3.12.14). As duas invocações de mypy do gate A (sete scripts e pacote control_lab, 175 arquivos) passaram. Ruff format baseline: 1.982 blocos legados em 141 arquivos, 392 arquivos passaram estritamente; lint passou. Selftests estáticos 3/3. Auditoria de exceções passou com 33 capturas existentes, nenhuma nova ou modificada. Governança 370/33/400 preservada. Testes direcionados 57/57: 15 dedicados mais oráculo de exceção e regressões actor-loss/VI, harmonic batch, I03. Nenhuma alteração de teste anterior. A execução integral A/B de CI permanece pendente para a árvore de integração; não se substitui essa evidência por este resultado local.

F9 repetiu integralmente os roteiros independentes preservados da auditoria original de I04A: 12 confrontos com traços exatos dos slots, shapes, bytes e fallback escalar, inclusive replay reverso; seis confrontos de Adam e parada por limite/tolerância, com parâmetros, históricos, RNG e avaliações idênticos; stale, cross-session, inputs mutáveis, cancelamento antes/depois de replay em ambas as barreiras, descarte, empate e descida congelada; 24 slots com metadados alterados, vistas canônicas preservadas. Os três confrontos de treino de crítico-only contra a implementação pré-I04A congelada confirmaram DTO/progresso exatos (exceto segundos), avaliações lógicas 3.010, 4.806 e 8.089 para sistemas acoplados de 6×2, 12×4, 20×8. Todos terminaram sem falha. Sem alterações da interface ou da rota produtiva.

## Parecer F9

**Correção aceita no escopo de restauração dos gates A/B**, para os três blobs exatos deste candidato, com verificação posterior do CI normal e preview ainda obrigatória. Não é aceite de I04B, nem prova de rota GPU, aceleração, escolha de motor Automático ou equivalência física. O aceite histórico e seu handoff original permanecem intactos. D/E/G e as demais frentes não são requalificadas por este parecer; nenhuma alteração de stable/EPI/MAX. F9 independente da implementação F6. Nenhum push realizado pelo revisor.
