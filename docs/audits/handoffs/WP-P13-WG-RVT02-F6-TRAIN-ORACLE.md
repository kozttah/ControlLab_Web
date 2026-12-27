# Parecer independente F9 — WP-P13-WG-RVT02-F6-TRAIN-ORACLE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Novo oráculo CPU privado, whitelist tipada de 12 DTOs, drivers estoque e seletivo distintos, replay e comparação no mesmo snapshot, referência de qualidade Q01. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Identidade raw/typed/IR, splits raw64/f32, física raw/represented/hi-lo/residual, init, snapshot, permutação, targets, clock e hashes; teacher/epoch produção observados sem substituir cálculo. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Corpus RVI01/Q01 congelado, pilotos antes de holdouts, verificação pré-numérica dos doze, amostragem seletiva A prospectiva, FD, ReLU em zero, negativas do roster e replay. | CONFORME |
| 4 | Confronto independente | Sim | Literal F9 35/35 em fonte exata, confronto CPU FP64/FP32 e produção real, identidade histórica Q01, comparador same-snapshot e replay sem substituir targets; agregação F9 do log bruto. | CONFORME |
| 5 | Ownership e expected values | Sim | Dois novos arquivos F6 somente; nenhuma alteração histórica, de matemática, fixtures, thresholds, state, produto ou documentação pelo produtor. | CONFORME |
| 6 | CPython/Pyodide | N/A Worker neste WP CPU | CPython/NumPy2.3.5 real. Sem inferência de Pyodide/WebGPU/Worker ou hardware. | N/A |
| 7 | Versão e migração de schema | Sim | Auxiliares privados, nenhum esquema/migração pública, Auto inalterado. | CONFORME |
| 8 | Evidências e resultados | Sim | Fonte e árvore exatas, 35/35 literal, seis u2 + seis Q01, métricas e checkpoints abaixo, regressões P01/RVI01/Q01. | CONFORME |
| 9 | Classificação experimental | Sim | Oráculo CPU, elegibilidade Q01 de referência, não treino GPU/ator, memória medida, performance física, Auto ou produto. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | V1 negativa antes de numerics, correção literal causal V2, u2 qualidade ND; A Q01 proprietário amostrado e natural signs zero vacuamente, não extrapolar. RVI04A/04 negativos intactos. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica; não implementadora F6.
- Commit SHA auditado: 27c88674c41d64d8be2b3ad59942877b8122ad9e
- Tree auditada: e57aea682ec7a32fd049f9c9109096132f2abfd5
- Base: d180dbc47c00b5ebf7245a7b816df01ddcb66cf5 (RVT01 formalmente aceito, 396/441).
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: RVT02 oráculo CPU independente e referências fixas de treino/qualidade de u2 e Q01 u40. Sem autorização de afirmar treino seletivo nativo, política WebGPU qualificada, desempenho físico, segurança global, produção, Auto, EPI/MEPI, stable ou ator.

## Identidade, literal e negativa preservada

O diff remoto independente pelo candidato explicitamente pinado confirma **somente** dois arquivos novos, 821+390 linhas, um commit sobre RVT01 aceito. Consultei blobs remotos via GitHub, comparei `git hash-object` e SHA256 local, state e handoff anterior; nenhuma edição remota por F9:
- `control_lab/optimization/optimal_control/webgpu_rvi_selective_train_reference.py`: Git blob188ec78e0e00758cc6b8cad61143391bec6f6a79; 33.041B SHA256 ded83015053c936fbb7f66153736299ef01dc15fa7aaf6e387d10db22325878b.
- `tests/unit/f6/test_webgpu_rvi_selective_train_reference.py`: Git blobd7a0e1bde0f21281dea94bf20537f66d35f1fed0; 16.396B SHA256 4573d1b1e05f1f6e6c603fc5c46a7fdfb95a8ea2051b39f1eeb46b7997500284.
- `PROJECT_STATE.json` blob b43e4baa3181a534b93b41b8bfc6979bfe160248, RVT01 handoff blob00244ff7c5cedbe28fd2445f9a69c1dd65bcf6fa, F1 source/test 187c4d176a380de7cde9735c2b1c0f96d73243bd/048060931abc5c75976845bef556ebbe75a499e9. RVT02 PENDING antes deste parecer. Árvore fornecida e verificada pelo Maestro na CAS, diff e blobs confirmados independentemente.

