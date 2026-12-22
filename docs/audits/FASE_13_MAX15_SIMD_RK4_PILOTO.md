# MAX15 — Piloto isolado SIMD128 FP64 nas atualizações do RK4

**Evidência intermediária; sem aceite ou mudança de configuração.** Após o [piloto da MLP](FASE_13_MAX15_SIMD_ACTOR_PILOTO.md), foi testado o recorte menor do RK4. Fonte Rust stock correspondente a `919d354`, mesmo binário publicado. Não modifica a fila MAX nem o estudo WebGPU.

## Método e paridade

O [patch experimental](evidence/MAX15_SIMD_RK4/candidate.patch) modifica somente as três atualizações intermediárias `x + scale*k` de `rk4_step_retained`, em `vi.rs`. Duas coordenadas independentes em FP64, cauda ímpar escalar; ordem de multiplicação e adição, fita de expressões, custo, passo final, guardas e classificação terminal inalterados. O código explícito é compilado somente com a flag global `simd128`; não há feature habilitada por padrão.

Quatro binários (Rust 1.100.1):
- stock escalar: `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`
- candidato escalar: `4e708088eb5699d08692cae8ac1f7af65494861905765acaebec13c867d09c9e`
- candidato com helper explícito + simd128 global: `0930107f8c5f29bbb578495b6e13df44e2125a3dbc90cfaa2897abc5372f0cf6`
- stock sem patch + simd128 global: `5b3b942c1e2591c38d153ccfa0eb25332c4f34c73bc9ef1e0df8e6dac4561945`

A F9 repetiu a [prova de paridade](evidence/MAX15_SIMD_RK4/parity.mjs) no Node e obteve [JSON idêntico](evidence/MAX15_SIMD_RK4/parity.json): 144 casos por binário, 5.040 linhas (1.886 admissíveis, 3.154 rejeitadas, 430 com indicador terminal), nos ABIs normal e retidos, inclusive domínio retido. Buffers de sucessores, custo, flags e estágios retidos iguais bit a bit nos casos exercitados. Inclui dimensões ímpares/pares, entrada não finita, limites e saídas intermediárias, custo simbólico. Não testa VJP ou a política completa. A segurança das cargas vetoriais depende da invariável atual de fatias disjuntas com mesmo comprimento nos três callsites; antes de generalizar ou liberar para produção, exigir guardas explícitas de comprimento em release ou API segura.

## Medição do ABI em Node

Oito blocos por perfil, cada braço em cada posição duas vezes, 20 aquecimentos por braço. 128 pares estado-ação, dinâmicas sintéticas lineares (cadeias de integradores) e não linear (seno acoplado). A janela inclui o ABI JS/WASM, intérprete da fita e alocações internas do RK4, mas não compilação, alocação/cópias externas, Worker ou simulação completa. Os hashes dos buffers coincidiram após aquecimento e ao final, com status zero; limites e alvo inativos neste ensaio cronometrado (eventos ativos estão na prova de paridade). A F9 conferiu as estatísticas dos [tempos brutos](evidence/MAX15_SIMD_RK4/timing.json), sem reexecutar a medição.

| Perfil | Stock/candidato SIMD | Stock/stock SIMD global | Stock SIMD global/candidato SIMD | IQR incremental | Vitórias incrementais |
|---|---:|---:|---:|---:|---:|
| Linear 6×2 | 1,074 | 1,057 | 1,022 | 0,030 | 7/8 |
| Linear 12×4 | 1,091 | 1,065 | 1,010 | 0,032 | 6/8 |
| Linear 20×4 | 1,116 | 1,081 | 1,022 | 0,033 | 7/8 |
| Não linear 6×2 | 1,035 | 1,010 | 1,031 | 0,021 | 7/8 |

O controle stock + flag global já apresenta instruções vetoriais. A diferença de 1–3% do helper acima do stock global é pequena diante da dispersão; não sustentamos ganho robusto incremental, nem recomendamos uma integração separada deste recorte agora. Além disso, o controle candidato escalar mostrou mediana stock/candidato escalar de 0,951 no não linear, uma diferença relevante para interpretar comparações isoladamente. O foco SIMD permanece no forward da MLP, que teve ganho maior em seu ensaio próprio. Nem este percurso nem a MLP qualificam desempenho da bancada inteira, ou constituem comparação ponta a ponta de WG-02.

## Reprodução

Use dois checkouts privados da mesma fonte Rust stock, em Rust 1.100.1 com alvo wasm32-unknown-unknown. Na segunda cópia aplique o patch. Sem cargo fmt, flags adicionais ou remap de path na compilação medida. Defina `P` como o caminho absoluto da pasta de evidências/saídas e execute a partir de cada crate (offline com dependências da lockfile):

```sh
# Crate stock:
CARGO_TARGET_DIR="$P/stock" cargo build --release --target wasm32-unknown-unknown --offline
RUSTFLAGS="-C target-feature=+simd128" CARGO_TARGET_DIR="$P/stock-simd" cargo build --release --target wasm32-unknown-unknown --offline
# Crate com patch:
CARGO_TARGET_DIR="$P/scalar" cargo build --release --target wasm32-unknown-unknown --offline
RUSTFLAGS="-C target-feature=+simd128" CARGO_TARGET_DIR="$P/simd" cargo build --release --target wasm32-unknown-unknown --offline
# Em P, com as quatro árvores de saída e scripts publicados:
node parity.mjs
node timing.mjs
```

Verifique os hashes dos quatro binários. Os scripts [paridade](evidence/MAX15_SIMD_RK4/parity.mjs) e [medição](evidence/MAX15_SIMD_RK4/timing.mjs) e os dois JSONs permanecem exatos aos usados. A conclusão refere-se somente a este piloto; integração continua sujeita aos gates formais.
