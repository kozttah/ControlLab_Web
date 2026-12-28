# Parecer independente F9 — WP-P13-WG-RVA07-F9-R-QUALITY

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | A/B/C aceitos, seis seeds, perfil R80 privado, composição mesmo device. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | A1 ND preservado; A2 fonte, tree, manifesto, receipt e regressão histórica verificados. | CONFORME |
| 3 | Testes prévios | Sim | Pré-voo exato 211 hashes, 7 offline, regressões e build; worker real aprovado. | CONFORME |
| 4 | Confronto independente | Sim | 480 epochs auditadas, 11520 batches, mesmos snapshots FP64/representado/FP32. | CONFORME |
| 5 | Ownership e expected values | Sim | Apenas carrier pin/observador A2 corrigidos; mesmos critérios, order, seeds, sem retune. | CONFORME |
| 6 | Worker/browser | Sim | Software Worker real com 12 braços positivos, três negativos, transferência native. | CONFORME |
| 7 | Schema e migração | Sim | A3 e ancestrais reconstruídos, replay R2 original, no teacher H2D, staging/cleanup corretos. | CONFORME |
| 8 | Evidências e resultados | Sim | Recibo auditado independentemente, 36/36 trajetórias do ator ambos motores, zero reprova36/36. | CONFORME |
| 9 | Classificação experimental | Sim | Scientific/engineering software only, Q01 R-only; hardware/Auto ND. | CONFORME |
| 10 | Limitações e falhas | Sim | A1 ND preservado; trajetórias não bitwise; precisão física/tempo não qualificados. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: e82abe3c5616e2c68c4a08c599611e12a19dea05
- Tree auditada: ed031f7db0e9cfb8c506214fe09ba2a02e276180
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: qualidade fechada do ator MLP residente R=1, 80 pretrain/0 refinamento, 40 updates crítico, Q01 original seis seeds, software Worker real, engenharia de residência, paridade nos envelopes definidos. Não claim aceleração física, memory RSS, produto, Auto, PH04, EPI/MEPI, B/C/D/E, stable, 12D/20D ou universalidade.

## Identidade, cadeia e evidência

Gate A2 único autorizado após A1 ND e diagnóstico estático da incompatibilidade do hash esbuild (somente 4 comentários de caminho, fonte e matemática iguais). Candidato corrigido com pin checkout regular b1094045b02c2f2f4c3defbb3ce7fd8aa53a8e555bacd224ed78dcfffaee1847, manifesto 211 paths SHA256 47bc722233866ba93b8025308a2f900b3357957f367cf5c0e2c743029785480b. A1 e respectivos manifestos no commit original e dois relatórios históricos preservados. Cinco dependências A/B/C e RVA05/06 já aceitos, estado inalterado durante fonte pin. Quatro blobs A2 conferidos remotamente: SEAM 0d1fdaf1872b53df0305aa320206085de0ebd02f, manifesto 7ef772893b9d88623a4e327fba766898563b482e, browser 2842d7104942b2e5b1cb5f9b3f00925fb85126e9, test e2ca231d68a69975f3b309c1b875055457287196. Workflow e pré-registro originais, sem alterar thresholds, workload, timeouts ou produto.

GitHub Actions run52184477709/job161369423407 terminal success, step5 e upload success. Artefato18008735681 wg-rva-actor-quality-52184477709-1, head main/e82abe3c, ZIP170317B SHA256 3aedbbb4fa91cc81af1c6d1a26be198a3dc9c044bac4480be51ec7f64ca1eee1; download F9 independente digest igual. Dois arquivos somente: receipt.json 514207B SHA256 7fb5a23e5c363008e3f9c1d59cc81d084368ea0b5698a5f3572e068e93ae102b; status.json 78B SHA256 fd8834224f4b8c3b7b465d784f54716b6186e72a909e64009cfc257ad43178d1, complete/success true, hardware/qualified false. Commit/tree/manifest, oito inversões A3, treze ancestrais exatos; F9 reexecutou offline source_gate.verify(environment=False) e quality_check.validate(r,v) no candidato congelado, accepted. Recomputou agregados e comparação por trajetória independente do código de classificação. Nenhum raw array divulgado ou novo treino/rollout executado por F9.

Literal:

```sh
python scripts/project_governance.py && npm --prefix web run typecheck && npm --prefix web run build && RVA_QUALITY_RECEIPT=/tmp/wg-rva-quality-receipt.json timeout 6600s python tests/performance/webgpu_rva_actor_quality/browser_gate.py && RVA_QUALITY_RECEIPT=/tmp/wg-rva-quality-receipt.json timeout 1200s python tests/performance/webgpu_rva_actor_quality/quality_check.py
```

Preflight de fonte/inversões, build, governança, formatação, lint, sete fixtures estáticas incluindo recompilação esbuild, regressões F1/F6/F7 e literal fail-stop passam no gate real; F9 prévio independentemente 211 hashes e 7/7. A2 não reexecutou A1, é novo candidato autorizado. Não afirmar CI global verde ou desempenho temporal.

