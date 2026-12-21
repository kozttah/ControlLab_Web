# F9 · Referência pré-porte da cobertura Rust/WASM

Fonte normativa: [diretiva](../architecture/FASE_13_COBERTURA_RUST.md). Fonte pré-porte para os testes Python: `bb62964bc1d3d4113c2b57d9ef4df4a94d70fe2a`; prévia efetivamente executada: `7e09d5c3ac120fe69e21a6c93c01d03f6fdd8e1e`, manifesto `560ba5e39317c8be7076fab366a5d176ea01d62b01d7b10483445d699039aa7e`. O canal estável é fora do escopo.

## Congelamento da comparação

Sem arredondar as decisões: **iguais** os modos de parada, máscaras de admissibilidade, identificação da política discreta (inclui desempates), número de nós/células/níveis, contatos, saídas, permanências, recusas, dimensões e contagens. Para comparações entre motores em float64: `atol=1e-8, rtol=1e-7` para pesos/parâmetros, valores, ações, custos e trajetórias; em grade, resíduos, valores médios/defeitos por nível e valores nodais `atol=1e-8, rtol=0`; simplex preserva positividade/soma e reproduz função afim a `1e-12`. LQR: comparação de resíduo DARE e de margem do certificado `atol=1e-8, rtol=0`, decisão de contato/invariância sem tolerância extra fora dos testes históricos. Gradientes: longe das fronteiras e da saturação, diferença central `h=1e-5` e erro absoluto + relativo `1e-7 + 1e-5 |g|` contra gabarito analítico/vjp; usar regra original mais estrita se o fixture a exige. Não inferir paridade de gradiente de uma perda pequena ou de uma política final. Qualquer instabilidade desse gabarito exige investigação, não relaxamento automático.

| Caminho | Caso pré-fixado e comparação futura | Evidência da baseline |
| --- | --- | --- |
| Uniforme 1–5D | `rust_cov_python_baseline.uniform_case(d)`: cinco nós/eixo, duas ações de três níveis, estado acoplado amortecido, caixa, custo unitário + quadrático, dt=.125. Acrescentar casos exatos do integrador e do simplex fora dos nós; igualdade de políticas nos empates, resíduos e custo. Caso rígido Picard de `test_rust_grid_pipeline.py`, não aceitar solução se falha implícita silenciosa. | CPython frio + cinco quentes de cada dimensão, oráculos novos executados. Browser medido no exemplo 1D, não em todas as dimensões. |
| Adaptativa 1–3D | `adaptive_case()`: 2D local, custo variável, 7×7, duas rodadas, tolerância .01. 1D e 3D tensorial: `uniform_case(d)` adaptativa, tolerância 1e-6 e até duas rodadas. Comparar estêncil, marcação, níveis, nós, células, defeito amostrado, status e política. Não prometer adaptativa 4/5D (recusada na base). | CPython frio + cinco quentes; 2D níveis 0/1/2 de 49/64/120 nós, 72/102/209 células. A cobertura futura será pelo Worker. |
| LQR terminal e Q | Fixar casos analíticos de `test_terminal_lqr_oracles.py`: termo cruzado no trapézio/DARE, restrições assimétricas, primeiro contato e estado inicial já interno, comparador entre amostras. Usar também caso integrado `test_uniform_chain_with_terminal_lqr`, faixa da elipse e região fora/dentro, sem trocar trim, Q, R, rho ou limites. | Referências independentes no repositório; sem nova medição temporal nesta rodada. |
| GPI 6/12/20D | `test_real_meshless_worker_profiles`: anel dissipativo acoplado, semente de treino 0/bateria 1, GN off/mobile e on/desktop, duas partidas, alvo caixa e dt .1. Preservar ordem, busca, orçamento e sinais, custos no mesmo banco; um canal de entrada no caso legado. | Caso histórico real; nenhuma medida nova de tempo de GPI nesta rodada. |
| GPI direto 6×2/12×4/20×8 | `test_direct_gpi_real_worker_profiles`: sementes 3/11, custo quadrático variável, B1, dois estados iniciais, nenhuma troca de passo/épocas. `test_reverse_gpi_oracles.py`: RK4, VJP, parada e violação, sem usar o próprio kernel como gabarito. | Provas analíticas e casos Worker anteriores; não inferir desempenho em Firefox. Novo comparativo real fica para os WPs diretos. |
| VI / VANT e anexos 6/12/20D | `meshless_worker_perf.fixture`: manter curto sementes 0/1/2 na triagem e 0 no completo; GN off/on, mesma perda e amostras. A configuração 6D vem do VANT público, 12/20 do anel não linear de 4/8 ações. Arquivo legado `rede_termica_6d.ctrlab` e caso adicional da primeira linha sem malha mantêm replay sem retreino. | [Referência existente](FASE_13_PERF_RUST_BENCH.md) e [80 tentativas temporizadas](evidence/FASE_13_PERF_RUST_TIMES.csv); não retreinei VANT nem infiro ganho para GPI. 6D curto GN off foi abaixo de 3× (2,830× combinado). |
| Perdas e simulação | `test_actor_loss_oracles.py`: mesmos ruídos do REINFORCE, gradiente esperado, D16 contato/violação/truncamento, pesos zero, crítico congelado. Rollout 1D com chegada exatamente em .5 s e custo .5; LQR e anéis acima para saídas/permanência, controle constante entre amostras, custo trapezoidal e fase pós-contato. | Referências independentes no repositório, rollout observado no Worker; nenhuma medida nova isolada de perda ou simulação nesta rodada. |

