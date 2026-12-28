# RVC05 — Pré-registro prospectivo A1: componentes C residentes

Base aceita RVC04 `18036cd70e56a5c0b586a77c688b2545c9f13d52`, árvore `760c675d7627a2d9afd7e262aa62976c8dc516a4`. Este documento não é aceite nem autorização de native. Somente os novos paths RVC05. F9 separa amostragem física destacada de score/VJP; nenhum otimizador, época, treinamento de crítico u40 ou rollout de qualidade. Nenhuma alteração nos produtos, rotas, Auto, EPI/MEPI, GPI, stable, D/E, hardware, performance ou dados móveis. O Maestro fixa candidato SHA/tree/manifest após revisão e aprovação explícita do coordenador, executa workflow uma única vez; sem rerun automático ou reconfiguração depois de observar resultado.

## Roster prospectivo imutável

Fixture exclusivamente sintética, histórico Q01 canônico de referência (critic congelado), nenhuma aprendizagem. Estados, ações, ordem reversa explícita e p/m/v fixos; critic e física raw/representada originais. H16, B64, 15 células independentes na ordem abaixo. Quantidades e stops por origem pré-calculados F6 raw64/represented64/ordered32; testemunhas detalhadas em PINS.json, geradas sem WebGPU. SHA fixture `9d3b198f51c363dbc58e690796382cec25eb6c5896c9bc0435d510389edfc064`. Não inferir expected a partir de dados nativos.

| Célula | Origens | Visitas | Caso |
|---|---:|---:|---|
| empty_C | 1 | 0 | alvo origem excluído; erro 256 |
| empty_RBC | 1 | 0 | modo RBC também recusa antes de otimização |
| mixed | 4 | 15 | heterogêneo: 1 origem alvo, 2 inválidos, 1 terminal |
| zero_moments | 1 | 1 | endpoint C zero gradiente, momentos anteriores .125/.25 e clock3 preservados |
| tail62 | 62 | 498 | cauda, mistura de último hold inválido/terminal/H16 |
| tail63 | 63 | 513 | cauda, mistura de stops |
| max1024 | 64 | 1024 | todas H16 |
| asymmetric_RBC | 8 | 75 | ação física assimétrica, dois canais FD suaves e stock R/B/C separados |
| asymmetric_flip_RBC | 8 | 75 | mesmos estados/pesos, scores invertidos; saída C inteira igual |
| guard_h_+1 | 1 | 16 | testemunha de sinal h |
| guard_h_-1 | 1 | 16 | testemunha de sinal h |
| guard_k_+1 | 1 | 16 | testemunha de sinal k |
| guard_k_-1 | 1 | 16 | testemunha de sinal k |
| guard_zero_+0 | 1 | 16 | kink exatamente zero |
| guard_uncertain_+0 | 1 | 16 | recusa DS sticky128, sem estado utilizável |

Total 2297 visitas previstas, 15 sessões/dispositivos dedicados (inclui três recusas planejadas). R/B/C individuais e ordem comparados em F6 e stock independente, incluindo C insensível ao gap de ambos os sinais e FD ambos canais em conjunto destacado, eps1e-6 atol1e-8 rtol1e-5. Não é execução GPU de R/B ou composição (RVC06 posterior). C usa mesma fotocópia resident, nunca consulta teacher labels. Sem Adam; p/m/v e contadores de clock imutáveis inclusive falhas. A previsão de visitação independente permanece mesmo no guard incerto (não usar seu gradiente).

## Auditoria matemática

Trajetórias independentes com mesmas p; raw64 a partir dos estados originais, represented64 promovendo física FP32, ordered32 usando operações ordenadas FP32. Compare quantidade, IDs, ordem, flags, stop e sentinel exatos; estado, ação, sucessor e margens com TOL32 atol1e-5 rtol1e-4. Oráculo local em visitas realmente observadas apenas para score/VJP detached, independente da prova de trajetória: valores, gradientes físicos, estado pós-hold, máscaras do ator e crítico, C reduzida, norm/denominador real. Stock vs F6 TOL64 atol1e-10 rtol1e-8, per-term. DS compara magnitudes hi+lo com física raw e x32/u32 promovidos, 1e-9; igualdade de sinais raw trajetória/represented64/híbrido/usado; conditional VJP FP32 usa máscaras independentes e reconstrói VJP paramétrico completo; ctl66 soma q FP32 em ordem bit-exata, divisor TOL32 conforme precisão aritmética WGSL. Invalid/terminal q e du, branch guard, padding canonizados. Sem afrouxar tolerância. ND em ambiente não elegível ou incerteza não prevista; primeiro desvio elegível = changes_requested. Nenhum retry.

## Execução e recursos

GitHub workflow dispatch manual somente main, SHA/tree/manifest explícitos, ancestry, estado PENDING e deps aceitas, source gate 273 A5 históricos intactos, reversões A4/A3/A2/A1/R80 em objetos Git; acrescenta arquivos RVC01..04 e locks/harness/protocolo. PINS.json inclui SHA fixture, 6 bundles/observer/worker, 9 WGSL por cada célula (135) gerados offline e confrontados antes de compilar. Chromium Playwright 151.0.7922.34, Dedicated Worker real localhost secure+isolated, SwiftShader software obrigatório, versões Python3.12.14, Node24.22.1, Rust1.100.1 e requirements lock histórico. Sem física/hardware claims. Cap do comando browser1800s, check120s, job65min; cada célula 110s (inclui abertura75s rollout e75s termo, timeout runtime separadamente30s, envelope absoluto110s). Falha nunca substituída por outra amostra.

17 buffers (16 F1 papéis + map independente), inventário exato por célula, modelo conservador 6×footprint+2MiB ≤96MiB; cap local B e T exato, cap−1 e alias recusados antes de compilação/alocação pelo componente. A factory não possui os buffers; o harness aloca uma vez. Observer das APIs reais fixa 9 módulos/info/pipelines e bind rosters, 2 passes rollout +82 C com 16 tiles, 6 uploads únicos antes dos passes, 8 D2D após todos passes, 1 submit, 1 mapa por célula para auditoria, nenhuma realimentação matemática, nenhum upload/readback entre as visitas ou tiles. Em recusas programadas todos os 84 passes são codificados mas o trabalho C posterior fica sticky no-op. Cleanup 17 buffers, 1 device por célula; status uncaptured errors=0. C audit buffer duas batches, 1661728 B, segunda metade e RB vazios canônicos; map observado inclui snapshot, scratch final scoreOut/guardMeta (+31744 B, testemunha status4/sentinel) e audit; 1.789.448 B por célula. Raw bytes sintéticos privados analisados um caso por vez, excluídos após comparação, nunca em artifact. Roster de faults: empty_C cap−1 rollout/term, aliases, cancel-open, readback tamanho e padding/flags inválidos, cancel-encode; empty_RBC device loss após mapa e antes de novo encode (lifecycle; interrupção durante submit é gate RVC07); mixed NaN em readback e closed-encode. Nenhum fault avança p/m/v ou clock; sem retry.

Artifact somente schema/escopo, identidade fonte, status, contadores e hashes, máximos escalares, reason enums fechados (labels.py); nada de resultados pessoais, identificadores adaptador, raw arrays ou logs. Limite 1MiB. Terminar no primeiro erro, relatório do estágio e label, sem executar restante automaticamente. Pré-registro científico fixa tolerâncias e fixture; revisão F7 do harness requerida antes do Maestro publicar candidato, revisão F9 de receipt após execução autorizada. O resultado futuro não qualifica hardware, desempenho, Auto, produto ou qualidade longa.
