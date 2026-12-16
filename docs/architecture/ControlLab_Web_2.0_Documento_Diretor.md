# ControlLab Web 2.0 — Documento Diretor de evolução

**Plano de trabalho · branch `main`.** Complementa o CL-DIR-001 para a organização da série 2.0. Não altera o release 1.x. A [fila de fases e WorkPackages](ControlLab_Web_2.0_Fases_WorkPackages.md) enumera escopos e dependências; o [PROJECT_STATE.json](../../PROJECT_STATE.json) é o registro executável.

## Objetivo de produto

Usar o laboratório como vitrine verificável do grupo: exemplo reproduzível, hipóteses, limitações, artigo, autoria e versão do resultado. Preservar o uso local sem backend científico. Não publicar código, políticas, dados ou parâmetros de repositórios privados sem autorização explícita e compatibilidade de licença.

1. **Fase 1 · Refatoração e limpeza.** Incorporar a fila de auditoria, fixar baseline, modularizar núcleo, solver, Worker e interface, e retirar duplicações e testes redundantes somente com evidência. Preservar APIs, RPC, arquivos, exportações, tolerâncias e oráculos.
2. **Fase 2 · Controle ótimo.** Implementar a [proposta técnica da bancada](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md). A fase começa após o aceite da Fase 1, com implementação monoobjetivo e exemplos didáticos em Python no Pyodide.
3. **Aceleração.** O [estudo Numba/Wasm](ControlLab_Web_2.0_Benchmark_Motores.md) fica como evidência histórica, não como frente aberta. A bancada inicial não depende de Numba, Xeus ou módulo Wasm adicional.

4. **Fase 5 · Controle ótimo aproximado.** Estender a bancada para 6 a 20 estados pela [iteração de política generalizada sem malha](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md), preservando a solução com malha até 5 estados. A oferta depende do aceite F9.

A 1.x continua em sua própria linha de release. Portar correções aceitas da 1.x de forma explícita quando necessário, sem transferir experimentos da 2.0 para a linha estável. F9 preserva oráculos, confere paridade motor/interface e valida as jornadas no navegador. Ao fechar cada fase, atualizar README, Wiki e manuais conforme o protocolo vigente.
