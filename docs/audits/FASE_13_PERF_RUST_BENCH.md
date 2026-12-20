# F9: medição do navegador (WP-P13-PERF-07-F9-BENCH)

A comparação usa o artefato de produção de `244cdc3c68b7f236c503555b4ef100702b1d5540`, servido localmente sob `/preview/`, sem substituir respostas ou executar uma implementação de teste do Worker. Chromium 158.0.8127.0 headless, Linux x86-64, um fluxo cronometrado por vez. Os 48 arquivos do manifesto foram recalculados antes de servir. Manifesto SHA-256 `db2166d20061486793ca30d98f5ca29b8cd41d701d5c1bd03077ed34d03564ce`; Wasm `70685e86c54528b825cb7a28824c5ccb402c8fddefcde6b5a29491f1699da81e`, 162455 bytes. Não é ensaio no Pages publicado, no notebook de 2017, no Mac Studio nem no celular. Não mede Firefox/Safari. A revisão posterior de CI `22de4a07d730d5a4462756a44059b510c286c867` alterou apenas a contenção de exceções na ABI nativa ctypes e seu registro F9; os tempos não foram atribuídos retroativamente a um novo binário de navegador.

## Protocolo e leitura dos tempos

O registro JSONL contém o manifesto/commit e um objeto para cada tentativa. Cada par mede uma vez Python e uma vez Rust híbrido, em ordens AB, BA, AB, BA e AB, mesmas sementes e configuração. Cada tentativa abre sua própria aba/contexto, importa um arquivo de configuração e aquece o Worker com o mesmo treino mínimo no modo selecionado, antes de importar o problema medido. Partida fria é navegação, montagem e primeira importação/boot de Pyodide; compilação/carregamento inicial do Wasm ocorre no aquecimento do motor forçado, cujo tempo está em campo separado sem supor que seja exclusivamente Wasm. A verificação de HTTP e as contagens de execução são independentes. O perfil de treino é desktop para ambos; não é simulação de dispositivo Android.

O cronômetro monotônico da aba inicia quando o pedido é enviado ao Worker e para na chegada da resposta, antes da renderização. Isso inclui marshaling/cópia e execução, exclui o tempo do clique e a renderização posterior. As fases reportadas são Prepare, crítico isolado, ator **incluindo o diagnóstico obrigatório**, e repetição, pela interface, do diagnóstico com os pesos congelados. A repetição do diagnóstico é Python em ambos e tem seu próprio tempo. Sem instrumentação no produto não é possível recuperar o instante exato do início do diagnóstico embutido, nem é correto subtrair um segundo ensaio para fingir um tempo exato do ator isolado. O resumo inclui a mediana e IQR (quartis inclusivos) dos tempos registrados e das razões por par; a comparação principal usa crítico+ator com diagnóstico. Não substitui o teto real de 900 s por fase ou os limites de trabalho/memória.

O protocolo curto usa a planta VANT 6×2 integral da auditoria e duas plantas não lineares sintéticas acopladas 12×4 e 20×8. A topologia de anel combina vizinhos anterior, próximo e terceiro, com sinais não puramente dissipativos e duas entradas por equação; cada entrada altera múltiplos estados ao manter um comando. Os casos 12×4 e 20×8 têm quatro partidas fora do alvo fixadas (não reamostradas por motor). Todos são tempo mínimo, 1536/96 pontos, MLPs 14×14, 2 atualizações, pré/refino 1+2 e horizonte 16, ambos GN desligado e ligado, semente 0,1,2,0,1. Separadamente, o protocolo completo VANT usa a configuração literal 40 atualizações, 80+100 épocas, horizonte 16 e semente 0; não se trocam por alternativas sem relatar.

A contagem de cópia soma tráfego acumulado na fronteira Wasm, não mede pico de memória. A conferência compara os DTO científicos retirando apenas seleção de motor e snapshots dependentes de pesos, formatos e contagens de avaliações, pontos admissíveis, parâmetros com rtol=1e-7/atol=1e-8, trajetórias/ações, número de chegadas e permanências e causas de término. Aprendizado curto não é teste de qualidade de política: os dois motores podem concordar que não chegaram. A ação/previsão do diagnóstico foi mantida idêntica ao produto. Recusa, timeout, falta de paridade ou perfil com menos de cinco pares observados fica explicitamente não qualificado. Mesmo ganho forte num perfil não autoriza extrapolar ou mudar `auto` globalmente.

Reprodução após build da revisão indicada com dependências travadas:

```bash
F9_RAW=phase13-runs.jsonl CONTROLLAB_CHROMIUM=/caminho/chromium \
  python -m tests.performance.meshless_worker_perf
F9_SUMMARIZE=phase13-runs.jsonl python -m tests.performance.meshless_worker_perf
```

## Resultados

As velocidades abaixo são razões pareadas Python/Rust. Tempo menor que o outro motor não muda a qualidade do controlador. Para interpretar 3×, considere conjuntamente as fases de treino e a paridade das trajetórias, além de examinar cada fase isolada; não conte a partida fria ou duplique diagnóstico no total combinado.

