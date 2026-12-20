# Handoff F7 para F9 · WP-P13-PERF-06-F7-TRACE

Candidato de produção sobre `b2e36d5e4d01e1b9c5c9c779d3c924de2ae536b9`; não constitui aceite da F9 ou qualificação de velocidade.

## Execução e medição

A ponte confiável do Worker entrega os kernels opcionais ao contrato interno da F1, sem alteração dos DTOs de entrada. O módulo genérico real executa busca gulosa, proposta GN, avanço retido e VJP retida, composição, MLP do ator (forward e VJP) e adjunto de trajetória. O crítico, Adam, adaptação do lote, orquestração de trajetória e seleção de ramos continuam em Python. O grafo é validado uma vez. As arenas reutilizam os buffers por operação e solicitação; a busca e o GN usam dois slots tipados por instância do módulo, reutilizados com callbacks descartados no fim. Os views de saída são reabertos depois de callbacks reentrantes. O módulo continua sem imports obrigatórios, e os exports de menor nível seguem disponíveis quando não há os opcionais.

O resultado de treino pelo Worker mantém os estágios e contadores científicos verificados pela F1 e acrescenta aos contadores do estágio `bridge_*_calls`, `bridge_*_rows`, `bridge_copy_bytes` e `bridge_measured_us`. A primeira chamada de forward ou VJP da MLP inicia os registros do ator. Cada chamada de busca gulosa delimita explicitamente um escopo síncrono do crítico/professor, inclusive a sonda após Adam; também abrange as chamadas aninhadas e restaura o estágio anterior ao retornar ou falhar. O prefixo bridge não participa da qualificação do motor. Somente operações bem-sucedidas entram nessa medição. Os microssegundos somados são o tempo medido no bridge, descontando intervalos aninhados medidos; não são o tempo total do estágio nem uma estimativa do desempenho de Rust isolado. Bytes são o volume de payload tipado que efetivamente atravessa a fronteira da memória Wasm em operações bem-sucedidas (f64 = 8; máscara i32 = 4; valores produzidos no host não contam), não RAM total, alocações de NumPy, cópias internas do motor, custo de carga ou contagem de bytes de configuração. Os contadores de retornos escalares de fronteira/GN e fallbacks de rede/avaliação vêm do produtor numérico e mantêm a distinção e a razão registrada pela F1 quando disponível; um contador de fallback sem razão específica não permite atribuir nova causa.

Chromium 158, Pyodide real e build limpo servido em `/preview/`: exemplo de seis estados e GN ligado, 2 atualizações e perda ativa de trajetória no ator. Crítico em Rust solicitado executou 5 buscas, 5 propostas GN e reaproveitou 1.200 linhas de RK4. No estágio do ator foram observados 8 forward MLP, 8 VJP MLP e 2 adjuntos de trajetória. Controle Python sem operação Wasm; sem módulo (HTTP 404 no mesmo trajeto de UI/Worker), Rust explícito recusou o cálculo com `UNSUPPORTED_MODEL` e motivo `wasm_unavailable`, sem resultado Python. O teste focado local não certifica a meta de 3×: neste ensaio exploratório Python/híbrido levaram cerca de 0,264/0,236 s no crítico e 0,168/0,167 s no refinamento, ordem fixa e sem série estatística.

## Checklist do Apêndice E

| Item | Evidência de produção |
|---|---|
| 1 | Somente arquivos do Worker, testes F7 e este handoff. |
| 2 | Seleção e fallback continuam regidos pelo contrato F1; não há callbacks no DTO. |
| 3 | Módulo real testado por exportações da ABI 1, sem trocar dinâmica, objetivo ou tolerâncias. |
| 4 | Dimensões, buffers e limites validados antes das chamadas; arena limitada por lote. |
| 5 | Testes analíticos com Wasm compilado para composição, RK4 retida, busca/GN, forward e VJP de MLP e adjunto. |
| 6 | Ponte usa vistas síncronas, reabre saída após reentrada e libera arenas/proxies. |
| 7 | Cancelamento não contabiliza operação falha; buffers e funções da tabela são limpos ao encerrar. |
| 8 | Controles de navegador usam o seletor e o Worker de produção; 404 negativo real. |
| 9 | Cadeia de typecheck, despacho, F7 e teste da fase executada sem alterar gates. |
| 10 | Benchmarks repetidos, qualificação por perfil e decisão final ficam com F9 no WP07. |
