# Handoff independente F9 — WP-P13-WG-RVB04-F9-SCORE-NATIVE

## 1. Identidades e pré-registro

Candidato publicado PENDING `324dfbf2337707401c4a591d8406bbcc9163d0d4`, árvore `95e48ba7a3aef8669df12d833db2b6873e9f887e`, base RVB03 aceita `bad8986a29923bba1c1cbdfb70c194978ff86635`. Os onze blobs remotos foram conferidos e a árvore reconstruída de forma independente. O manifesto exato de 252 paths SHA256 `7e88c424b42a2db34cb5234c04ea959b400c285000aa22e4ece7d929c49a0e0d`, fixture wire SHA256 `6584e40f0364da79c24cd209d91617b7469b52718cb594267205cb3e9f75fdb5`. Reversão de sete deltas autorizados aos objetos Git da base RVB02 e aos manifestos históricos. Sem alteração de fonte de produto.

O pré-registro `docs/audits/FASE_13_WEBGPU_RVB_SCORE_PRE_REGISTRO.md` foi congelado antes da única execução. Roster fixo de oito células, 74 linhas incluindo recusa prevista, dois negativos shader separados. Sem retuning, seleção posterior ou retry. Nenhum dado proveniente de dispositivo do coordenador.

## 2. Checklist do Apêndice E

| Item | Critério | Aplicabilidade | Evidência independente F9 | Disposição |
|---:|---|---|---|---|
| 1 | API e contrato | Sim | Componente score de ação arbitrária isolado, Score24/guard100; bytes reais de entrada/saída confrontados com oráculo F6. | CONFORME |
| 2 | Diagnóstico/proveniência | Sim | Commit/tree/manifest/fixture/bundles exatos, observer de protótipos WebGPU nativos, bytes de entrada e output mapeados hash-linked; Chromium software dedicado. | CONFORME |
| 3 | Testes analíticos/estruturais | Sim | 8/8 offline, 66 derivadas centrais físicas, pares raw64/represented64/ordered32; origem/endpoint/inadmissível/guards conforme. | CONFORME |
| 4 | Confronto independente | Sim | 68 linhas válidas, 5 físicas inválidas, 1 recusa prevista, 4 máscaras FP32 recuperadas, zero exato; tolerâncias numéricas respeitadas, sem substituição CPU. | CONFORME |
| 5 | Ownership/independência | Sim | Onze caminhos de teste/workflow/pré-registro F9 permitidos, nenhuma alteração produtor; manifesto anterior preservado com reversão estrita. | CONFORME |
| 6 | Worker/build | Sim escopo componente | Literal completo do WP executado no job imutável; WebGPU API em Dedicated Worker SwiftShader real software; sem Pyodide nem treinamento nesta fase. | CONFORME |
| 7 | Schema/migração | Não | Nenhuma mudança em DTO público, seleção de motor, produto ou migração. | N/A |
| 8 | Logs e resultados | Sim | Run52317788381/job161804452358 success; ZIP/receipt verificados independentemente, 8 devices/8 pipelines, chronology, upload/map e cleanup. | CONFORME |
| 9 | Experimental | Sim | Software-only, sem hardware, desempenho, qualidade de política, produção ou Automático; nenhuma medição física. | CONFORME |
| 10 | Limitações/falhas | Sim | Cap−1, buffer alias, contagem, readback malformado/truncado/NaN, cancel/loss/close e dois inputs GPU inválidos recusados; guard incerto explicitamente ND da linha esperada. Próximas fases exigem gate de treino integrado. | CONFORME |

## 3. Resultado native score-only

