# Parecer independente F9 — WP-P13-WG-RVA01-F6-R-ORACLE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Novo oráculo privado R2, Q01 seed0, referência do crítico final stock e dados/ordens imutáveis; contrato para F1/F7, sem RPC público. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Identidades original/derivada, crítico congelado, splits, IDs/máscara, teacher normalizado X/U/Q, parâmetros, ordem, loss, gradiente e clock; validação tipada e cancelamento. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Preregistro antes de resultado GPU, três larguras 1/62/64, FD, ReLU zero, kink construtivo raw/representado, tanh saturado, gradiente zero com momentos não nulos e entradas inválidas. | CONFORME |
| 4 | Confronto independente | Sim | Stock CPython efetivo instrumentado por passagem sem substituir matemática, F9 reconstrução independente de RNG, ordenação, forward, VJP e Adam em 48 passos, verificação adicional do oráculo nas três precisões; literal 14/14 no candidato. | CONFORME |
| 5 | Ownership e expected values | Sim | Apenas dois novos arquivos F6. V2 amplia cobertura prospectivamente, sem alterar algoritmo, referências tolerâncias antigas ou sementes; F9 não implementou rotina científica F6. | CONFORME |
| 6 | CPython/Pyodide | Sim no escopo CPU | CPython/NumPy2.3.5 e Node com Pyodide/NumPy2.0.2 reais, pacote PH03 pinado com overlay único da fonte avaliada; hashes históricos por runtime, não igualdade bitwise entre runtimes. Não é Worker WebGPU. | CONFORME |
| 7 | Versão e migração de schema | Sim | Auxiliar privado novo; nenhuma alteração de schemas, rotas, limites ou defaults públicos. | CONFORME |
| 8 | Evidências e resultados | Sim | Commit/tree e blobs exatos, literal RC0, logs, identidades e métricas independentes abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | R-only diagnóstico CPU de dois epochs, sem treino GPU, política qualificada, composição residente, desempenho físico, Automático ou produção. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Kink de representação explicitamente não paritário, bateria curta actor-only não prova política, falha inicial da captura pytest read-only documentada, nenhum gate antigo relaxado. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica; não implementadora F6.
- Commit SHA auditado: 0cdca9a09495c8dd4f7686638e4539753f697ab1
- Tree auditada: 3952f0f6854695cd6c16546c3c376c83fe97e6ac
- Base: 5ec3b4a3e777e3f6bd335cd8f25f67e9b26c4333 (planejamento RVA prospectivo).
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: oráculo CPU privado RVA01, estoque congelado Q01 seed0, treino R-only de dois epochs e referências independentes de mesmos snapshots. Não confere aceite a RVA02–07, treino nativo WebGPU/ator residente, qualidade de política do ator, desempenho físico, PH04, Auto ou produto.

## Identidade e testes literais

Revisão independente pelo conector GitHub da main no SHA declarado e comparação com a base: ahead1, behind0, somente dois arquivos novos (377+306 linhas), sem alteração de state, schemas, solver ou fixture anterior. Comparei blobs remotos com `git hash-object` local e SHA256; árvore pinada e verificada pelo Maestro na CAS. `stable` continua 42a0811792c3f160f73b42e14dbf6de52f88e591. Blob state 7e68fcde4dc1738d98b255f1bd0294e9f0694eae: RVA01 PENDING, dependência RVT05 ACCEPTED_BY_F9 com handoff e0c719af7d42d97f22bbd32f7dd9a71d212170ee, PH04 PENDING.
- `control_lab/optimization/optimal_control/webgpu_rva_reference.py`: Git blob178dbff52186294b25662a244b7f3f58176f054b, 16.014 B, SHA256 a9b7dee07c97c2a6a422dd3c8471783a57b186547f6608336fbac5bc59d05549.
- `tests/unit/f6/test_webgpu_rva_reference.py`: Git blob7b720816887007e0569ce1a2c4cd0dbc168daac8, 14.085 B, SHA256 11e25fe0eb179a65c637571055d8989d29078b4224ed01fe955a01e39410cde0.

Literal no espelho do candidato exato pelo Maestro (validada pela F9 por fonte, log e execução independente):
```sh
python scripts/project_governance.py && python -m pytest -q tests/unit/f6/test_webgpu_rva_reference.py
```
RC0, 14/14 em35.40 s; log SHA256 caf3a621e52699b47bcc085118f1d42ae10403a787c45e9c66ee1d555aba52c6. Governança405/454/33. F6 literal V2 14/14 em36.88s. F9 verificou governança literal de forma independente; invocação pytest com captura de saída falhou antes de testar por ambiente read-only (não há tempfile), não falha numérica; reexecutou exatamente o mesmo arquivo/testes, sem captura temporária/cache (`-s -p no:cacheprovider`) 14/14 em36.27s. BLAS/OMP single thread, sem skip, sem alteração de fonte de teste, tolerâncias, rede, ordem, epochs, amostragem ou trabalho. Nenhum resultado de ator GPU observado.

V1 fonte178dbff… teste d239d79dabac24db6b86de8cb8effe0a972f8bac SHAac9de246… produtor 8/8, auditoria F9 solicitou explicitamente os canários de quantização perto de kink/saturação que constavam no WP. V2 adicionou **somente testes** (6 casos novos, 14 total), antes de native/qualidade: x0=.5±2^-26 e .5 colapsam em .5 FP32, raw64 único caso positivo aciona ReLU e gradiente dL/db da primeira unidade ≈−1/3, representado64 e FP32 exatamente 0 no mesmo gradiente, diferença no passo Adam explicitamente preservada, não omitida nem usada para afirmar paridade. Tanh de logits ±40 satura exatamente ±1, custo R=4, todos gradientes zero; momentos/variâncias prévios não nulos e clock3 ficam inalterados. NaN/Inf e variância negativa recusadas. Essa correção de cobertura não equivale a flexibilizar ciência; os canários expõem a limitação real de representação. No native futuro, não excluir linhas naturais próximas ao kink de comparação numérica e, se necessário, desenvolver guarda seletiva prospectivamente.

