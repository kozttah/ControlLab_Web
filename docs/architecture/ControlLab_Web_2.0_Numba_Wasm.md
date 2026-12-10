# ControlLab Web 2.0 — Frente A: Numba e WebAssembly

**Proposta v0.1.** A [demonstração da QuantStack](https://notebook.link/blog/numba-in-the-browser/) comprova JIT no navegador em **JupyterLite + Xeus Python/emscripten-forge**. Isso não comprova que Numba e llvmlite funcionem no Pyodide fixado pelo ControlLab, com seu Worker, regras de conteúdo e hosting. [Discussão upstream](https://github.com/numba/numba/issues/3284) e [protótipo de compilação antecipada](https://github.com/Lincoln-LM/numba-wasm-example) são referências, não dependências aprovadas.

## Experimento

1. Fixar ambiente e entradas: versão do app, Pyodide, navegador, equipamento e fixture dos índices/pesos de interpolação e custos. Medir a linha de base atual (NumPy/SciPy no Worker).
2. Tentar um kernel de varredura honesta de Bellman com política fixa. Comparar (a) JIT compatível com o ecossistema WebAssembly demonstrado, sem misturar ABIs; (b) kernel numérico pré-compilado para Wasm chamado pelo Worker, sem trocar o restante do motor; (c) baseline. Se a prova do JIT só rodar em outro runtime, registrar isso separadamente; não trocar o motor inteiro para habilitar uma função.
3. Medir o primeiro uso (download/boot/compilação), execução quente, fim a fim, tráfego e cópias na fronteira, pico de memória, cancelamento e tamanho do artefato. Repetir por caso e informar mediana, dispersão e ambiente real. Comparar resultados, resíduos, pontos absorventes e diagnóstico de não convergência com referência independente. O ganho no desktop CPython não serve de evidência para o navegador.
4. Executar teste de compatibilidade na hospedagem real, sem afrouxar CSP nem permitir código arbitrário do usuário, com Chromium e Firefox e uma medição em aparelho móvel. Preservar execução serial como baseline; não presumir SIMD nem threads disponíveis.

**Gate para substituir o motor:** mais de 3× de ganho no cálculo completo de cada carga (SDP e semi-lagrangiano) em casos representativos, além de paridade numérica, memória, carga fria, cancelamento e integração no navegador. Um ganho em um só solver justifica no máximo estudar aceleração localizada.

**Resultado do primeiro ensaio:** [manter Pyodide e avaliar aceleração isolada para o semi-lagrangiano](ControlLab_Web_2.0_Benchmark_Motores.md). Não há migração de motor aprovada.