| Perfil | Pares conformes/planejados | Crítico | Ator + diag. | Crítico + ator + diag. | Situação |
|---|---:|---:|---:|---:|---|
| 6D / GN off / curto | 5/5 | 3.149× [0.142] | 2.845× [0.238] | 2.830× [0.171] | abaixo de 3× |
| 6D / GN on / curto | 5/5 | 3.647× [0.092] | 2.939× [0.338] | 3.204× [0.267] | ≥3× no perfil |
| 12D / GN off / curto | 5/5 | 9.869× [0.203] | 6.971× [0.185] | 7.847× [0.102] | ≥3× no perfil |
| 12D / GN on / curto | 5/5 | 8.986× [0.253] | 7.362× [0.369] | 7.988× [0.125] | ≥3× no perfil |
| 20D / GN off / curto | 5/5 | 17.182× [1.014] | 11.754× [0.842] | 14.085× [0.920] | ≥10× no perfil |
| 20D / GN on / curto | 5/5 | 15.935× [0.183] | 12.070× [1.210] | 13.362× [0.683] | ≥10× no perfil |
| 6D / GN on / completo | 5/5 | 4.359× [0.140] | 3.194× [0.064] | 3.370× [0.086] | ≥3× no perfil |
| 6D / GN off / completo | 5/5 | 4.243× [0.179] | 3.172× [0.082] | 3.282× [0.079] | ≥3× no perfil |

Cada célula de velocidade mostra mediana da razão [IQR]. Não altera seleção de motor: Python é padrão e Automático segue conservador; nenhuma generalização a outros navegadores, dispositivos ou configurações.

### Tempos por etapa e classificação científica

O CSV preserva as medidas de cada tentativa, inclusive carga fria, aquecimento, microsegundos do bridge, bytes, contagens e erro. O JSON resumido distribui mediana, Q1/Q3 e IQR em segundos por motor/etapa. Os contadores em microssegundos não incluem todo o tempo do Worker e não se somam ao tempo de parede.

#### 6D / GN off / curto

- Pares conformes: 5; maior diferença absoluta de parâmetros: crítico 5.55e-17, ator 2.22e-16.
- Por bateria de avaliação, chegadas/permanências: [(0, 0), (0, 0), (0, 0), (0, 0), (0, 0)] de 4; idênticas nos dois motores.
- critic, medianas das contagens híbridas: bridge_copy_bytes=1.9956e+07, bridge_greedy_calls=38, bridge_gn_calls=0, bridge_networkVjp_calls=0, bridge_trajectory_calls=0.
- actor_with_automatic_diagnostic, medianas das contagens híbridas: bridge_copy_bytes=4.18976e+07, bridge_greedy_calls=13, bridge_gn_calls=0, bridge_networkVjp_calls=894, bridge_trajectory_calls=408.

#### 6D / GN off / completo

- Pares conformes: 5; maior diferença absoluta de parâmetros: crítico 3.33e-16, ator 1.11e-15.
- Por bateria de avaliação, chegadas/permanências: [(4, 4), (4, 4), (4, 4), (4, 4), (4, 4)] de 4; idênticas nos dois motores.
- critic, medianas das contagens híbridas: bridge_copy_bytes=2.82638e+08, bridge_greedy_calls=532, bridge_gn_calls=0, bridge_networkVjp_calls=0, bridge_trajectory_calls=0.
- actor_with_automatic_diagnostic, medianas das contagens híbridas: bridge_copy_bytes=2.33763e+09, bridge_greedy_calls=13, bridge_gn_calls=0, bridge_networkVjp_calls=46280, bridge_trajectory_calls=20800.

#### 6D / GN on / curto

- Pares conformes: 5; maior diferença absoluta de parâmetros: crítico 9.88e-14, ator 2.41e-11.
- Por bateria de avaliação, chegadas/permanências: [(0, 0), (0, 0), (0, 0), (0, 0), (0, 0)] de 4; idênticas nos dois motores.
- critic, medianas das contagens híbridas: bridge_copy_bytes=2.47816e+07, bridge_greedy_calls=38, bridge_gn_calls=38, bridge_networkVjp_calls=0, bridge_trajectory_calls=0.
- actor_with_automatic_diagnostic, medianas das contagens híbridas: bridge_copy_bytes=4.26536e+07, bridge_greedy_calls=13, bridge_gn_calls=13, bridge_networkVjp_calls=892, bridge_trajectory_calls=407.

#### 6D / GN on / completo

- Pares conformes: 5; maior diferença absoluta de parâmetros: crítico 6.04e-13, ator 5.14e-11.
- Por bateria de avaliação, chegadas/permanências: [(4, 4), (4, 4), (4, 4), (4, 4), (4, 4)] de 4; idênticas nos dois motores.
- critic, medianas das contagens híbridas: bridge_copy_bytes=3.49145e+08, bridge_greedy_calls=532, bridge_gn_calls=532, bridge_networkVjp_calls=0, bridge_trajectory_calls=0.
- actor_with_automatic_diagnostic, medianas das contagens híbridas: bridge_copy_bytes=2.2896e+09, bridge_greedy_calls=13, bridge_gn_calls=13, bridge_networkVjp_calls=46280, bridge_trajectory_calls=20800.

