# MAX15 — Piloto isolado de SIMD128 FP64 no forward da MLP

**Evidência de viabilidade, sem aceite.** O estudo é antecipado, não altera dependências ou critérios de MAX15/MAX16, não habilita SIMD na distribuição, não muda o Automático e não mede desempenho da bancada.

## Escopo e implementação

Fonte Rust stock em `919d354f40e04b0716cbdb1bb8cd1b66b9789882`, com a biblioteca publicada de referência (SHA-256 abaixo). O piloto [patch](evidence/MAX15_SIMD_ACTOR/candidate.patch) acrescenta a feature `pilot-actor-simd` desligada por padrão. No alvo wasm32, a acumulação do forward pode usar `f64x2` para dois neurônios adjacentes; cada neurônio continua acumulando as entradas na ordem original. Multiplicação e adição são separadas. Bias, ativações, guardas e cauda ímpar permanecem escalares. Nenhuma mudança no solve ou na escolha de ação.

Rust 1.100.1 e Node 24.24.0, Linux x86-64, AMD EPYC 9V74. A candidata foi formatada com `cargo fmt` na crate privada (incluindo diferenças de formato preexistentes em outros módulos). A referência candidata escalar e SIMD foram compiladas a partir da mesma fonte formatada. O `llvm-objdump` observou uma instrução `f64x2.mul` e uma `f64x2.add` no SIMD e nenhuma das duas no stock e no controle escalar; nenhuma instrução relaxed SIMD identificada no relatório de desmontagem. A presença de instruções não é prova de execução em toda chamada.

| Binário | SHA-256 |
|---|---|
| Stock | `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d` |
| Candidata escalar | `980c0655c71b6c5586386941af1d586b4d9950804cf40d02ee76d5eaee5812ca` |
| Candidata SIMD | `de950019055194badbd01a645e8e0543873723d7a314443e95103601aa1e2b91` |

## Paridade

A [prova](evidence/MAX15_SIMD_ACTOR/pilot-parity.mjs) chama o ABI real dos três módulos Node. Os buffers comparados (saídas e ativações gravadas, códigos de status, e VJP de parâmetros e entradas nos casos válidos) coincidiram byte a byte em 28 casos, 111 linhas de forward válido e sete chamadas de VJP. Sete arquiteturas, larguras pares e ímpares, zeros com sinal, subnormal, overflow, entrada NaN e contagem de parâmetros inválida. Isso não é garantia para todas as combinações possíveis de NaN ou instruções; não compara trajetórias de uma política ou treinamento no Worker. A F9 repetiu a prova, sem reexecutar os tempos.

## Medição do kernel

As três versões receberam as mesmas entradas e pesos sintéticos, com 60 aquecimentos por braço e 12 blocos de comparação por perfil. Cada uma das seis ordens dos três braços ocorreu duas vezes. A janela cronometrada contém chamadas do forward ABI e seu trabalho de layout/validação e custo da chamada JavaScript. Buffers permanecem residentes; compilação, alocação e cópias estão fora da janela. Os hashes de ativações e saídas coincidiram após aquecimento e ao final; status zero em todas as chamadas. A F9 recalculou as razões por bloco a partir dos [tempos registrados](evidence/MAX15_SIMD_ACTOR/pilot-timing.json), não repetiu o benchmark.

| Arquitetura | Linhas | Chamadas/bloco | Stock/SIMD mediana [IQR] | Pares SIMD mais rápido | Escalar/SIMD mediana |
|---|---:|---:|---:|---:|---:|
| 6–32–32–2 | 32 | 500 | 1,229 [0,032] | 12/12 | 1,240 |
| 12–64–64–4 | 128 | 100 | 1,321 [0,029] | 12/12 | 1,330 |
| 20–64–64–8 | 128 | 100 | 1,327 [0,027] | 12/12 | 1,336 |

O braço escalar candidato teve mediana stock/escalar próxima de 1 nos três casos. O ganho observado é de 23–33% em taxa de execução **deste kernel**. Não é comparável diretamente a WG-01/WG-02: os perfis, kernels e fronteiras dos cronômetros diferem. Não medimos memória do Worker, inicialização, execução ponta a ponta, simulação física ou estabilidade. Próximo gate: integração com detecção de suporte e fallback, a mesma carga e comparação completa no Worker, com verificação de decisões e trajetórias. Nenhum estado de pacote alterado.

## Reprodução

Em checkouts privados da fonte indicada, use Rust 1.100.1 com alvo wasm32-unknown-unknown. Construa a referência stock via build oficial. Em cópia separada aplique o patch experimental com `git apply`, execute `cargo fmt --manifest-path control_lab/optimization/optimal_control/rust/Cargo.toml`, e compile a crate em release duas vezes:

```sh
export RUSTFLAGS="--remap-path-prefix=$PWD=/controllab"
manifest=control_lab/optimization/optimal_control/rust/Cargo.toml
cargo build --locked --release --target wasm32-unknown-unknown --manifest-path "$manifest" --target-dir scalar
cargo build --locked --release --target wasm32-unknown-unknown --manifest-path "$manifest" --features pilot-actor-simd --target-dir simd
# Verificar os hashes dos três binários antes de comparar.
node pilot-parity.mjs STOCK.wasm SCALAR.wasm SIMD.wasm
node pilot-timing.mjs STOCK.wasm SCALAR.wasm SIMD.wasm
```

Use os [scripts de paridade](evidence/MAX15_SIMD_ACTOR/pilot-parity.mjs) e [medição](evidence/MAX15_SIMD_ACTOR/pilot-timing.mjs) fornecidos. Eles são cópias de reprodução em que apenas os caminhos dos binários passam a ser argumentos posicionais; os tempos brutos permanecem da execução original. O script de medição verifica os três hashes. As diferenças de formatação e do ambiente devem ser registradas antes de qualquer comparação nova.