Literal exata executada em espelho local do candidato, sem mudar fonte/teste:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_rvi_selective_train_reference.py tests/unit/f6/test_webgpu_rvi_selective_precision.py tests/unit/f6/test_webgpu_rvi_reference.py tests/unit/f6/test_webgpu_rvi_quality_reference.py
```
**RC 0**, 35 passed in 600.37 s; wall 601.283 s; governança 396 accepted, 441 work_packages, 33 corrective_packages; Ruff 431 arquivos strict, 1.982 blocos legados/141 arquivos. Log integral independente 859.605 B, SHA256 823721300505b730d0910a0c19ce810d5bdb47205ef94631dc0b534ffacf0a99. CPython NumPy2.3.5, pytest9.2.0; OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 RUFF_NO_CACHE=true PYTEST_ADDOPTS='-p no:cacheprovider -s'. Sem skip/corte/retune; não benchmark. Execução do produtor V2 separada RC0 35/35, 615.04s, log859.558B SHA871fb4dc0245b3aae55d009fd04ccd9b657a38229e82b2b37e9dbb4258894ce3; F9 não usou seu resultado em substituição ao literal independente.

V1 produtor **negativa preservada** RC1, 1 failed33 passed 565.73s, log763.708B SHAfa88015720ae30f3ae3c8b6ca523003244bf7ecfe03120201696df3a41365c8c. Fonte SHA59c93fbea3e565d1edfd670a7888c09592adc70932fad20f7a6233c8365ea4de, teste SHA9c783fe05bb6e126dd32fba2f149a956d501d11c5a4314d7a63f18faaeb890c9. Q01 seed41 recusado **antes** de treino por literal SHA faltando '215'; canônico do fixture original e comprovação F1 independente = 3c18549e156af8407e57cd8db3ae80915b066a97a45de82b9eccee2152496974. Revisão diff V2 apenas texto do hash e teste pré-numérico de todos 12. Sem ajuste de tolerância, física, treinos, amostras, seeds ou escolha posterior ao resultado. F9 já havia reconstituído os 12 DTOs a partir dos fixtures aceitos, não de expected criados por F6 (ver parecer RVT01). Nova verificação pré-pin dos 12 raw/typed/physical/init e identidade bridge JSON número integral→int no Worker; todos mantêm typed exato e raw bridge distinto, -0 DTO recusado, sem alterar os arrays/tensores IEEE. Não alegar paridade matemática GPU com isso.

## Evidência numérica F9 (agregação do log independente)

u2: seis células RVI01 ring/VANT seeds0/9/17, 12 atualizações reais, clocks 48/26 por célula respectivamente, total222; total188.571 avaliações teacher; 30 fronteiras comparativas, 28.800 origens, 131/14.857 iniciais não-terminais guardadas, zero desacordos naturais e nenhuma ambiguidade observada. Máximos raw64 same-snapshot score1.2398294968e−7, endpoint3.7464687530e−7, grad5.0814273150e−8, rel95 2.8040852467e−7, regret máximo8.1750151870e−8 e p95 máximo6.3398147843e−10; represented64 score1.2515383918e−7, endpoint2.9308795724e−7, grad5.1761222503e−8, rel95 2.6111052015e−7, regret8.1750140102e−8/p95 5.0789150663e−10. F32 stock correspondente exatamente zero nesses erros para a referência A observada. Qualidade **ND** nas seis, ring zero trivial 24/24; VANT FP64 somente1/8,0/8,0/8; nenhum uso desse resultado como gate de qualidade elegível.

Q01: piloto0/9/17 **antes** de finais7/23/41, 40 updates/960 minibatches por célula, total240 updates e5.760 clocks **por braço** (produção FP64, CPU independente FP64 e F32), full teacher evaluations respectivamente469.422,470.658,470.781,469.887,469.926,470.658, total2.821.332 por braço. Todos seis hashes de produção preexistentes recuperados exatamente:

| seed | SHA256 checkpoint produção original recuperado |
|---|---|
| 0 | 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6 |
| 9 | b9d16f29d436c03e98fda29c2b1b5c59a52a4dd5be658c5c46dabc8458aae6eb |
|17 | 953723a91a6c840d841d3369984c1b45e4ac8b9e4f834e5229f581f6213b667b |
| 7 | 03befea8af8a14a23b88ed3900b60ad691189f60827b7605117da7a7b251c441 |
|23 | 556be8499d54e5be08287eb79ff0a0bda6725596dce05b02d4126784d64ffe59 |
|41 | 367255ab882f1d94ef963901417ee84eecbe0d6fcca4b3a81bd03f15fda1e5b8 |

Cada política aprendida em três braços CPU completou 36/36 trajetórias com chegada, permanência e admissibilidade (12 piloto e24 final), braço zero0/36, domain_exit; todas seis referências elegíveis, disjuntas e quality=accepted. Desvio parâmetros finais CPU independente vs produção, FP64 max6.66133814775e−16; FP32 max0.0036402194071; diferença de pesos não implica perda de desempenho de política nessa bateria. Não é prova de convergência global, igualdade bitwise de treino GPU ou continuidade de qualidade física.

Q01 modo A diagnóstico CPU amostrado prospectivo fronteiras 0,39 e final train, train+validation nos primeiros dois. 30 fronteiras/28.800 origens/202.638 candidatos,115/19.559 iniciais não-terminais guardadas, zero sinais naturais divergentes (vacuamente), nenhuma ambiguidade; erromax raw64 score1.3539965360e−7, endpoint1.1458046845e−7, grad9.6080357170e−8, rel95 2.7762946334e−7, regret4.4001361665e−8, p95 2.0150964231e−9; represented64 score1.3720827180e−7, endpoint1.0617763513e−7, grad9.1281650683e−8, rel95 2.6852317326e−7, regret4.3991809417e−8, p95 2.0296190284e−9. Não exclui perto do kink do regret final. All under historical limits. Esses resultados de diagnóstico CPU **não substituem** a checagem F9 de todas 81 fronteiras efetivamente observadas por célula u40, dados nativos, masks, regret, replay real e política de cada checkpoint final. Final val residual finito, diferente de zero, não usado como nova tolerância post hoc.

## Disposição

Aceite RVT02 restrito ao oráculo CPU de treino/qualidade. RVT03/RVT04 exigem agora candidato fonte exata e seis células u2 nativas, contadores reais, testemunhos de candidatos por linha, teacher e treino integrados, Adam/replay completo, retenção, proxy/registro/buffer cleanup, falhas tipadas e auditoria científica independente. RVT05 u40 somente depois deles formalmente aceitos, mesmo candidato, Q01 envelope privado separado, piloto e final distintos e critérios/timeout congelados antes de lançamento, nenhuma redução de trabalho. RVI04A/RVI04 PENDING e A1/A2 negativos preservados, A3 não utilizada. Aceites seletivos P03/P04 são teacher-only. Sem ator, promoção comercial/Auto, performance física, EPI/MEPI/stable/produto.
