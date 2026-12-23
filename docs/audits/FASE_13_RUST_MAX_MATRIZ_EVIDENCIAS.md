# Fase 13 — Matriz intermediária factual de cobertura e desempenho (F9, 23/12/2026)

**Minuta para revisão independente, não normativa.** Produto de referência `5223f290a2a78944405c8a00132de406ae41ac83`, manifesto SHA-256 `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361` (48 ativos). Base da disposição proposta publicada `4f674b3a226bdc3aaff37c64d0f8a154d641543f`: 385 registros, 362 aceitos, 23 pendentes; nenhum status é alterado por esta minuta. Não é fechamento COV15 nem MAX. A matriz separa cobertura, paridade e desempenho; não é avaliação de qualidade de controle universal.

## Leitura e decisão

P = Python solicitado/efetivo no braço de referência; R = Rust/WASM solicitado. R* = evidência de execução do caminho principal em Rust, com componentes host remanescentes; **não** significa execução integral nativa, nem afirma o campo literal `engine` de todos os envelopes. Os relatórios recentes resumem proveniência dos braços e não imprimem cada enum de estágio, de modo que não se inventa a etiqueta do envelope. No BOX, houve também paridade da escolha Automático sem alteração de roteamento; não constitui classificação nova. Point/VANT não testaram promoção de Auto.

C = candidato **somente pelo componente temporal**: mediana >1,5× e 5/5 pares >1,5×; depende de validação de recursos, Worker, dispersão e decisão de coordenação. Dsp = mediana >1,5×, mas um par abaixo do piso; não recomendar promoção agora, investigar consistência. P = não recomendar promoção por mediana ≤1,5×. Nenhuma letra indica alteração executada; preserve a política existente. O filtro adicional dos cinco pares >1,5× e margem sobre piso >IQR é proposta conservadora, não gate normativo aprovado. 3× meta de engenharia, 10× excelência. NE = não executado nesta série; ND = tentado sem evidência válida/qualificável. Não atribuir números de memória de outros builds/perfis.

Códigos de atribuição (componentes observados, não contabilidade exaustiva):
- **U**: transporte e Howard em Rust na síntese; host mantém orquestração/validação e transferência, não medidos isoladamente. **A**: avanço e Howard Rust; stencils/estrutura adaptativa no host (três builds Python no 2D da auditoria); última política preservada quando `partial/converged/refinement_limit`. Não inferir tolerância final.
- **G**: RK4/lotes de rede Rust; ajuste/validação do crítico no host. **G+**: adicionalmente propagações RK4 de sondas/candidatos GN em Rust, mas residual/logits, Jacobiano/amortecimento, solve, trust/busca linear e decisão permanecem host. Diagnóstico/replay incluem trabalho host, não se alega GN integral nativo.
- **D**: fita/adjuntos e VJP Rust; host controla treino e ramos remanescentes. No replay BOX forçado há RK4 Rust, seleção de política e controle do ensaio host; não é todo o replay nativo.
- **V**: VI/busca gulosa, domínio RK4, professor do ator, MLP VJP e trajetórias em Rust nos treinos completos; ajuste/coordenação/diagnóstico host, sem isolar todo custo. **V+**: GN próprio da VI, não confundir com GN GPI; no Point há `python_scalar_gn_rows`. **R** (código de etapa): refit R+B com crítico Python precursor congelado fora da medição, professor/ator nativo parcial; diagnóstico e controle do treino host. V/R na série Point medem respectivamente somente crítico/ator.
- Sufixo **L**: também avaliação LQR terminal Rust (não apenas `rust_terminal_rows` isolado). Em U/A estágios transport/Howard e terminal separados no solve; em VI/GPI/refit/direta contadores terminais no mesmo estágio principal. Rollout pelas próprias leases/token de cada motor validado fora do tempo para Point grids. Diagnóstico do treino conjunto/refit Point é Python. Evidência: [auditoria de cobertura inicial](FASE_13_COV15_RUST.md), [GN6](FASE_13_COV15_GN6_R5.md), [MAX05](FASE_13_MAX05_GPI_GN_WORKER.md), [Point Final](FASE_13_COV15_POINT_FINAL.md), [VANT corrigido](FASE_13_COV15_VANT_CORRIGIDO.md). Cópias/bridge são subconjunto atribuído, não RAM total ou decomposição exaustiva.

## A. BOX corrigido — 24 perfis