#### 12D / GN off / curto

- Pares conformes: 5; maior diferença absoluta de parâmetros: crítico 1.11e-16, ator 1.11e-16.
- Por bateria de avaliação, chegadas/permanências: [(0, 0), (0, 0), (0, 0), (0, 0), (0, 0)] de 4; idênticas nos dois motores.
- critic, medianas das contagens híbridas: bridge_copy_bytes=8.88082e+07, bridge_greedy_calls=126, bridge_gn_calls=0, bridge_networkVjp_calls=0, bridge_trajectory_calls=0.
- actor_with_automatic_diagnostic, medianas das contagens híbridas: bridge_copy_bytes=2.09715e+08, bridge_greedy_calls=43, bridge_gn_calls=0, bridge_networkVjp_calls=3216, bridge_trajectory_calls=1536.

#### 12D / GN on / curto

- Pares conformes: 5; maior diferença absoluta de parâmetros: crítico 1.23e-12, ator 1.35e-11.
- Por bateria de avaliação, chegadas/permanências: [(0, 0), (0, 0), (0, 0), (0, 0), (0, 0)] de 4; idênticas nos dois motores.
- critic, medianas das contagens híbridas: bridge_copy_bytes=1.13442e+08, bridge_greedy_calls=126, bridge_gn_calls=126, bridge_networkVjp_calls=0, bridge_trajectory_calls=0.
- actor_with_automatic_diagnostic, medianas das contagens híbridas: bridge_copy_bytes=2.16756e+08, bridge_greedy_calls=43, bridge_gn_calls=43, bridge_networkVjp_calls=3216, bridge_trajectory_calls=1536.

#### 20D / GN off / curto

- Pares conformes: 5; maior diferença absoluta de parâmetros: crítico 2.22e-16, ator 1.11e-16.
- Por bateria de avaliação, chegadas/permanências: [(0, 0), (0, 0), (0, 0), (0, 0), (0, 0)] de 4; idênticas nos dois motores.
- critic, medianas das contagens híbridas: bridge_copy_bytes=2.46961e+08, bridge_greedy_calls=211, bridge_gn_calls=0, bridge_networkVjp_calls=0, bridge_trajectory_calls=0.
- actor_with_automatic_diagnostic, medianas das contagens híbridas: bridge_copy_bytes=3.50421e+08, bridge_greedy_calls=72, bridge_gn_calls=0, bridge_networkVjp_calls=4688, bridge_trajectory_calls=2272.

#### 20D / GN on / curto

- Pares conformes: 5; maior diferença absoluta de parâmetros: crítico 6.27e-12, ator 1.57e-11.
- Por bateria de avaliação, chegadas/permanências: [(0, 0), (0, 0), (0, 0), (0, 0), (0, 0)] de 4; idênticas nos dois motores.
- critic, medianas das contagens híbridas: bridge_copy_bytes=3.07208e+08, bridge_greedy_calls=211, bridge_gn_calls=211, bridge_networkVjp_calls=0, bridge_trajectory_calls=0.
- actor_with_automatic_diagnostic, medianas das contagens híbridas: bridge_copy_bytes=3.69787e+08, bridge_greedy_calls=72, bridge_gn_calls=72, bridge_networkVjp_calls=4688, bridge_trajectory_calls=2272.


Evidência compacta por tentativa: [CSV](evidence/FASE_13_PERF_RUST_TIMES.csv); [resumo JSON](evidence/FASE_13_PERF_RUST_SUMMARY.json).

Foram 80 tentativas cronometradas, totalizando 40 pares completos e conformes. Nenhuma dessas 80 tentativas sofreu recusa/timeout. O arquivo integral `ControlLabWeb_Fase13_244cdc3_browser_raw.jsonl.gz` foi guardado na Biblioteca privada (8.806.319 bytes, SHA-256 `016f420e5c92165dd98f4f3e9900795452d24f219852f6eb9d402ac210e7be88`); ele inclui as respostas completas capturadas que fundamentam as verificações de parâmetros/traços e permite recomputar o resumo. O CSV mantém segundos em todas as etapas, ordem do braço (1/2), par (0–4), semente, estado efetivo e contagens (bytes, microssegundos e número de operações conforme o nome da coluna), sem exigir o arquivo integral para recalcular as medianas de tempo. Não inclui peso binário de produto.

**Decisão operacional:** manter Python como padrão e Automático conservador. Cinco dos seis cenários curtos e ambos os VANT completos ultrapassaram 3×; os dois 20D ultrapassaram 10× neste ambiente. O VANT curto sem GN ficou abaixo do piso. O VANT completo retém 4/4 chegadas com permanência em todas as repetições, nos dois motores. Os cenários curtos destinam-se a evidenciar fidelidade e custo de execução, não a recomendar seus controladores ou certificar convergência. A melhoria grande em 20D não é uma promessa de 10× em um VANT, outro navegador ou dispositivo.