## Confronto científico independente

F9 regenerou de forma independente a referência histórica Q01 seed0 em CPython, com stock `train_harmonic_vi` sem modificação, 40 atualizações e checkpoint `860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6` exatamente. Derivação R2 única, pretrain 2, peso R=1, B/C/D/E=0, refinamento 0; configuração original não mutada. Teacher original de produção fresco 1.536 origens, 1.534 admissíveis, 10.782 candidatos; prova de validação posterior 96/96/684 separada, nenhum novo treinamento do crítico. Rede [6,14,14,2] ReLU/tanh, 338 pesos/vieses. RNG original SeedSequence(0).spawn(2)[1] consumido na inicialização, seguido das duas permutações independentes originais, cada uma 23 lotes de64 e último62. R = média sobre todas linhas e saídas normalizadas, derivada 2e/(2B)×(1−y²), relu h>0, Adam0.001, .9/.999, ε1e−8, skip gradiente todo zero. F9 observou R2 completo passando chamadas de estoque sem substituição, nenhum gradiente total zero, 48 passos/clock48; ordem e amostras exatas; fórmula F9 de matriz/Adam independente bit-exata vs stock em todas as 48 saídas/perdas/gradientes/p/m/v (máximo absoluto0). Seis FD centrais coordenadas fixas, máximo erro8.526985367796058e−11. R loss por epoch 0.5711128417030003 e 0.48319847968140994, norma de gradiente ponderada 0.5476410424031312 e 0.45463699043466627. Diagnóstico stock **actor-only** (configuração derivada action_selection=actor, não enumeração), status completed_with_issues; **não** aceite de política/qualidade.

F9 conferiu também o oráculo do candidato contra fórmula vetorial independente com 1/62/64 linhas e snapshots não nulos de p/m/v/clock7: raw64/representado64/ordered32 comparados separadamente para y, loss, todas grad/p/m/v e pós-clock. Máximos absolutos raw64 y2.498e−16, loss1.110e−16, grad5.551e−17, p/v0, m2.776e−17; representado64 y1.943e−16, loss1.110e−16, grad2.776e−17, p/v0, m1.388e−17; ordered32 y1.192e−7, loss8.941e−8, grad4.470e−8, p/v0, m1.490e−8. TOL64 atol1e−10/rtol1e−8, TOL32 atol1e−5/rtol1e−4. Sem mutação de qualquer entrada (bytes exatos), skip de gradiente zero com −0 preservado inclusive bytes p/m/v e clock7, clocks booleano/float/−1/49 recusados. Comparação same-snapshot não exige final bitwise entre precisões nem usa resultados GPU como labels.

Prova CPU Pyodide Node em F6, reexecutada independentemente por F9 (script SHA256 ed05d5c7a675405fd940605fc74657a8dcac82062c47be6d222c9c8aa8744a8a, log produtor a6558e3afdedc41574f766063352e35e29cf1db3a0e7f55043bab234c0a53516; F9 observou 66.0222s, produtor66.4007s): pacote PH03 já aceito com overlay apenas do blob178dbff…, NumPy2.0.2 real, critic stock b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210, 1.534 ativos/10.782 candidatos; 48 clocks/23×64+62 em cada epoch, refit stock contra oráculo ordenado64 erro abs5.551115e−17. Identidades teacher32 353efcf17c447a5b2f95f902e83e2065b6a4f195848fccd025b3c4fd03196344, ordem c8944dcb72ce5558b7f1c32c749f24000d9ead0adcd0bd2951714b5a6e0588ff, initial64 991d253d6b084d28e14b0f2e3f17572d5f56d22ce15af1b20dc07d11b34ee5f4, initial32 f730369b47092aa89976dac744c4055f65e7bff281f3071796e16b916ae7c681; final ordenado64 a68fa5a583abbb54d8ea58cf035791b680d0ad7206ac7c361dd4aa1d118020e4 e ordered32 d6a7ddb37a2894f4dbbdf2a9cdfd347416b909bde431aa3a35705fe324a50dcc. Stock teacher original raw64 diverge de CPython por runtime mas hashes históricos conferem e teacher32/ordens coincidem; não requerer bitwise de treinamento entre runtimes. A CPU de referência usa dados próprios; no gate native usar mesmo snapshot/teacher stock por runtime, sem substituir output observado por esperado.

## Disposição

Aceite RVA01 restrito ao oráculo CPU privado de referência R2. RVA02 precisa validar contrato privado, identidade de mesmo runtime, bytes/ordem/readbacks, cap, concorrência, cancelamento e cleanup; RVA04 real Worker exige testemunho independente de execução nativa de forward/VJP/redução/Adam, audit e lean sem feedback CPU, todos 48 passos e falhas reais, fonte/manifesto pinados antes de execução. RVA03 formal só após RVA04 mesmo candidato; composição crítica→ator exige RVA05/06 separados, e qualidade do ator R80 (pré-fixada, sem retune) RVA07 com pilotos antes de holdouts e diagnóstico actor-only, não enumeração. R2 curto permanece sem qualidade, resto das perdas B/C/D/E ainda fora do escopo. PH04 pendente (piloto físico hospedado não qualificado), todos históricos mantidos. Nenhum Auto, produção, UI, EPI/MEPI, stable, GPI generalizado ou alegação física.
