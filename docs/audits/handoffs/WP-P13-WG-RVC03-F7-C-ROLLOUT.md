# Handoff produtor F7 — WP-P13-WG-RVC03-F7-C-ROLLOUT

Base remota exata `7a02515481d391293e92ee9123558dc660746ec5`, árvore `7bfa8c96be50b7a9949bab119f6bf97e999c2035`, detached. Dependências RVC01 e RVC02 aceitas. Somente três adições permitidas; nenhuma alteração histórica, integração pública, UI, Auto, stable, EPI/MEPI, GPI, D/E, produto, treinamento, dados móveis, gate GPU nativo ou benchmark.

## Implementação e contrato

`web/worker/optimal_webgpu_actor_c_rollout.ts` exporta layout, reserva de bindings, geração de dois shaders, factory de componente e validador diagnóstico estrutural offline. O shader lê exclusivamente estados de origem (seis primeiras colunas do teacher compacto stride9), permutação original, snapshot corrente do ator e metade alta do buffer físico existente. Não vincula pesos do crítico, não lê ações/escores do teacher, não substitui a amostragem por score/VJP, não altera p/m/v ou clock. Deriva por âncoras únicas e contagem de nós as expressões da física e do ator da fonte aceita, com normalização física em cada estado e transformação da ação assimétrica, evitando duplicar grafo ou rede. Apenas uma adaptação forward-only mantém o flag de invalidade e substitui nós não finitos por zero, como oráculo F6, para calcular as margens dos estágios físicos mascarados; invalidade continua sticky. O sucessor retornado no hold inválido é a própria origem, que é incluída mas nunca propagada para outra visita. O alvo inicial não é incluído; o alvo no endpoint para o caminho. H16 preservado; nenhum gradiente de trajetória.

Dois passes residentes, em ordem:
1. `actor_c_rollout` (1 WG64): cada lane percorre uma origem, limpa todas as 16 células (inclusive tail), visita em ordem de tempo com o mesmo ator, produz slots fixos.
2. `actor_c_scan` (1 WG1): confere controle por origem e calcula denominador total residente. Limpa os quatro words globais a cada minibatch. Nvis=0 é resultado válido do rollout; C é indefinido e RVC04/06 devem recusar antes do Adam, sem imputação. Nenhum chunk, score ou passo de otimização executado aqui.

### ABI

Bindings completos e alinhamento 4 B, sem offset variável: 0 origens (36 A), 1 permutação (4 A), 2 network (12 P=4056), 3 física (8*(K+46)), 4 progresso (224), 5 rollout (86016), 6 rolloutControl (272), A=1534/1535 ou canário isolado 1..64. A fábrica não cria buffer, não transfere, não mapeia, não submete, não copia e não destrói recursos emprestados. Scan vincula somente 4 e 6. Admite K 1..256 para componentes isolados e K90 na composição Q01. O progresso usa pr[0] rows, pr[1] consumed, pr[4] erro sticky, pr[5] batches, pr[38] modo3/4. Controle, actor e física são do chamador, que valida identidade, cap total, seed, checkpoint e ordem antes de uso. Nenhuma capability histórica foi ampliada.

Slot = (j*16+t)*21 words. Layout x[0..5], sucessor[6..11], u físico[12..13], origin local j[14], step t[15], stop[16], flags[17], domain margin[18], target margin[19], actor kink margin[20]. Stops: 0 continua, 1 alvo origem (apenas control, 0 visitas), 2 inválido, 3 terminal, 4 horizonte16. Flags 1 válido, 2 terminal (bits, terminal válido=3), inválido=0. Slot sem visita: palavras zero. `ctl[j]=count|(stop<<8)`, j>=n zero, ctl[64] total, [65..67] zero para o posterior termo C. Sem compactação adicional: rank futuro encontra origin/step pelos controles. O módulo exige no máximo 7 storage bindings, duas pipelines, 2 dispatches/minibatch, nenhuma alocação adicional; 86.288 B de rollout/controle já no inventário F1 e demais bindings emprestados. Cap local verifica bytes dos bindings; cap integral de 96 MiB e margem modelada 256.488 B permanecem responsabilidade do contrato F1/compositor (não medição de heap). Nenhuma promessa de cap de memória nativa além deste inventário.

