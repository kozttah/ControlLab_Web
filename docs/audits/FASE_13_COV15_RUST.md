# Fase 13 · Auditoria da cobertura Rust/WASM

**Resultado funcional e quantitativo, sem aceite formal.** Esta auditoria distingue código executado no Worker, desempenho medido e a regra de seleção automática. Não altera motores, tolerâncias, governança, a versão estável ou os resultados históricos do benchmark PERF.

## Revisão e método

- `main` experimental: `13d0be0eb74058415e0168f93636225f0e88bebc`, árvore `238f393095ed47e088f29d7ebdc1f0c12f3a8fff`. Build fresco local com 48 ativos verificados; manifesto SHA-256 `a28d11dcd3ad3ff5af24a9c789b4aae02e22420f277d491b46c96ae7ae1410d6`, bundle `8e390d65abbd55ff09b6eccdc174fcc648ff48ba20d480788be1360cc3f6765e`, Wasm `66345414e863eb7ff7ed862db233ef01ec0cf05b6619541bf0da96300fd9d0cc`.
- Worker real da aplicação em Chromium 158.0.8127.0 headless no Linux x86-64 (AMD EPYC 9V74, 9 CPUs visíveis, viewport 1100×800). Sem stubs, sem Pyodide paralelo para gerar a resposta, sem múltiplas medições concorrentes. Tempos de RPC no host incluem transporte, execução e desserialização. O UI E2E usa separadamente o prefixo real `/preview/`, com 390/1180 px; isso não é teste em celular físico.
- Cada perfil tem as mesmas entradas/seed nos braços, operação inicial separada por motor já com o navegador/Pyodide inicializado, cinco pares alternados e uma observação Auto fora da razão. Assim, a primeira execução mede o perfil frio, não a partida de um processo limpo. Reportamos `mediana(t_python/t_rust)` e `Q3−Q1` inclusive, nunca razão de medianas.
- Tolerâncias fixadas na [linha de base](FASE_13_COV_BASE.md): valores, estados, ações e pesos `atol=1e-8, rtol=1e-7`; para resíduos/nós do gráfico/defeitos em malha `atol=1e-8, rtol=0`; chaves de parada, nós/níveis e admissão exigem coincidência quando públicas. Não se compara o hash de buffers por igualdade quando os parâmetros estão dentro da tolerância. O teste de refit independente exige o mesmo hash do crítico **no mesmo motor** antes/depois.
- A matriz básica mede síntese grid e, sem malha, treino (VI em duas etapas) mais diagnóstico explicitamente pedido. A resposta de treino já contém um diagnóstico, por isso o replay separado não representa uma parcela adicional do treino isolado. As etapas e a cópia reportada podem ser consultadas nos dados por RPC.
- Malhas de 1 a 5 estados com 9 ações conjuntas e os três casos adaptativos suportados da baseline; mais 6D VANT, 12/20D anéis acoplados e uma cadeia acoplada inédita com custo quadrático e GN. Em 20D o GPI convencional usa 4 entradas (limite desse método), GPI direto/VI usam 8. GPI direto não admite GN. Os dois ramos de LQR e a prova de gradiente não decorrem dos tempos de treino; são exercitados separadamente.
- O alvo da matriz curta não é qualidade de controlador: poucas atualizações, 137 amostras, 14 de validação e janela curta permitem observar os mesmos cálculos. O [VANT completo histórico](FASE_13_PERF_RUST_BENCH.md) é comparado separadamente, sem transferir seu fator para o perfil curto.


## Matriz de resultados

As colunas de tempos mostram medianas em segundos; nas VI, “síntese ou treino” soma crítico e ator. Para todos os métodos sem malha essa coluna inclui a bateria automática entregue pelo RPC de treino; só “fluxo com replay” soma a nova chamada de diagnóstico. A coluna “ganho” é a mediana das cinco razões emparelhadas do fluxo com replay. GN não é admitido no GPI direto. O único fator alterado dentro de cada par foi a seleção de motor em cada RPC, nunca pesos, parâmetros ou ações iniciais.

