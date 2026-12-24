# Handoff F9 — WP-P13-WG-MP01-F6-SCIENCE

**Parecer:** accepted exclusivamente no escopo privado CPython do algoritmo experimental MP, simulador FP32 e continuação de treino do crítico VI f64; GN desligado, alvo caixa, custo unitário, perfil restrito. Pai 25c7cc44f7696ae00526cfd61878a8b4a5dd7e7a, candidato 9001cbbdb1cae20beb702c939905e08d9317452b, árvore a28256aca159e14dd219b27df59ef4df0875e01e. F9 independente da frente F6. ADR-WG-P13-MP e CL-DIR-001 Apêndice E. Não constitui aceite de GPU, Worker, hardware, aceleração, interface, Automático, equivalência bitwise ou estabilidade global.

## 1. Identidade e gates
F9 conferiu a comparação exata com o pai, cinco arquivos, e hashes locais antes dos ensaios V1:
- control_lab/optimization/optimal_control/webgpu_mp_stage.py, SHA256 ea58a870312848ee4886968ae0b39bf2ba1474833cfaa2777f2a34d7fb85c350, blob 38dd126a1eb6fd2c32a6f04b7e8640693df55f78.
- control_lab/optimization/optimal_control/webgpu_batch_continuation.py, SHA256 fed59e27e0270c30483fea911047cdfb4a596c3e099d9dd51c119f1f2af0e055, blob ed73b5677a4ac6d6243cfae91fd9ea55d800a24c.
- control_lab/optimization/optimal_control/harmonic_vi.py, SHA256 7bcefc9dd6f236cda73af3a1535a8d00ec3b9e9c2db2c1d1934763834503d4d7, blob a2c0305d61ca1812c3fdcce03dca10ddd36d576a.
- control_lab/optimization/optimal_control/actor_loss_train.py, SHA256 fee1f4892775b98054bdc7e827c38dd5e12fbf36ae87f59f70c165f9349e1d86, blob 7836cb7fc12b33230cca5995449d66f826f7a244.
- tests/unit/f6/test_webgpu_mp_science.py, SHA256 e67dbf5f75e2b64116daab92f5c15155c61fec4bd0a5f6f51c63bbfc2bf43a4b, blob 6cad4d7d20ab55f6c512ce82155740badf3944a0.

Verificação local CPython com NumPy 2.3.5/SciPy 1.17.0. Gate governança 370/33/406, Ruff format 0.11.13 (1982 blocos históricos /141 arquivos e 394 estritos), lint PASS, auditoria de exceções 33 sem novas ou alteradas. Pytest 72/72 (15 dedicados e 57 regressões de I04A, I03, harmonic_batch, actor_loss_vi e oráculo de exceções, zero skip/error), mypy 1.15.0 das sete fontes dos scripts e pacote inteiro 176 PASS. Nenhuma mudança na baseline de qualidade. CI/Pages da integração ainda devem ser verificados pelo Maestro.