A factory limita compilação, sinal/lease, device loss e close; encerra referências a pipelines sem destruir recursos do chamador; erro sticky impede uso do resultado. Validador diagnóstico somente sobre bytes fornecidos externamente: testa IDs, ordem, stops, flags, continuidade bitwise, sentinel, margens finitas/não negativas, total, zeros de padding/cauda. Não calcula expected de física, nem participa do treino. F9 deve comparar raw64, represented64 e ordered32 independentes, inclusive os ramos reais: esta etapa não certifica FP32 contra FP64 perto de fronteiras ou no hardware. A guarda seletiva de score pertence RVC04, não à decisão de visitação.

## Evidências do produtor

Comando literal: `python scripts/project_governance.py && node --test tests/unit/f7/*webgpu*test.ts && npm --prefix web run typecheck && npm --prefix web run build`.

- PASS, exit0. Governança 479/432/33; Node195/195 (6 novos +189 regressões), TypeScript PASS, build completo (wheel Python, Rust WASM, bundles, manifesto 49 ativos verificado duas vezes).
- Node24.24.0, Python3.12.16. Ambiente inicialmente sem Rust, cache default readonly e módulo build ausente; uso de cache local somente com SHA256 exato dos 11 ativos lockados, venv pré-existente e instalação oficial Rust1.100.1/wasm32, rustup-init checksum verificado em diretório temporário. Sem modificar source, lock, scripts ou critérios.
- Testes novos: extração da fonte/ordem das expressões/branches sem score, inventário e bindings exatos, mocks sem alocação/transferência, cap−1/alias/limites, timeout/cancel/loss/lease/close, layouts mistos de stop, n1/62/63/64, zero e 1024 visitas, mutações de flags/IDs/contagem/sentinel/NaN/padding. Registros sintéticos são fixtures estruturais manuais, não esperados numéricos do shader.
- Código SHA256 `62b6249d26dbc188a50b613c389ab87d7a0c4080e08937129e2f50bc62962d35`, blob `c7fd3868cedf8af2ca19859c8ff031662fae9453`.
- Teste SHA256 `8a0cdf71228bea6e7afabc99d6326b93965d26cc93b343652d87ef08358d9d30`, blob `6a01faf566cccce98eee433481f1b0dc23394c3f`.
- Log literal SHA256 `3727ea24bb10efbbaa8cb8607df3a6dc3e47741016c50784579c184b29eccc23`; manifesto build local `e1bf9bb78b958b9518cf6d7e111ac5333b63705393e630c524d5d6bbbee40cac`, WASM `ec2914498bd64a9754c388ac2ccd409863dcd4b0fbd3327654667676351cc5d8`. Build não é publicação nem prova GPU.

## Critérios de entrega — Apêndice E (somente produtor)

1. API componente, ABI F1 e referências F6, handoff consumidores RVC04/RVC06 e F9.
2. Status, layout, proveniência de buffers emprestados, erro/stop/cap e cancelamento definidos.
3. Testes estruturais em casos de ordem, branches, tail e limites; sem otimização de performance.
4. Oráculo F6 independente aceito; confronto nativo F9 RVC05 ainda não executado.
5. Apenas módulo F7, teste F7 e este handoff permitidos, nenhum path histórico modificado.
6. Node/TS/build offline; não afirma execução Pyodide/WebGPU real.
7. Sem schema público ou migração.
8. Literal completo e hashes acima; sem benchmark.
9. Privado/experimental explícito, sem Auto.
10. Falha fechada para limites, shapes, lease, perda device e pacote inválido; zero visitas recusa no termo C; limites reais/nativos, precisão e composição dependem das próximas etapas prospectivas.

Solicita revisão independente F9; não declara aceite, hardware, qualidade, velocidade ou contribuição de C integrada.


## Parecer independente F9

Base detached independente `7a02515481d391293e92ee9123558dc660746ec5`, árvore `7bfa8c96be50b7a9949bab119f6bf97e999c2035`. O patch F7 exato SHA256 `8471460f4fc7670ad48d834d963f81ea38ad45272d7d4e9f65ae96f33a6700f7` foi aplicado em checkout limpo. Código blob `c7fd3868cedf8af2ca19859c8ff031662fae9453`, SHA256 `62b6249d26dbc188a50b613c389ab87d7a0c4080e08937129e2f50bc62962d35`; teste blob `6a01faf566cccce98eee433481f1b0dc23394c3f`, SHA256 `8a0cdf71228bea6e7afabc99d6326b93965d26cc93b343652d87ef08358d9d30`; handoff produtor blob `9256a385cd68290bab7682471279cb3fdc5f2991`, SHA256 `309de6756154c5de096f0b2c1916fa8bf8fd4771210e6fe099021ae7538aab78`. Nenhuma modificação de código/teste pela F9. Conteúdo produtor preservado, renomeada somente a seção de critérios para checklist F9 único. Todas as 273 fontes A5 conferidas por SHA256 e coincidentes.

