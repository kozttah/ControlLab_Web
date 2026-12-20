# Fase 13 reaberta · Desempenho sem malha

20/12/2026 · main · base 79afc9b · CL-DIR-001

## Retomada pelo Maestro ou Fuzzy

Sincronize a main de kozttah/ControlLab_Web e siga AGENTS.md e a diretiva. Consulte PROJECT_STATE.json e execute o primeiro WP-P13-PERF pendente com dependências aceitas. Comece por WP-P13-PERF-01-F6-MASK. Invoque a frente indicada e F9 independente para o aceite. Crie os testes novos indicados em acceptance_cmd no próprio pacote. Registre handoff, evidências e estado, faça commit e push na main e confirme o SHA remoto antes do próximo ciclo. Respeite o orçamento do projeto. Não publicar em stable. Os aceites anteriores são históricos. O fechamento passa a depender do pacote 07.

## Escopo dos sete pacotes

1. **F6 MASK.** Em harmonic_batch.py, _rust_forward_batch deve preservar ok falso e devolver custo aritmeticamente seguro antes de hold e _score_rust. Em ambas as saídas usar np.where(ok, g, 0.0) com o respectivo vetor de custo. Uma saída do domínio em vi.rs traz +inf. A composição pode gerar inf × 0 ou inf / inf em harmonic_gn.py. evaluate e _proposals então repetem o lote escalarmente. Testar lotes mistos, GN ligado e desligado, oráculo escalar, gradientes e zero retornos escalares por mera inadmissibilidade. Preservar exceções genuínas.
2. **F1 RPC.** Em rpc_meshless.py conectar engine e rust_kernels a train_harmonic_vi no crítico, treino conjunto e reajuste com snapshot. Definir ponto de injeção interno para F7, sem funções no JSON. Usar capacidades reais em PREPARE e relatórios por etapa. Testar com adaptador simulado, ausência de WASM, pedido forçado e cancelamento.
3. **F7 WASM.** Em pyodide_worker.ts, optimal_rust_dispatch.ts e optimal_wasm_runtime.ts instalar a ponte do pacote 02 e chamar cl_vi_rk4_batch e cl_actor_rk4_vjp_batch. Transferir grafo validado uma vez, reutilizar buffers por tarefa, renovar vistas após crescimento da memória. Testar dimensões, limites, descarte, recarga, cancelamento, falha forçada e contagem positiva por etapa em Worker real. Medir antes das fusões.
4. **F6 GREEDY.** Oferecer ABI em lote para busca, composição e GN opcional. Preservar ordem, desempate, deduplicação, amortecimento, máscara, subpassos e gradientes. Evitar recomputação do RK4. Instrumentar contingências de evaluate e _proposals. Manter ABI anterior.
5. **F6 ACTOR.** Disponibilizar avaliação da rede e adjuntos de trajetória em lote com pesos e dimensões configuráveis. Comparar perdas ativas, gradientes, parâmetros e históricos contra Python. Preservar limites de RAM, snapshots e cancelamento. Não especializar o produto para o VANT.
6. **F7 TRACE.** Integrar 04 e 05 via contrato de 02. Expor por etapa tempos, linhas, chamadas WASM efetivas, cópias, retornos escalares e motivos. Exercitar o seletor real, Python, híbrido, automático conservador, cancelamento e recuperação. Não contar carregamento como execução.
7. **F9 BENCH.** Pelo fluxo da interface verificar manifesto, motor efetivo, paridade e desempenho. Testar VANT 6D e sistemas acoplados 12D e 20D, com e sem GN, mesma configuração e sementes entre motores. Separar partida fria, crítico, ator e diagnóstico. Medir cinco pares quentes alternados por perfil com dados brutos, mediana e IQR. Comparar parâmetros, avaliações, admissibilidade e chegada/permanência sem relaxar tolerâncias. Meta proposta de 3× por perfil para qualificar automático, objetivo de 10×. Registrar perfis inconclusivos ou abaixo da meta e preservar Python nesses casos. Publicar parecer e atualizar documentação antes de fechar.

## Evidência experimental, sem aceite de produto

Chromium 131, Pyodide 0.27.5, VM, Worker experimental com ponte para o módulo genérico. Uma execução completa por versão, excluída a inicialização. Python 122,10 s, híbrido 15,34 s (7,96×). Quatro chegadas com permanência em ambas, mesmos tempos, 433.896 avaliações, diferença máxima absoluta de parâmetros abaixo de 4,1e-11. Três treinos curtos deram 5,21×, 4,61× e 4,93×. A ponte experimental usou dimensões fixas. O piloto especializado de 2,27 s não serve como referência de produção. O benchmark nativo de 64 pontos documentado anteriormente mede outro caminho.

## Entrada do ensaio completo