O GitHub Actions workflow manual `wg-rvb-score-native.yml`, [run 52317788381](https://github.com/kozttah/ControlLab_Web/actions/runs/52317788381), job 161804452358, executou sucesso na única tentativa. O artefato 18057744601, `wg-rvb-score-native-52317788381-1`, ZIP 4.279 B, SHA256 `5f8d21b4b2f73cb3e74138d00808de4c3105cb199c125dc9dc9118cc30cd7add`, coincide com o digest remoto. ZIP contém somente `receipt.json` (15.157B SHA256 `d165aae7771b9c8649288316ddc6008aeb9ddb6ddc119171ea07e0d7e46f8b7c`) e `status.json` (97B SHA256 `65848e16755d09d7d01aa06ea1caedbc167293d899b2adfd1ac540429b79f04e`). Status completo, sucesso true, hardware/qualified/training false. A F9 baixou e verificou o ZIP e reexecutou `check_receipt.py` congelado em fresh detached checkout exato, incluindo gate source environment=True. Passou. Não são dados do celular.

| Célula | n | válido | inválido físico | endpoint terminal | origem terminal | guard resolvido | recusa incerta |
|---|---:|---:|---:|---:|---:|---:|---:|
| Q01 | 64 | 59 | 5 | 9 | 2 | 0 | 0 |
| Assimétrica | 4 | 4 | 0 | 0 | 0 | 0 | 0 |
| h±, k± | 4 | 4 | 0 | 0 | 0 | 4 | 0 |
| zero exato | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| h=2^-31 | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Total | 74 | 68 | 5 | 9 | 2 | 5 | 1 |

Resultados de erro absoluto máximo (agregados de arrays reais mapeados e comparados no CI antes da sanitização), não apenas diferenças de contadores:

| Referência | score q | endpoint y | gradiente físico dx/du |
|---|---:|---:|---:|
| raw64 | 2,523e−7 | 4,303e−7 | 4,182e−7 |
| represented64 | 2,584e−7 | 4,340e−7 | 4,186e−7 |
| ordered32 (fora de guard) | 2,385e−7 | 4,173e−7 | 4,024e−7 |

FP32 condicional máximo 4,024e−7 com máscaras definidas independentemente em raw64. Os quatro canários de sinal tiveram máscara comum FP32 divergente e recuperação DS correta; o quinto guard zero exato não teve divergência. Erro DS observado 0 nestes cinco canários, sem generalização para outras dinâmicas. Exata concordância dos ramos válidos, terminais, inválidos e máscaras usadas; a incerteza do sexto guard recusou tipadamente `numerically_uncertain`, não forneceu gradiente utilizável e não foi contabilizada como sucesso numérico. FD em 66 componentes físicos regulares (60 Q01/6 assimétrica), erro máximo 1,125e−10 na referência, sem alegar FD em kink/contorno. Duas instâncias de sentinela shader de entrada malformada (n NaN e x NaN) conferidas por bytes nativos exatos; não contadas no roster acima.

O observer independente vincula os 8 devices software, 8 modules/compile_info/pipelines, 8 dispatches, 8 maps, 16 cópias, 8 submits, 24 uploads, 19.576B upload e 36.704B copy/map (excluídos negativos). Os dois negativos somam 2 dispatches/submits/maps, 4 cópias, 2 uploads de 72B, copy/map992B; sem novas alocações. Todos 48 buffers destruídos, 8 devices destruídos e zero erros nativos. Cap, alias, contagem, NaN/truncado/guard inválido, cancelamento, device loss e close conforme; sem fallback CPU. Apenas os pequenos agregados/hash e status sanitizados foram expostos no artefato. Não há medidas de tempo, qualidade multi-época ou desempenho em hardware.

## 4. Literal de aceite

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/performance/webgpu_rvb_score_native/test_gate.py && npm --prefix web run typecheck && npm --prefix web run build && RVB_SCORE_RECEIPT=/tmp/wg-rvb-score-native.json timeout 1800s python tests/performance/webgpu_rvb_score_native/browser_gate.py && RVB_SCORE_RECEIPT=/tmp/wg-rvb-score-native.json timeout 120s python tests/performance/webgpu_rvb_score_native/check_receipt.py
```

O CI executou o literal exato em passos sequenciais fail-stop, depois de conferir dependências, source tree, 252 hashes e workflow; sucesso do job com receipt independente obrigatório. Pré-flight F9 local, sem GPU: governance473/427/33; formato499 estritos/1.982 blocos legados; pytest8/8; Ruff, syntax JS e TSC sem erro; 24/24 hashes do staging CPU confrontados com JS, quatro bundles exact. O aceite não depende do estado global do CI A-G e não é autorização de release.

## 5. Parecer F9

- Revisor independente: F9 (integração e QA).
- Commit SHA auditado: `324dfbf2337707401c4a591d8406bbcc9163d0d4`.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_arbitrary_action_harmonic_score_vjp_actual_software_worker_component_only_no_training_hardware_speed_quality`.

O aceite autoriza a próxima implementação RVB05 do ator residente de perdas B/R+B; não aceita automaticamente sua composição ou treino. C/D/E, GPI, EPI/MEPI, produto público, Automático e stable permanecem fora do escopo.