## 2. Congelamento prospectivo
F9 congelou o protocolo antes de examinar resultados MP e comunicou F6. Registro prospectivo de 10 células SHA256 26728e5224c2258e7398657467543e30eeda4ef18cda9a42c0fb763be9056e5d: fixtures históricas por corpo AST de tests/performance/meshless_worker_perf.py (SHA256 611abcb856968b7eab819aa14db54087406b62f9c2467c58893eebedd6975d92) e JSON VANT de docs/audits/FASE_13_PERF_RUST.md (cdb28436e0a6e34af3cb14eb1eb3ab281aea335908f51ca7da2234e1d7ba7aea). 6×2/12×4/20×8, seeds 0/9/17, 1536/96, 2 atualizações, mais VANT 6×2 seed 0, 40 atualizações. Model.sample_splits (1536,96,96,seed), as duas primeiras matrizes idênticas ao treino original test=1, terceira matriz de 96 pontos de avaliação disjuntos. Quatro inícios de bateria originais + primeiros quatro do holdout, 28 s de chegada, 3 s pós-contato, 3 subpassos, dt original. Não selecionar sementes ou modificar dinâmica/custo/sampling/limites. Para a pré-evidência MP01 executaram-se integralmente três células curtas seed 0; a qualificação completa de dez células, todas trajetórias, segunda referência Rust de produção, Worker e hardware continua MP04/05. Identidade SHA256 da configuração JSON compacta ordenada, matrizes f64 little-endian em ordem C:
| Célula | DTO tipado | Treino | Validação | Holdout | Rollout |
|---|---|---|---|---|---|
| 6/0/2 | f0873d1635cb97447292dba3edfdc2ad0d4558849441907e2730fd465c09d4e1 | 2d3d97973bd887db3dc009e9cddc7afce482a139e353236836e1dcc032226af8 | 97ae21bf858f6cd2856c6ce2ca38d8a008fa9319b04e441bdc9d43ef1e463e3e | fb5c369070a7c77dd9c8fecb37037b5d4d7ea454189c0051f5963381267610b7 | 6b938c8f579d30bc41b2cb71fb95d9ab5591c78a4e7b923c1cda9f70f43b6052 |
| 12/0/2 | 0e1fc3123a18930631708b58c4ad30d0b24f8193d61718bee2b07daa034a1f86 | 351de52534deddfd385d32c898be8fe9e167c47eb8dad40f6368274776bda2e3 | ed4d3dfb4d3aed0189e909403d7a3c118567a3d12bef9b7f4fb4f6ccb5c5ffe0 | b694466fe6670fab5f140449cea327fa293f888578e99215f83a3332334887f1 | 3973bee24cb922dabb0b4f7e55d335ad26232fcd4a38a3a8978eb49a751dcdfc |
| 20/0/2 | a523bc0e3ffa7470db02c15bac244211084173c6c24643591554c6565c9044b7 | da07b74769e555be2327c9fd4739511a6d1e0c835f973a36cfe85cfb249f9ec6 | ae7bce8ae4ae59034d9cc4f34ee2d90b6883d8c2c6c9ae0147578d7c5080f611 | df8622444fb1d36f8c7ad013415318fc1a2837dd3e1c879e88434d6f89462d7a | 76c2d61e6eaaf90989e2d3e5d527d0cffba52f79388e623cf42eaf9612948e13 |

## 3. Evidência independente CPython
Um roteiro independente F9 (SHA256 18d51a7f53c160fc5171a87a65d1d497a209c17329ef48026ca2cb60faf3a02b) executou tanto a continuação exata I04A de referência como MP, três treinamentos completos seed 0 e 2 atualizações; observou cada grupo original sem alimentar o oráculo na decisão MP. Independentemente recalculou BatchObjective.evaluate no shape original por slot, comparando mínimos, ordem, máscara admissível e score da escolha efetiva com incumbente incluído; grupos de fallback seguem a referência original e foram confrontados também por adversários. Dados FP32 foram exclusivamente da simulação CPU, não da GPU. Mediu chamadas reais de reavaliação (escalar e grupo original) e contou linhas genuinamente admissíveis do oráculo não reavaliadas integralmente em f64, separadas do saldo líquido. Rechecagem do candidato contém trabalho extra de crítico f64 além da chamada escalar; não equivale a custo temporal nulo.

| Perfil | Grupos | Propostas e observações simuladas | Linhas-barreiras | Vencedores f64 | Replay f64 de linha | Replay integral f64 (grupos) | Omissão líquida | Admissíveis não reavaliadas f64 (bruto) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| VANT 6×2 | 76 | 29.472 | 6.624 | 851 | 3.238 | 24.000 (38) | 1.383 | 894 |
| Anel 12×4 | 252 | 56.352 | 9.184 | 4.197 | 22.518 | 16.821 (49) | 12.816 | 14.734 |
| Anel 20×8 | 422 | 94.611 | 9.137 | 4.357 | 40.368 | 21.114 (54) | 28.772 | 29.487 |

Regret por seleção contra o custo f64 original na mesma linha/grupo/base/incumbente: max 0 nas três execuções neste diagnóstico, nenhuma divergência de admissibilidade; diferença máxima absoluta do score reavaliado conhecido 2,22e-16, 3,33e-16, 3,33e-16 respectivamente. Mesma contagem lógica da referência em cada perfil, dois itens de histórico de atualização para ambos; a saída do treino preserva o algoritmo de regressão Adam f64 e ordem/estado aleatório, sem substituição por valores aproximados. Três snapshots de cada crítico (inicial e após cada atualização) avaliados independentemente em conjunto treino+validação+holdout com operador original f64: sem divergência de máscara dos alvos VI. Máx |ΔW| entre snapshots ≤ 1,11e-16 / 1,11e-16 / 2,22e-16; RMS ≤ 1,69e-17 / 3,13e-17 / 3,90e-17 para 6/12/20; aumento máximo do residual ≤ 0, RMS ≤ 5,56e-17. Nenhuma evidência de divergência material nessas três células. Não converter esses resultados em enclosures, equivalência universal ou tolerâncias adaptadas.