<!-- início da tabela gerada -->
| Perfil | GN | Pares com paridade | Síntese ou treino, Python → Rust (s) | Fluxo com replay, Python → Rust (s) | Ganho | IQR | Automático efetivo (ordem das etapas) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 12d-direct_gpi | n/a | 5/5 (sim) | 7,970 → 0,391 | 8,102 → 0,456 | 17,795 | 0,196 | python / python |
| 12d-gpi-gn | ligado | 5/5 (sim) | 2,748 → 2,185 | 2,850 → 2,254 | 1,264 | 0,169 | python / python |
| 12d-gpi | desligado | 5/5 (sim) | 0,866 → 0,242 | 0,955 → 0,307 | 3,046 | 0,090 | python / python |
| 12d-harmonic_vi-gn | ligado | 5/5 (sim) | 5,356 → 0,733 | 5,464 → 0,808 | 7,083 | 0,336 | hybrid / hybrid / python |
| 12d-harmonic_vi | desligado | 5/5 (sim) | 4,126 → 0,513 | 4,273 → 0,578 | 7,419 | 0,535 | hybrid / hybrid / python |
| 12d-new-quadratic-vi-gn | ligado | 5/5 (sim) | 3,702 → 0,727 | 3,788 → 0,798 | 4,721 | 0,416 | hybrid / hybrid / python |
| 20d-direct_gpi | n/a | 5/5 (sim) | 12,629 → 0,705 | 12,754 → 0,787 | 16,107 | 0,472 | python / python |
| 20d-gpi-gn | ligado | 5/5 (sim) | 3,889 → 3,049 | 4,023 → 3,136 | 1,227 | 0,119 | python / python |
| 20d-gpi | desligado | 5/5 (sim) | 1,234 → 0,308 | 1,364 → 0,403 | 3,353 | 0,184 | python / python |
| 20d-harmonic_vi-gn | ligado | 5/5 (sim) | 17,433 → 1,315 | 17,568 → 1,411 | 12,669 | 0,869 | hybrid / hybrid / python |
| 20d-harmonic_vi | desligado | 5/5 (sim) | 14,546 → 0,940 | 14,686 → 1,066 | 13,912 | 0,703 | hybrid / hybrid / python |
| 6d-direct_gpi | n/a | 5/5 (sim) | 2,095 → 0,446 | 2,146 → 0,494 | 4,363 | 0,314 | python / python |
| 6d-gpi-gn | ligado | 5/5 (sim) | 0,648 → 0,497 | 0,706 → 0,551 | 1,245 | 0,028 | python / python |
| 6d-gpi | desligado | 5/5 (sim) | 0,355 → 0,206 | 0,418 → 0,255 | 1,577 | 0,038 | python / python |
| 6d-harmonic_vi-gn | ligado | 5/5 (sim) | 0,980 → 0,317 | 1,056 → 0,365 | 2,766 | 0,209 | hybrid / hybrid / python |
| 6d-harmonic_vi | desligado | 5/5 (sim) | 0,786 → 0,250 | 0,875 → 0,302 | 2,863 | 0,119 | hybrid / hybrid / python |
| adaptive-local-2d | n/a | 5/5 (sim) | 0,141 → 0,074 | 0,141 → 0,074 | 1,976 | 0,124 | hybrid |
| adaptive-tensor-1d | n/a | 5/5 (sim) | 0,163 → 0,067 | 0,163 → 0,067 | 2,319 | 0,129 | hybrid |
| adaptive-tensor-3d | n/a | 5/5 (sim) | 0,628 → 0,173 | 0,628 → 0,173 | 3,649 | 0,034 | hybrid |
| uniform-1d | n/a | 5/5 (sim) | 0,048 → 0,025 | 0,048 → 0,025 | 1,859 | 0,072 | rust_wasm |
| uniform-2d | n/a | 5/5 (sim) | 0,066 → 0,025 | 0,066 → 0,025 | 2,581 | 0,239 | rust_wasm |
| uniform-3d | n/a | 5/5 (sim) | 0,104 → 0,033 | 0,104 → 0,033 | 3,252 | 0,329 | rust_wasm |
| uniform-4d | n/a | 5/5 (sim) | 0,200 → 0,043 | 0,200 → 0,043 | 4,758 | 0,171 | rust_wasm |
| uniform-5d | n/a | 5/5 (sim) | 0,662 → 0,136 | 0,662 → 0,136 | 4,946 | 0,122 | rust_wasm |
<!-- fim da tabela gerada -->

Os [dados brutos integrais](evidence/FASE_13_COV15_RAW.tar.gz) incluem envelopes, braços de frio-processo, replay fora de nós, RSS/PSS, logs e o JSONL VANT. Caminhos locais nos logs foram substituídos por marcadores; as leases efêmeras receberam identificadores anônimos consistentes, preservando igualdade. Saídas numéricas, parâmetros, tempos, estados e hashes científicos foram preservados. SHA-256 do pacote: `613d5bf8872cc0fd842135c6a0effc9c08c5bf5f149b8a2eafcfc05028a6b064`.