## Regressão histórica e transações negativas

Recibo granular: legacy_start, physical_and_ring, legacy_q01, complete_legacy, r2_lean, r2_audit, old_compare, complete; sem failure. R2 network SHA histórico exato 10c4ab0938b911378a6cab88da879a5c8b1ddb52f0b6cdf06af0e1cdf78f2080, legacy_sha c004d69b492b3ccf1f8c4d0d31c6e982881e8ad5ff1220c5afd0b00b2e79d557. Recusa software física, ring u2, Q01 u40 sem lease e R2 lean/audit nos mesmos guardas anteriores passaram. Negativos R80 reais seed0 antes de pilotos, todos cleanup true: bad_pre invalid_readback 0 epochs/clock0/retido0; cancel após epoch1 clock24/retido1; bad_post invalid_readback após epoch80 staged, clock1896/retido79. Sem diagnóstico de qualidade nessas políticas; fail-stop e atomicidade mantidos.

## Execução residente positiva e precisão

Seis seeds na ordem registrada 0,9,17,7,23,41; piloto accepted antes heldout. Doze braços lean/audit, training source u40 novo em cada, 480 atualizações crítico, 11.520 minibatches crítico, 49.512 dispatches fonte, 10.728 maps, 3432 chunks. Ator: 960 epochs, 23.040 batch attempts/updates reais, 0 skips; 11.520 attempts em 480 epochs auditados. 139.200 dispatches, 1.440 maps (480 lean +960 audit), 2.892 writes, 6.186.912 bytes upload ator, 220.711.680B copies (incl 215.458.560B auditoria, 5.253.120B checkpoints), 960 checkpoint reads. Teacher: 12 transfers GPU→GPU, zero upload; 80 maps/lean e160/audit, never per-batch map. Rechecked every seed lean/audit same teacher, witness, final network, 480 pairs of epoch pack hashes exact. Each of 480 audits retains only hashed readback identity. Modelada reserva 79.128.096–79.128.576 B lean e 84.513.696–84.515.904 B audit, below96MiB, não medição física. Todos cleanup true.

Same-snapshot independent numeric max abs (sobre todos seis audit) raw64 gradient 1.1377503e-7, action 5.3500181e-7, p 5.9619203e-8, m 2.1607240e-8, v 2.7005755e-10, batch loss 1.8729194e-7; represented64 gradient 1.1307351e-7; ordered32 gradient 8.1956387e-8. No sign mask disagreements em qualquer dos três comparadores em seis seeds. Same-GPU-label FP64 replay max parameter drift 5.685228e-4 ao longo das80 epochs, diagnóstico separado da referência primária; sem extrapolar para trajetória bitwise. Referência stock CPU fresh independente, próprio professor, canonical critic hash exato nos seis perfis, 81 teacher records cada, max64 difference0.0 no runner. Sem trocar labels da GPU pela CPU. Loss epoch1→80: seed0 .569986→.109087;9 .568310→.106554;17 .547506→.122235;7 .580408→.097245;23 .577027→.096635;41 .618013→.096112. Esses losses são regressão R, não custos de malha fechada.

## Qualidade primária actor-only (nunca enumeração)

| Seed | Starts | CPU FP64 chega/permanece | GPU actor chega/permanece | Mediana custo CPU/GPU | Máximo CPU/GPU |
|---:|---:|---:|---:|---:|---:|
| 0 | 4 | 4/4 | 4/4 | .63/.63 | .72/.72 |
| 9 | 4 | 4/4 | 4/4 | .63/.63 | .72/.72 |
| 17 | 4 | 4/4 | 4/4 | .54/.54 | .72/.72 |
| 7 | 8 | 8/8 | 8/8 | .63/.63 | .90/.90 |
| 23 | 8 | 8/8 | 8/8 | .72/.72 | 1.08/1.08 |
| 41 | 8 | 8/8 | 8/8 | .72/.72 | .90/.90 |

Todos elegíveis, disjoint true, zero baseline domain_exit 36/36 e chegada0/36. CPU e GPU todas36/36 finitas, completas, reached, stayed, janela completa, admissíveis, no exits/outside. Custos e arrival times exatamente iguais nos36 pares, mesmo seed e start; **hashes das trajetórias diferem nos36**, não afirmar soluções iguais bitwise. Agregado pilotos12/12 cada, med/max .63/.72 ambos; heldouts24/24 cada (12 heldout starts efetivos), med/max .72/1.08 ambos. Todos os critérios concretos previamente definidos, não seleção pós-observação.

## Disposição

Aceito exclusivamente RVA07 quality software R-only Q01 seis seeds, com engenharia de residência e equivalência de qualidade conforme critérios prereg. A1 ND e A2 evidencia exata preservadas. Resultado demonstra sucesso experimental do ator residente, não aceleração física sobre CPU/Rust, não liberação pública, não Auto, não outro termo de perda nem generalização. Sem nova tentativa, sem alterações de thresholds/produto/stable; próximos perfis ou hardware dependem decisão e gates separados.