## Execução observada

- Chromium: execução pelo seletor e botões da aplicação real em `/preview/`; 48 assets validados pela fixture. Integrador chega em **0,5 s**, custo **0,5**. Python mediana quente **64,48 ms**, primeiro solve **91,17 ms**. Selecionar Rust envia `payload.engine="rust_wasm"` ao Worker, mas o envelope responde **Python**, `executed_in_rust=false`, `wasm_available=false`, `fallback_reason="wasm_unavailable"`, `python_howard_solves=1`. A seleção chega ao Worker, **não chega como execução Wasm de malha**. O braço Rust nominal mede o mesmo caminho Python, não um comparativo de aceleração.
- CPython: as medições produzem o status e os resíduos, entradas e contagens de malha; cinco quentes não constituem comparação pareada Rust ainda. Para aceite posterior: medir uma fria (separada) e cinco pares quentes alternando ordem, com navegador/dispositivo/manifesto registrados, tempos por etapa, bytes copiados, RSS/PSS quando suportado, mediana de razões e IQR. Meta 3×, objetivo 10×; perfil abaixo de 3× ou sem prova de paridade não é promovido.
- Limites da base sem malha: mobile 64 MiB, 4.000.000 avaliações, 12.000 pontos de traço; desktop 256 MiB, 32.000.000 avaliações, 32.000 pontos de traço. Malha 5D e perfis definidos mantêm recusas do preflight e teto de medição de 2 GB quando aplicável; enumeração no máximo 81 ações. Nenhum timeout alterado.

Dados frios/quentes: [browser](evidence/FASE_13_COV_BROWSER_BASE.json) e [CPython](evidence/FASE_13_COV_GRID_PYTHON.json). Reproduzir:

```sh
python scripts/project_governance.py
python -m pytest -q tests/oracles/test_rust_cov_base.py
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m tests.performance.rust_cov_python_baseline
# web/dist da prévia exata, com o manifesto acima, antes de rodar:
CONTROLLAB_BROWSER=chromium python -m tests.performance.rust_cov_browser_baseline
```

A segunda leitura F9 é independente desta produção de baseline. Nenhum port, aceite de perfil novo, mudança de PROJECT_STATE ou alteração remota foi feito neste item.