Na base de 90 pares em 18 perfis, 12 chegaram a 3× e três a 10×. Com os seis perfis suplementares GN ligado, são 120 pares/24 perfis: 14 atingiram 3× e quatro atingiram 10×. O tempo do VANT longo é analisado separadamente da matriz de perfis curtos. Não chegaram a 3×: uniforme 1D e 2D, adaptativa 1D e 2D, GPI convencional no VANT 6D, e VI curta no VANT 6D, com GN desligado. Nos suplementos GN ligados também ficaram abaixo da meta os três GPIs convencionais e a VI curta VANT 6D. Após a análise por etapa, a ação técnica prioritária na adaptativa é separar Wasm, empacotamento/cópia e validação no indicador antes de escolher o próximo porte: na 2D os indicadores custaram mediana de 15,5 ms por ensaio, dos quais 9,7 ms no temporizador do callback de avanço (Wasm, ponte e validação combinados); Howard consumiu 3,5 ms. Em problemas mínimos, o custo fixo do Worker pode ter peso relevante, mas a tabela não identifica causalmente todo o custo fixo.

## Reprodução do VANT completo histórico

Configuração original: VANT 6×2, tempo mínimo, 1.536 pontos de treino, 96 de validação, semente 0, 40 atualizações do crítico, 80+100 épocas do ator e horizonte 16. O coletor histórico roda na UI real da prévia e registra cada fase; no mesmo par mantém a configuração e muda só o pedido de motor. São cinco pares alternados por condição de GN. A razão histórica inclui crítico + ator com diagnóstico automático e exclui o replay de diagnóstico separado, que também foi reexecutado.

| Gauss–Newton | Pares | Chegadas e permanência por braço | Mediana do ganho atual | IQR | Mediana histórica |
| --- | --- | --- | --- | --- | --- |
| Desligado | 5/5 | 4/4 e 4/4 | 3,323× | 0,103 | 3,282× |
| Ligado | 5/5 | 4/4 e 4/4 | 3,338× | 0,124 | 3,370× |

Todos os 20 braços concluíram as quatro operações e os dez pares passaram na paridade de pesos, histórico, ações, trajetórias, chegada e permanência. Foi preservado o patamar observado de 3× para os dois perfis completos no ambiente atual. Não inferimos melhora ou perda causal comparando os números com o hardware e o contexto da execução antiga. O diagnóstico separado em Rust forçado agora comprova RK4 nativo e continua híbrido; isso não altera a definição da métrica histórica.

## O que foi executado

- Uniforme: o Worker registrou uma tabela Rust de transporte e uma chamada Rust a Howard por síntese. A medição cobre o tempo total; não deduzimos o custo de cada kernel só desses dois contadores.
- Adaptativa 2D: três níveis, seis chamadas Rust ao avanço, três a Howard e três construções de stencil em Python por execução forçada; contadores e cópias por nível documentam por que é uma rota híbrida.
- GPI convencional: Rust executou RK4 e lotes de redes, enquanto ajustes do crítico e sua validação continuaram em Python. No primeiro par quente sem GN, a instrumentação de ponte do treino registrou 270.600, 557.928 e 827.240 bytes para 6D, 12D e 20D. São bytes de ponte atribuído pela instrumentação, não RAM total nem todo o tráfego do navegador.
- GPI direto: a fita retida e o adjunto reduzem o tempo dos problemas maiores ensaiados; Python ainda controla o treino e os ramos não cobertos. Os mesmos dois casos 12D/20D registraram 1.802.572 / 3.005.292 bytes instrumentados no treino. A parcela acelerada não implica que a política seja boa: nos seis perfis GPI/direto iniciais, todas as quatro condições de partida deram `arrival_timeout` na janela de 1 s, em ambos os motores.
- Simulação: nos ensaios forçados GPI/direto, o replay efetuou 24 linhas RK4 nativas, enquanto a seleção de política e o controle do ensaio continuaram no host. A UI de malha mostra separadamente síntese e rollout híbrido; o rollout Python usa o envelope legado sem campo `engine`.

## Partida em processo frio

Uma partida por motor, em navegador e Worker novos, para sete perfis. Inclui a leitura/verificação do manifesto, inicialização e toda a operação, com navegação local. Não é estimativa de tráfego WAN e não entra no quociente quente. Exemplos Python → Rust: uniforme 1D 7,145 → 8,053 s; adaptativa 2D 6,996 → 6,974 s; GPI 6D 7,540 → 7,453 s; direto 20D 20,454 → 8,467 s. Uma observação por braço não é distribuição. Em caso pequeno o custo de partir o runtime domina e o total pode não melhorar.