Literal independente completo: `python scripts/project_governance.py && node --test tests/unit/f7/*webgpu*test.ts && npm --prefix web run typecheck && npm --prefix web run build`, exit0; governança 479/432/33, 195 testes Node (6 novos), TypeScript, wheel, Rust/WASM oficial 1.100.1 e bundles; 49 ativos locais verificados duas vezes. Node e build são offline/estruturais, não execução GPU. Ausência de alterações em tracked paths do HEAD; somente três adições autorizadas e artefatos temporários de build não incluídos.

Revisão semântica F6 contra código gerador WGSL: o compact handoff Q01 copia bits dos estados físicos, com normalização identidade exigida na fonte; a normalização a cada visita e ação física assimétrica derivam da geometria e da rede stock. O módulo não lê a coluna de ação/score do teacher nem liga crítico. A máscara sticky exclui estados inválidos de fluxo subsequente (avalia a origem e zera nós não finitos para manter margem conforme F6); o RK4 mantém ordem, coeficientes e verificação em origem, quatro estágios e endpoint; alvo no início excluído e endpoint terminal encerra. Hold inválido inclui a origem uma vez, sucessor sentinela exatamente igual, sem propagação. Margens usam mínimos normalizados e tratamento explícito de não finitos. A equivalência numérica real FP32 e ramos próximos de fronteira permanecem para o RVC05; a inspeção não substitui a prova nativa.

ABI F1: 64 origens ×16 visitas ×21 words=86016 B +68 words controle=272 B; total novo residente 86288 B já modelado. IDs/tempo origin-major, stop/flags e denominador real in situ; tail62/63 e padding íntegros, 0 visita é rollout válido e exige recusa do termo C antes de Adam. Dois passes, máximo sete bindings, nenhuma alocação de buffers, upload, readback, submit, CPU sampler ou gradiente de trajetória neste componente. Lease e validação dos buffers emprestados, limite local antes de criação, erro sticky, timeout/cancel/loss e fechamento sem destruir recurso emprestado. O cap integral 96 MiB, vida útil de handles, spool, falhas durante execução, zero readbacks efetivos e retenção de checkpoint devem ser observados no compositor e gate, não inferidos dos mocks. Não há dado móvel.

## Checklist F9 — Apêndice E

| Item | Evidência independente | Parecer |
|---:|---|---|
| 1 | API privada e ABI F1/F6, handoff para RVC04/RVC06 e F9. | Conforme |
| 2 | Layout fixo, origem, flags, contagem, stops, máscara, limite e lease documentados. | Conforme |
| 3 | RK4/MLP stock derivados; ordem temporal e sentinel inválido; testes estruturais branch e tail. | Conforme |
| 4 | F9 reexecutou literal e comparou a semântica com oráculo F6 aceito; comparação nativa é gate futuro. | Conforme ao escopo |
| 5 | Somente três adições permitidas, 273/273 pins históricos idênticos. | Conforme |
| 6 | Node, TypeScript e build completos; sem execução WGSL nativa. | Conforme ao escopo |
| 7 | Sem schema público nem migração. | N/A |
| 8 | Governança, 195/195 Node, typecheck e build/49 ativos, exit0. | Conforme |
| 9 | 86288 B no inventário modelado e dois passes sem alocação/transferência adicional; não afirma ganho físico. | Conforme ao escopo |
| 10 | Cap−1, alias, tamanho, limites, cancelamento, perda, sticky, padding e bytes inválidos recusados nos testes mock; gate nativo obrigatório. | Conforme ao escopo |

## Resultado e escopo

- Revisor independente: F9.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_q01_C_RBC_detached_forward_rollout_fixed_H16_ABI_structural_only_no_native_hardware_speed_quality`.

Identidade auditada: base e blobs acima; Maestro publica candidato PENDING, confirma SHA remoto e usa seu assessed_commit na transição com orçamento uma vez. RVC04 termo C, RVC05 gate nativo, RVC06 compositor e RVC07 validação curta permanecem PENDING. Sem alteração de matemática histórica, UI, produto, Auto, EPI/MEPI, GPI, stable, D/E, qualidade longa, benchmark ou execução nativa. Nenhum resultado físico ou móvel publicado.