[Run 51142215672](https://github.com/kozttah/ControlLab_Web/actions/runs/51142215672), [relatório](FASE_13_COV15_BOX_CORRIGIDO.md), candidato b924dfb9, Chromium 151.0.7922.34. Cinco pares aquecidos alternados por linha (120/120 válidos; paridade e proveniência). Medida = soma solução/treinamento (crítico+ator quando aplicável) + diagnóstico separado quando aplicável. IQR dos quocientes pareados, não razão das medianas.

| Perfil | Motor solicitado → efetivo (par) | Código de parcela Rust/host | Mediana × | IQR | >1,5× | Memória | Recomendação Auto |
|---|---|---|---:|---:|---:|---|---|
| `uniform-1d` | P→P; R→R* | U | 1.734 | 0.165 | 5/5 | NE | C |
| `uniform-2d` | P→P; R→R* | U | 2.644 | 0.054 | 4/5 | NE | Dsp |
| `uniform-3d` | P→P; R→R* | U | 3.715 | 0.103 | 5/5 | NE | C |
| `uniform-4d` | P→P; R→R* | U | 4.720 | 0.209 | 5/5 | NE | C |
| `uniform-5d` | P→P; R→R* | U | 5.026 | 0.060 | 5/5 | NE | C |
| `adaptive-local-2d` | P→P; R→R* | A | 2.047 | 0.132 | 4/5 | NE | Dsp |
| `adaptive-tensor-1d` | P→P; R→R* | A | 2.410 | 0.031 | 5/5 | NE | C |
| `adaptive-tensor-3d` | P→P; R→R* | A | 3.720 | 0.078 | 5/5 | NE | C |
| `6d-gpi` | P→P; R→R* | G | 1.578 | 0.033 | 4/5 | NE | Dsp |
| `6d-direct_gpi` | P→P; R→R* | D | 4.206 | 0.033 | 5/5 | NE | C |
| `6d-harmonic_vi` | P→P; R→R* | V | 2.490 | 0.236 | 5/5 | NE | C |
| `12d-gpi` | P→P; R→R* | G | 3.065 | 0.077 | 5/5 | NE | C |
| `12d-direct_gpi` | P→P; R→R* | D | 16.555 | 0.114 | 5/5 | NE | C |
| `12d-harmonic_vi` | P→P; R→R* | V | 7.045 | 0.528 | 5/5 | NE | C |
| `20d-gpi` | P→P; R→R* | G | 3.287 | 0.100 | 5/5 | NE | C |
| `20d-direct_gpi` | P→P; R→R* | D | 15.449 | 0.877 | 5/5 | NE | C |
| `20d-harmonic_vi` | P→P; R→R* | V | 13.744 | 0.675 | 5/5 | NE | C |
| `6d-gpi-gn` | P→P; R→R* | G+ | 1.836 | 0.027 | 5/5 | NE | C |
| `6d-harmonic_vi-gn` | P→P; R→R* | V+ | 2.828 | 0.162 | 5/5 | NE | C |
| `12d-gpi-gn` | P→P; R→R* | G+ | 4.178 | 0.067 | 5/5 | NE | C |
| `12d-harmonic_vi-gn` | P→P; R→R* | V+ | 7.427 | 0.073 | 5/5 | NE | C |
| `20d-gpi-gn` | P→P; R→R* | G+ | 4.804 | 0.128 | 5/5 | NE | C |
| `20d-harmonic_vi-gn` | P→P; R→R* | V+ | 13.319 | 0.178 | 5/5 | NE | C |
| `12d-new-quadratic-vi-gn` | P→P; R→R* | V+ | 4.568 | 0.033 | 5/5 | NE | C |

Medianas: 24/24 >1,5×, 16/24 ≥3×, 4/24 ≥10×; 120/120 razões >1, 117/120 >1,5×. 21 C e três Dsp. Os três perfis adaptativos foram explicitamente validados com última política convergida, estado de solução parcial/inconclusivo e limite de refinamentos, não convergência do indicador. A correção do comparador não modificou a carga numérica; não combinar com os 105/120 pares da campanha rejeitada nem com séries históricas. Profile-cold não é processo frio.

## B. Point Current9 V6 — 9 perfis

[Run 51225621957](https://github.com/kozttah/ControlLab_Web/actions/runs/51225621957), [relatório](FASE_13_COV15_POINT_FINAL.md), candidato 89365187, Chromium 151.0.7922.34. 45/45 pares aquecidos e proveniência principal+terminal em cada medido; cronologia privada de 134 registros verificada pelo produtor/verificador revisado no runner (F9 recomputou as estatísticas sanitizadas). Cronometragem primária: solve das malhas; VI somente crítico; refit somente ator; GPI/direta treino conjunto com diagnóstico embutido. Não comparar com a janela do BOX ou VANT e não combinar com Point9 histórico.

| Perfil | Motor solicitado → efetivo (par) | Código de parcela Rust/host | Mediana × | IQR | >1,5× | Memória | Recomendação Auto |
|---|---|---|---:|---:|---:|---|---|
| Malha uniforme 1D | P→P; R→R* | UL | 0,823920 | 0,037428 | 0/5 | NE | P |
| Malha adaptativa local 2D | P→P; R→R* | AL | 0,974650 | 0,006719 | 0/5 | NE | P |
| VI, crítico sem GN | P→P; R→R* | VL | 7,714783 | 0,341895 | 5/5 | NE | C |
| VI, crítico com GN | P→P; R→R* | V+L | 1,731416 | 0,009763 | 5/5 | NE | C |
| Refit ator R+B | P→P; R→R* | RL | 1,697685 | 0,014220 | 5/5 | NE | C |
| GPI convencional sem GN | P→P; R→R* | GL | 1,014680 | 0,009153 | 0/5 | NE | P |
| GPI convencional com GN | P→P; R→R* | G+L | 0,972875 | 0,010602 | 0/5 | NE | P |
| GPI direta B1 | P→P; R→R* | DL | 1,542610 | 0,004419 | 5/5 | NE | C |
| GPI direta B5 | P→P; R→R* | DL | 3,037295 | 0,012722 | 5/5 | NE | C |

29/45 vitórias Rust; 25/45 >1,5×; cinco C, quatro P, dois perfis ≥3×, nenhum ≥10×. Os cinco C superam o piso em todos os cinco pares; isto não resolve memória nem autoriza Auto. A adaptativa local tem política convergida, não indicador convergido. Os perfis curtos não certificam desempenho de controle universal.

## C. VANT longitudinal 6D completo — 2 perfis BOX separados

[Run 51165464167](https://github.com/kozttah/ControlLab_Web/actions/runs/51165464167), [relatório](FASE_13_COV15_VANT_CORRIGIDO.md), candidato 64c9f756, Chromium 151.0.7922.34. 1.536 pontos treino, 96 validação, 40 atualizações, ator 80+100 épocas, horizonte 16, seed 0, custo unitário e preset D16. Janela crítico + ator com diagnóstico automático; preparação e diagnóstico independente excluídos.

| Perfil | Motor solicitado → efetivo (par) | Código de parcela Rust/host | Mediana × | IQR | >1,5× | Memória | Recomendação Auto |
|---|---|---|---:|---:|---:|---|---|
| GN desligado | P→P; R→R* | V | 3,768050 | 0,092267 | 5/5 | NE | C |
| GN ligado | P→P; R→R* | V+ | 3,800740 | 0,025010 | 5/5 | NE | C |

10/10 pares completos, 20 braços, 4/4 chegadas e permanências em cada braço nas quatro condições originais; pesos/histórico/trajectórias e crítico congelado validados no runner. Não extrapolar para alvo pontual, outros sistemas ou máquinas. A prova LQR exige testes distintos. Não misturar com VANT histórico nem sua tentativa rejeitada.

## D. Cobertura funcional e lacunas (não é roster exaustivo de aceitação)

| Célula/combinação | Evidência e disposição |
|---|---|
| Malhas BOX 1–5D; adaptativas tensorial/local | A: paridade e execução principal Rust, 8 perfis. Adaptativas retêm última política convergida ao parar no limite. Não prova refinamento até tolerância/escala máxima em todos os casos. COV15-ADAPT01/02 aceitos (limite por RAM, empate e última política); cache/reúso experimental não habilitado. |
| GPI convencional e GN, GPI direta reversa, VI BOX | A: 16 perfis sem malha, incluindo anéis acoplados, custo quadrático e GN específico VI. B não prova GN integralmente nativo. GPI direto não admite GN; não contar combinação incompatível como cobertura. |
| Política MLP/enumeração, simbólico/quadrático/unitário, perdas de ator | Cobertura funcional histórica run [51132373958](https://github.com/kozttah/ControlLab_Web/actions/runs/51132373958) 132 verificações, MAX11A–L point C/D/E e COV15-JOINT01–04 composições aceitas; perdas regressão, erro Bellman, gradiente determinístico, adjuntos/retropropagação trajetória, REINFORCE; combinações R+B+C+D+E suportadas e split/joint por recortes. Isso não estabelece produto cartesiano inteiro, ganho individual de toda perda, nem cobertura de perdas generalizadas no GPI convencional. Não expandir escopo GPI. |
| Point/LQR uniforme/adaptativa, VI GN±, refit, GPI GN± e direta B1/B5 | Run [51219526474](https://github.com/kozttah/ControlLab_Web/actions/runs/51219526474): 9/9 perfis, 23 RPCs reais (solve + rollout próprio, precursor e braços de ator), paridade funcional. B: 45/45 pareamento de desempenho principal+terminal. |
| Point anéis acoplados 12D4/20D4 | Ring [51189959298](https://github.com/kozttah/ControlLab_Web/actions/runs/51189959298): 23/27 resultados (um offline, 16 suportados, seis recusas tipadas). Reteste [51220346722](https://github.com/kozttah/ControlLab_Web/actions/runs/51220346722): quatro VI 20D4 previamente com timeout Python passaram após igualar deadline de treino a 900 s da UI, sendo três joint (quadrático/quadrático, quadrático/zero, unitário/zero) e um refit quadrático/quadrático, 18 RPCs, principal+terminal e congelamento comprovados. Não é medição de speedup nem resultado universal; não reescrever histórico. |
| Point 20D8 | Seis recusas contratuais por limite de trimagem (quatro entradas max), não suporte funcional. BOX 20D8 permanece válido no escopo contratado, não transfere resultados. |
| Simulação e negativa de operação | 132 verificações históricas, comparadores BOX/Point e VANT, módulos ausentes, cancelamento/retomada, orçamento e reabertura conforme auditorias; não extrapolar para todos perfis móveis, política/qualidade outra carga. |
| Otimizações remanescentes | MAX06/07 GN nativo completo non-accepted (alteração de admissibilidade pelo solve; pequena diferença exp, sem interface estável identificada); MAX08C residência integral OFF; cache adaptativo e SIMD sem ganho demonstrado no piloto. [Disposição e proposta](FASE_13_RUST_MAX_DISPOSICAO_PROPOSTA.md). Não reduzir matemática/tolerância para aceitar. |
| Frio e memória | Série A/B independente abaixo. RSS/PSS em 51187939026 e 51216401740 ND: falha instrumental, nenhum pico válido para qualificação do produto. Cgroup piloto [51238679485](https://github.com/kozttah/ControlLab_Web/actions/runs/51238679485) em execução na data desta minuta; medirá carga do grupo isolado para adaptativa local 2D em cinco pares, incluindo startup/teardown e cache, não pico exclusivo RPC nem RSS/PSS nem memória WASM. Sem números até aceite independente; não substitui gate. |

## E. Diagnóstico adicional frio Rust A/Rust B (não Python/Rust)

[Relatório MAX06A](FASE_13_MAX06A_COLD_PAREADO.md), run 51195892177, builds A 9095d3e e B 2ed0022; 24 braços isolados, 10 pares Rust A/B com quatro controles Python A/B, cache SO não controlado. Condição de consistência A/B não é autorização Auto.

| Perfil | Solicitado/efetivo | Host / etapa | Treino mediana (IQR) | Fluxo frio mediana (IQR) | Memória | Auto |
|---|---|---|---:|---:|---|---|
| point-zero-gn-1 | R→R* A/B; P→P controles | G+L; 1.618 linhas/lotes terminais poupados por par | 1,323148 (0,012105) | 1,052384 (0,009232) | NE | não inferível |
| point-quadratic-gn-1 | R→R* A/B; P→P controles | G+L; 1.602 linhas/lotes terminais poupados por par | 1,279646 (0,062240) | 1,063055 (0,009927) | NE | não inferível |

Igualdade dos digests científicos Rust A/B após serialização; não comprova igualdade binária FP64 antes do round-trip. Controles Python invariantes, paridade Python/Rust numérica. Não agregar ao quente, nem transferir ao produto comum.

## F. Critério restante

Revalidar por perfil/árvore exata: paridade (pesos, vieses, gradientes, resíduos, valor, ações, custos, trajetória, chegada/permanência/admissibilidade), proveniência da operação principal **e** terminal aplicável, cinco pares aquecidos alternados, mediana estritamente >1,5× e consistência/IQR, recurso aceitável, frio separado, Worker correto, fallback/cancelamento, manifesto/activos/preview e evidência em dispositivos pertinentes. Roster literal e aceitação somente por revisão F9, conforme [proposta de trilha aditiva](FASE_13_RUST_MAX_DISPOSICAO_PROPOSTA.md), não norma vigente. Sem preencher recurso ND por hipótese, relaxar aceites anteriores ou marcar fase como concluída. Para série A/B e piloto cgroup, resultados são adicionais diagnósticos, não qualificação do Automático. Perfis sem prova continuam com seleção existente; nenhuma alteração de política, docs de produto, main/stable ou governança nesta minuta.