## Memória e recuperação

Sonda separada do cronômetro: malha uniforme 5D, 3.125 nós e 28.125 pares nó×ação, desktop 1180 px e móvel emulado 390 px. Leitura de `/proc/<pid>/smaps_rollup` a cada 25 ms alvo na árvore do navegador, incluindo Chromium e Pyodide. Pico de RSS total 1,043–1,047 GB; PSS 0,820–0,824 GB, nos seis ensaios (Python, Rust forçado e Automático). A mesma sessão foi reutilizada, com um baseline por ensaio: retenção e variabilidade impedem concluir economia de RAM a partir desses seis números. Não medimos RSS por perfil sem malha; orçamento estimado e bytes de ponte não são RSS. O teste de recusa não tenta alocar o caso exagerado nem provoca OOM.

O gate cobre 404 real com origem própria, indisponibilidade sem troca silenciosa do modo forçado, cancelamento com invalidação da política/lease e retomada, recusa móvel por orçamento nos três modos, reabertura de arquivo novo preservando o resultado Rust separado da escolha Python atual, e replay do arquivo legado sem retreino.

## Reprodução

```sh
npm --prefix web run build
python scripts/project_governance.py
python -m pytest -q tests/oracles/test_rust_cov_base.py tests/wasm/test_rust_cov_worker.py \
  tests/e2e/test_rust_cov_ui.py tests/performance/test_rust_cov_profiles.py
CONTROLLAB_COV15_SOURCE=13d0be0eb74058415e0168f93636225f0e88bebc \
  CONTROLLAB_COV15_EVIDENCE=/caminho/local/saida \
  python -m pytest -q tests/performance/test_rust_cov_profiles.py
```

Os utilitários de [memória](../../tests/performance/rust_cov15_memory.py), [partida em navegador novo](../../tests/performance/rust_cov15_cold.py) e [tabela](../../tests/performance/rust_cov15_rows.py) permitem reproduzir os complementos fora da janela de temporização.

```sh
PYTHONPATH=. COV15_MEMORY_RESULT=/caminho/local/memoria.json   python tests/performance/rust_cov15_memory.py
PYTHONPATH=. python tests/performance/rust_cov15_cold.py   --directory /caminho/local/frio --source 13d0be0eb74058415e0168f93636225f0e88bebc   --profiles uniform-1d adaptive-local-2d 6d-gpi 12d-gpi 20d-gpi 6d-harmonic_vi 20d-direct_gpi
python tests/performance/rust_cov15_rows.py /caminho/local/saida
```

 Executar sem xdist e sem simultaneidade com outra suíte, no checkout exato e apontando para a compilação verificada. Sem a variável de evidência, o gate roda os dois perfis curtos de paridade; ele não transforma os outros perfis em testes vazios.

## Quadro de lacunas e próximos ensaios (sem mudar o Automático)

| Perfil abaixo de 3× na matriz base | Evidência medida (candidata) | Hipótese a testar, não conclusão | Frente e regressão proposta |
| --- | --- | --- | --- |
| Uniforme 1D/2D | 1,859× e 2,581×, ganho absoluto típico de ~23 e ~41 ms; transporte e Howard nativos. | Sobrecusto fixo de RPC/packing tem peso maior para tabelas pequenas. | F7: separar packing, transporte e kernel; repetir os mesmos cinco pares, 9 ações e trajetórias off-grid antes/depois, sem usar só tempo de Wasm. |
| Adaptativa tensor 1D e local 2D | 2,319× e 1,976×; callback do indicador (Wasm + ponte + validação) em 15,4/9,7 ms e Howard 2,4/3,5 ms. | Cópias extras, views ou conversões podem pesar; o temporizador não identifica a parcela isolada. | F6/F7: instrumentar Wasm, cópia e validação separadamente; provar snapshots pós crescimento da memória, ações e defeitos iguais, cancelamento/lease e tempos por nível antes/depois. |
| GPI VANT 6D sem GN; GPI GN ligado em 6/12/20 neste corte | 1,577× sem GN no 6D; RK4/MLP nativos, ajuste/validação do crítico em Python. Com GN o traço atual não inclui propostas GN nativas no GPI; a VI as registra. | Agrupar chamadas se a ponte dominar; vetorizar apenas a cauda admissível se o gargalo for crítico escalar. Não mudar agenda/amostras, ordem e empates. | F6/F7: medir treino com primeiro diagnóstico, replay RPC separado e execução GN; isolar contadores por caminho e comparar pesos/ações com sementes intactas. |
| VI curta VANT 6D | 2,863× sem GN; crítico+ator no RPC híbrido, diagnóstico automático separado no fluxo lógico e replay medido separadamente. | Só priorizar otimização da ponte ou simulação se o perfil por etapa mostrar peso real; não ocultar a bateria do cronômetro. | F6/F7/F9: conservar a entrada e a perda, escolher trecho por tempo atribuído; reproduzir também VANT completo histórico antes de proclamar preservação de ganho. |