Guardas prospectivas inalteradas: gap 5e-4; g 1e-6·max(1,abs(g)); w 2e-5; endpoint 1e-4 em norma infinita normalizada; score 1e-4; fronteira 1e-4. O código seleciona pela estimativa FP32, reexecuta e verifica candidato em f64 (incl. endpoint/terminal), avalia todos os concorrentes de uma linha na ordem ordinal quando houver dúvida, com incumbent f64 e direção congelada; somente falha estrutural ou linha sem solução admissível obriga o grupo original completo. Não rotula shape escalar como batch bitwise. A prova independente de classe nesta fase é máscara de admissibilidade, com verificação terminal pela guarda do candidato e testes; o confronto completo de classes/diagnóstico/rollouts permanece MP04. Não houve comparação física de speedup. Contadores observed não são marcadores GPU e evitado não implica aceleração.

Adversários de teste dedicados: empate analítico verdadeiro com dinâmica zero preserva ordinal da primeira alternativa; near-tie, fronteira, não finito, flags inconsistentes, discrepâncias independentes de g/w/score/endpoint causam replay por linha; fallback integral para marker/dtype/shape/ausência, topology não suportada gera resultado idêntico ao treino de referência; duplicata/stale/cancelam sem publicação parcial; snapshots readonly e shape canônico. F9 adicionalmente injetou marker inválido, flag não booleano, shape/dtype incorretos, indisponibilidade e score negativo em primeira barreira real 20D; em todos os seis casos, o grupo integral reproduziu exatamente os arrays, ordem e comandos da barreira seguinte da referência f64. Identidade cruzada de sessão/generation e GPU readback real são obrigação MP02/MP03, não suprida por matriz local. Nenhum caminho público ou engine preference alterado.

## 4. Checklist Apêndice E
| Item | Requisito | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Identidade e escopo | F9 | Pai/candidato/árvore e cinco blobs exactos acima, MP01 privado | CONFORME |
| 2 | Ciência e algoritmo | F9 | Snapshot congelado, RK4/custo/MLP FP32 simulados e seleção/replay f64, ordem e Adam | CONFORME |
| 3 | Testes | F9 | 15 dedicados e 57 regressões independentes; 72/72, sem skips | CONFORME |
| 4 | Adversários e segurança | F9 | Replay por linha, seis fallbacks integrais reproduzidos, empate/cancelamento; sessão real MP02 | CONFORME |
| 5 | Ownership | F9 | Cinco arquivos F6 permitidos; nenhum arquivo EPI/MAX/stable/public DTO | CONFORME |
| 6 | Gates estatísticos/qualidade | F9 | Três treinos completos seed0, regret/admissibilidade e W/residual em três snapshots com oráculo original | CONFORME |
| 7 | CI e qualidade local | F9 | Governança, Ruff format/lint, auditoria33, mypy7/176; CI real da integração pendente | CONFORME |
| 8 | Proveniência | F9 | Fixture prospectiva congelada, hashes, propostas/replays/omissões reais, observação CPU não GPU | CONFORME |
| 9 | Desempenho e compatibilidade | F9 | Omissão líquida positiva, admissíveis omitidos e custos extras explicitados; sem speedup físico nem UI | CONFORME |
| 10 | Limitações e dependências | F9 | MP02–06 continuam obrigatórias, MP04 matriz/Worker/duas referências/rollouts, MP05 hardware, MP06 somente por célula | CONFORME |

## 5. Parecer independente
Veredito F9: accepted, escopo MP01 privado CPython com simulação FP32 experimental, seleção e reavaliação f64, três células completas aprovadas. Não liberar produto/WebGPU, interface ou Automático; MP02–06 permanecem bloqueadas até seus respectivos gates. Commit SHA auditado: 9001cbbdb1cae20beb702c939905e08d9317452b.
Revisor independente: F9.
Data (UTC): 2026-12-24. Nenhuma alteração de aceite exato I04B ou outros históricos autorizada.