Aplicar ao JSON abaixo training_method=harmonic_vi, use_gauss_newton=true, training.warmup=0, training.seed=0 e training.updates=40. Usar custo unitário, pré-treino 80 épocas, refinamento 100, horizonte 16, pesos padrão da revisão de base. Treinar crítico e depois ator com snapshot. Para o ensaio curto usar 2 atualizações e 1 + 2 épocas, sementes 0, 1 e 2.

```json
{
  "version": "1.0",
  "mode": "meshless",
  "states": [
    {
      "name": "ev",
      "unit": "",
      "lower": -1,
      "upper": 1
    },
    {
      "name": "a",
      "unit": "",
      "lower": -1,
      "upper": 1
    },
    {
      "name": "q",
      "unit": "",
      "lower": -1,
      "upper": 1
    },
    {
      "name": "pitch",
      "unit": "",
      "lower": -1,
      "upper": 1
    },
    {
      "name": "eh",
      "unit": "",
      "lower": -1,
      "upper": 1
    },
    {
      "name": "rv",
      "unit": "",
      "lower": -1,
      "upper": 1
    }
  ],
  "actions": [
    {
      "name": "de",
      "unit": "",
      "lower": -1,
      "upper": 1
    },
    {
      "name": "dp",
      "unit": "",
      "lower": -1,
      "upper": 1
    }
  ],
  "dynamics": [
    "-0.09*ev+0.65*a-0.039*q-0.981*pitch+0.00975*de+0.5656*dp",
    "-0.64*ev-11*a+5.915*q-1.3325*de+0.2352*dp",
    "-0.24615385*ev-16.769231*a-4.1*q-9.05*de+1.5593846*dp",
    "6.5*q",
    "(18+0.5*rv+ev)*sin(0.1*(pitch-a))/8",
    "0"
  ],
  "target": {
    "lower": [
      -0.18,
      -0.27,
      -0.36,
      -0.34,
      -0.14,
      -1
    ],
    "upper": [
      0.18,
      0.27,
      0.36,
      0.34,
      0.14,
      1
    ]
  },
  "cost": null,
  "dt": 0.18,
  "substeps": 1,
  "use_gauss_newton": false,
  "profile": "desktop",
  "model_revision": 0,
  "actor_hidden_layers": [
    14,
    14
  ],
  "critic_hidden_layers": [
    14,
    14
  ],
  "nominal_action": [
    0,
    0
  ],
  "training": {
    "points": 1536,
    "validation_points": 96,
    "updates": 40,
    "warmup": 5,
    "block_size": 5,
    "batch_size": 64,
    "seed": 0
  },
  "test_battery": {
    "arrival_timeout": 28,
    "post_contact_window": 3,
    "substeps": 3,
    "seed": 1,
    "initial_states": [
      [
        0.4,
        0,
        0,
        0,
        0.3,
        -0.8
      ],
      [
        -0.4,
        0,
        0,
        0,
        -0.3,
        0.8
      ],
      [
        0.35,
        0,
        0,
        0,
        -0.3,
        -0.6
      ],
      [
        -0.35,
        0,
        0,
        0,
        0.3,
        0.6
      ]
    ]
  }
}


```

## Fechamento dos sete pacotes de desempenho

Consulte o [benchmark final no Worker real](FASE_13_PERF_RUST_BENCH.md) e o
[parecer independente da F9](handoffs/WP-P13-PERF-07-F9-BENCH.md). Os 40 pares
tiveram paridade nos critérios do ensaio. No Chromium desktop medido, o ganho
mediano no treino completo do VANT foi 3,28× sem Gauss–Newton e 3,37× com ele;
no ensaio curto acoplado de 20 estados, 13,36–14,09×. O ensaio curto de 6 estados
sem Gauss–Newton ficou abaixo da meta (2,83×). Rust/WASM permanece selecionável
na prévia; o modo Automático continua em Python. A versão estável não mudou.

## Seleção automática na prévia

A decisão de fechamento acima é o registro histórico do benchmark. Depois do
aceite, a pedido de Víctor Campos, **Automático** é a seleção inicial de
ensaios novos e passa a priorizar
o treino híbrido Rust/WASM na VI harmônica sem malha quando as capacidades da
ponte estão presentes e a configuração é compatível, inclusive nas fases
separadas de crítico e ator. Quando o Wasm não carrega ou não suporta a
configuração, o treino começa em Python e informa o motivo. Falhas durante
um treino já iniciado, cancelamento e limites de recursos não disparam um
segundo treino silencioso. GPI, alvo LQR terminal, malha e execução separada
do diagnóstico usam Python em Automático. O seletor manual e a seleção de
arquivos legados não mudam; esta decisão não amplia a validade dos tempos
medidos para outros navegadores ou dispositivos.