Nos 15 pares adaptativos da base, as políticas internas terminaram com status convergido, mas a sequência externa parou no limite de dois refinamentos (não por tolerância do indicador). O teste compara os defeitos e o motivo de parada; **não** certifica convergência adaptativa.

## Encaminhamentos, sem mudança no Automático

- **F6/F7, adaptativa:** separar a parcela `advance_bridge_and_validation_seconds` em cópia, validação e chamada, depois reduzir ida/volta de pequenos lotes (sem eliminar validações) e reavaliar malhas de 1/2 dimensões com os mesmos níveis e oráculos.
- **F6, GPI 6D:** primeiro distinguir custo fixo do transporte e o cálculo ainda em Python. O ganho de perfil curto na bancada não autoriza escolher Rust automaticamente para todo GPI nem atribuir diferença de desempenho ao Gauss–Newton.
- **F9, regressão de desempenho VI:** o ensaio curto COV15 não repete os 40–160 passos/épocas do ensaio longo PERF. A comparação igualada de cinco pares por configuração foi executada separadamente na revisão atual. Não extrapolar a outros modelos ou a todo perfil de VI.
- **Maestro:** se a fase precisar fechar mesmo com casos de duração de dezenas de ms abaixo de 3×, tratar isso como exceção explícita aos critérios em vez de substituir a métrica por apenas tempo dentro do Wasm. O ganho condicional nos perfis grandes não transforma os pequenos em aprovação.

## Navegadores

Gate funcional inicial: Chromium 158.0.8127.0, 27/27 em 63,64 s. Firefox 153.0: 4/4 em 93,65 s para síntese uniforme 1D, rollout Worker e UI com exportação e reabertura em 390/1180 px, não toda a matriz. Gate ampliado Chromium: 29/29 em 65,30 s, com dois estados iniciais fora de nós por variante (1–5D uniforme, 1–3D adaptativa) e os três pedidos de motor; checa ação exata, tempo/estados/custo, interpolação do valor inicial e parada. Foram 48 rollouts; na adaptativa 2D ambas as partidas completaram a janela sem chegada, de maneira idêntica. Os oráculos nativos (malha, GPI, direto, perdas, LQR e simulação) repetiram 58/58. A política nodal inteira de 3–5D não é exposta pelo RPC e não é apresentada como medida.

## Situação do aceite

Os resultados abaixo da meta mínima de 3× são lacunas de desempenho, mesmo com paridade e despacho Rust comprovado. Nenhum perfil é promovido automaticamente por esta entrega; valores acima de 3× são condições observadas, não garantia para todo caso/navegador/dispositivo da mesma dimensão. O fechamento depende de revisão independente e publicação verificada.

A compilação de equivalência no pai test-only `b123904f6cf04c2b60f49c6846a19c9c25aa0855` produziu o mesmo manifesto e os mesmos 48 ativos byte a byte. O único delta Git é o teste de seletor legado `tests/e2e/test_rust_engine_selection.py`. Os dados mantêm o SHA realmente medido `13d0be0`. A revisão independente, a decisão de exceções e o deploy/Wiki são registros separados desta autoria.

Em **2026-12-21 03:39:22 UTC**, a leitura pública direta do [manifesto dos canais](https://kozttah.github.io/ControlLab_Web/pages-channels.json) apontava prévia `b123904f6cf04c2b60f49c6846a19c9c25aa0855` e estável `42a0811792c3f160f73b42e14dbf6de52f88e591`. O manifesto, `app/main.js` e o Wasm da prévia foram baixados e comparados byte a byte com o artefato experimental local. O manifesto estável preservou o SHA-256 `2bc6a2f928f16cf415c0e199dc6795f98f42a57850e3e0d138eea0eef2991f4d`. A [execução A–G do pai test-only](https://github.com/kozttah/ControlLab_Web/actions/runs/50717870659) concluiu com sucesso. Essa é a identidade pública do **produto medido**, não a publicação deste relatório nem da atualização de Wiki.
