# WP-P13-COV-11-F6-SIM — entrega F6 para F9

**Base de produção:** `af8793efa68c5e26a6a5e2aeb9a239f25e9f382b`. Este pacote não liga o Worker/RPC, não altera a seleção de motor e não habilita o modo automático.

## Escopo e referência

- Sem `sim_kernels`, os caminhos Python continuam disponíveis e não chamam ABI de simulação. O kernel opera sobre dinâmicas simbólicas compiladas, estados e ações físicos.
- Malha uniforme ou adaptativa: continua usando o mesmo Picard/trapézio implícito, estêncil e desempate na escolha da ação. Só a dinâmica do subpasso explícito RK4 é portada. A ordem de redução e o atalho para derivada constante por componente são preservados. Os quatro estados de estágio permitem calcular o custo de quadratura com `math.fsum` do host. Falha física da ABI, ou falha na quadratura host, reexecuta o subpasso Python para preservar classificação, precedência e detalhe originais, sem inserir o passo rejeitado na trajetória. Contato e alternância LQR continuam por subpasso aceito. A API em malha observa uma trajetória; o lote nativo tem uma linha nessa rota, não há alegação de paralelismo temporal.
- Sem malha: a dinâmica percorre os subpassos de toda a retenção, sem checar contato nos estágios intermediários. A rotina original do host valida custo trapezoidal só nos extremos (unitário, simbólico ou quadrático), incluindo custo nulo no alvo, política local LQR e custo pós-contato suprimido. O catálogo agrupa as propostas da mesma decisão; não muda ordem, critério, crítico ou candidato reutilizado na trajetória. Na enumeração o custo de candidato segue habilitado após contato, sem modificar o custo gravado de chegada. Na avaliação do ator são chamadas as mesmas ações de referência, uma retenção por decisão. As partidas continuam sequenciais; não se antecipa a execução de partidas canceladas.
- Forma de ambas as rotas: `sim_kernels={"sim_fn": callable, "counters": {}}`, keyword privado de `rollout_policy`, `diagnose_meshless_policy`, `diagnose_meshless_actor`, `train_meshless_gpi` e `train_harmonic_vi`. O último só executa diagnóstico na etapa com ator; a etapa isolada de crítico não o dispara.

## ABI para F7/12 e contrato para F1/13

`cl_sim_rk4_batch_v1(mode:i32, d, m, rows, substeps, nodes, op, a, b, c, active, output, bounds, x, u, duration, y, stage, status)`. As cinco contagens são `usize` (i32 em Wasm). Grafo no formato da ABI VI; entradas/saídas físicas `f64`, vetores de opcode/índices/máscara/status `i32`. Limites concatenados `x_lo,x_hi,u_lo,u_hi`; matrizes row-major; duração f64 por linha. `stage` tem forma `(rows,4,d)` em grade (modo 0, substeps 1), vazio no modo 1 (sem malha). Status por linha: 0 aceita, 1 domínio, 2 numérico, 3 comando inválido. Não ler os buffers de um estado recusado como estado alcançado. Retorno global diferente de zero é falha de contrato/infraestrutura; não simular resposta física artificial. Cancelamento antes/depois de cada lote, com no máximo 128 linhas e 1024 integrações elementares por chamada, fita de até 4096 nós, checagem de caixa e finitude antes de avaliar cada estágio.

Adaptador Python: `sim_fn(graph, x, u, duration, *, mode, substeps, bounds) -> (y, stages, status)`; no modo 1 entregar `stages.shape = (rows,0,d)`. Não há chamada ao solver/otimizador de treino. Contadores `rust_sim_batches`, `rust_sim_rows`, `rust_sim_ok_rows` descrevem apenas dinâmica resolvida na ABI, não política, custo ou diagnóstico completo. `python_sim_replays` registra reexecução Python para razão/detalhe na malha. Um resultado não contabilizado por cancelamento ou falha de contrato não deve servir como prova de execução da etapa. Um horizonte/contato inicial com zero passos é válido, mas não prova aceleração Rust.

## Oráculos e gates

`test_rust_cov_sim.py` exercita a biblioteca nativa real e o caminho Python independente: integrador com custo quadrático em posição (integral analítica por quadratura em grade vs valor trapezoidal analítico sem malha), contato e janela positiva da ordem de 1e−13, permanência e saída/retorno, saída conservadora em estágio rígido, LQR com contribuição terminal, catálogo 6/12/20D, isolamento de máscara, custo inválido, interrupção e rejeição de um retorno forjado. F7/F9 ainda precisam demonstrar a ABI realmente chamada em Wasm e medir tráfego, custo e ganho. **Sem afirmação de 3× nem de cobertura integral**: custos, seleção e redes permanecem no host, e subpasso unitário pode ficar limitado pelo bridge.

Gate do pacote: Cargo locked, build release Wasm, três suítes Python normativas (grid, treino, simulação), Ruff 0.11.13 lint e formato. Revisão F9 pendente.

Sonda CPython nativo exploratória, não navegador: cinco pares quentes alternados, BLAS 1. O custo total da simulação de um integrador de malha, 96 subpassos e custo simbólico, teve 10,29 → 18,88 ms (0,55×; não promover esta rota por desempenho). Bateria sem malha de 20D, catálogo de três ações, duas partidas e 32 subpassos por retenção: 62,31 → 3,75 ms (16,61×); não generalizar para ator, outras dimensões/catálogos ou Worker. Reprodução: no novo teste, `problem(cost="1+x1^2")` + solução Python, `rollout_policy(...,[.75],3,step=1/128)`; `meshless(selection="enumeration",dim=20)`, editar só `test_battery.substeps=32` e critico `Network(20,1,default_rng(9),False,hidden_layers=p.critic_hidden_layers).export()`. Comparar com e sem `sim_kernels=kernels()`.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | ABI cl_sim_rk4_batch_v1, sem ligar rota pública. |
| 2 | Contagens distinguem estágios nativos e seleção/diagnóstico host; bateladas canceladas não contam conclusão. |
| 3 | Paridade de estado, custo e classificação das 3840 retenções de catálogo adicionais. |
| 4 | F9 separada reproduziu fonte exata, incluindo níveis de subpasso e fronteiras a um ULP. |
| 5 | Mudanças restritas à F6, seu teste e handoff. |
| 6 | 44 Python independente, 51 autor; 10 Cargo, builds release nativo e Wasm, Ruff pinned. |
| 7 | Contato/saída/cronologia e guarda de custo preservados em malha e sem malha. |
| 8 | Entradas inválidas não entram no traço, máscara e cancelamento cobertos. |
| 9 | CPython do autor: 0,55× para malha e 16,61× para catálogo 20D/32 subpassos; não promover malha. |
| 10 | Sem inferência de browser, integração/diagnóstico integral ou melhora para outros perfis. |

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F6.
- Commit SHA auditado: e822d6636ac89365baf0d07889746ddf1c7e73f5, árvore 15899515288daccac2859b27e89eb01f388c2db3 idêntica ao candidato d318e8b9253880e07ff0618769ede8b12c873f38.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para integração injetável de trajetórias, sem Worker, API pública ou ganho geral.
