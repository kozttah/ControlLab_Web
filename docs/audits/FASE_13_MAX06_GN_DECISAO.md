# MAX-06 — Decisão técnica sobre o Gauss–Newton convencional

**Escopo: evidência intermediária.** MAX-06 permanece pendente. A proposta algébrica do Gauss–Newton convencional, seu solve e as decisões de admissibilidade continuam no Python. Este recorte não altera o Automático nem a rota de VI e não integra a proposta nativa ao Worker.

## O que foi integrado

- [114821f1](https://github.com/kozttah/ControlLab_Web/commit/114821f1df1c05873f7e2e14e628d8a029f1a9ed): identificação interna dos lotes GN elegíveis, preservando a interface dos demais adaptadores; três regressões focadas com GN ligado, desligado e adaptador legado.
- [5ac80f9](https://github.com/kozttah/ControlLab_Web/commit/5ac80f9caab30ee5e27dd11b24d7fd63c10ea8be): cálculo tardio, único por proposta, do fator de escala `exp(-reference)`. No caso de duas coordenadas livres exercitado pelo teste, as chamadas ao exponencial passaram de 10 a 6. Sem nova travessia de dados.
- [f19df4d](https://github.com/kozttah/ControlLab_Web/commit/f19df4d32cd25001622afb4554d63719230ddc7e): escrita direta das colunas de J, eliminando os dois vetores temporários explícitos e a atribuição final por coluna. A ordem F64 das operações foi preservada no teste. Não se mediu pico de memória.

## Tempo, no recorte medido

Um caso de GPI convencional 6×2 em CPython, seis pares aquecidos e ordem balanceada (três A→B, três B→A). A era a versão anterior a ambas as mudanças no host; B continha as duas. Ambos usaram a mesma biblioteca nativa pré-compilada, um thread de matemática e a mesma instrumentação. A checagem de autoria encontrou resultados científicos idênticos, descontados os campos de tempo, e os mesmos contadores por par (11 chamadas do driver GN, 568 avaliações de estêncil, 136 tentativas de passo e 111 aceites). A F9 recalculou as estatísticas a partir dos pares, sem reexecutar esse benchmark.

| Métrica (razão tempo A/B) | Mediana | IQR | B mais rápido |
|---|---:|---:|---:|
| Treino completo CPython | 0,98782 | 0,02472 | 2/6 |
| Driver GN, inclusivo | 0,99424 | 0,02122 | 2/6 |

Não observamos ganho detectável neste recorte. O tempo inclusivo engloba callbacks, propagação, avaliação e ordenação; não mede só a montagem de J. Isso não é uma medição no Worker nem um teste de equivalência de desempenho.

## Por que a proposta nativa ficou pendente

No contraexemplo sintético, mudar apenas o solve linear cruzou uma fronteira de admissibilidade e alterou o comando escolhido. Também se observou diferença de 1 ULP no exponencial com o mesmo argumento entre os runtimes. Não foi identificada uma interface estável para chamar, no motor Rust, o mesmo solve stock do NumPy/Pyodide. O OpenBLAS distribuído pertence a outro heap; a presença de um símbolo não comprova ligação nem paridade de decisões.

O protótipo de retenção foi reproduzido pela F9 com `WebAssembly.Memory`: dois slots mantiveram dados distintos após sobrescrita e crescimento da área temporária; referências inválidas foram recusadas. O ramo do teste marcado como backend não verificado não emitiu ação. Trata-se de um falsificador sintético de armazenamento, não de um detector de ambiguidade, um alocador real, integração do Worker, ou evidência de redução de cópias.

**Próxima condição para avançar:** produtor e consumidor devem compartilhar os dados na mesma sessão, com limites reais e validade de cada referência, e o caminho nativo deve preservar a decisão de aceitar/rejeitar o passo ou encaminhar o caso não qualificado ao Python antes de emitir ação. Só então cabe medir bytes efetivos e tempo de treino no Worker. No desenho direto de ida e volta, o protótipo estimou 120 B de entrada e 48 B de saída por proposta unitária com duas coordenadas livres; esses bytes não são uma medição do runtime. Até resolver essa travessia e a compatibilidade numérica, não habilitar a proposta nativa nem marcar aceite.
