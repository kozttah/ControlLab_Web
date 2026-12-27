# Parecer independente F9 — WP-P13-WG-RVA07B-F1-R80-SESSION

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Envelope privado separado R80, source u40 lease e epoch/order/packs staged. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Exatos seis perfis, histórico source progress/pins, identity/owner/token/generation, fail closed. | CONFORME |
| 3 | Testes analíticos prévios | Sim | 49 estruturais novos, 145 históricos, 80 epochs sintéticas em ambos row counts, não treino. | CONFORME |
| 4 | Confronto independente | Sim | F9 literal194/194, revisão código e inversão byte-exata, adversários e inventário. | CONFORME |
| 5 | Ownership e expected values | Sim | Quatro paths autorizados, somente factoring histórico aprovado, defaults R2 preservados. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim no escopo estrutural | CPython e teste histórico; fonte/metadata Node anterior R80A, não engine nativo. | CONFORME |
| 7 | Schema e migração | Sim | API versionada privada, 2MiB history, 96MiB cap, atomic final seal; R2 cap antigo. | CONFORME |
| 8 | Evidências e resultados | Sim | Source/tree/4 blobs, reverse hashes e literal abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Estrutura, não treino R80, hardware/performance/qualidade. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Native science gate F9 futuro, sem global mutex claim, no output/heldout. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 59b06b7a4b044473ce9f27d469c8253df3bdbd62
- Tree auditada: 6dd98c0bde81b244a2919d8679a84a5378eda032
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: contrato estrutural privado F1 de composição R80 u40/80, seis seeds, reservas e transações sintéticas; não attestation GPU, treino, qualidade de política, desempenho, Auto, PH04, EPI/MEPI, stable ou produto.

## Fonte exata, ownership e preservação

Plano prospectivo R80 aceito main70354c9c/tree959360fd, ADR1220db9a6ac75ee1123a931f01d77fa272a03ff1; A oráculo/metadata aceito. State462/417/33 inalterado durante source pin B. F9 conferiu quatro paths exatos no diff remoto:

| Arquivo | SHA256 | Git blob |
|---|---|---|
| control_lab/core/optimal_webgpu_rva_session.py | 2a0e584c75788e7357dedcb7f5d863be644cc5899bb192643b7a72ef6dda117c | 7783ce4597a0e2463611ff6c7ca6bdb1da703e96 |
| control_lab/core/optimal_webgpu_rva_compose_session.py | c2809cd341a8662c8523a3756898d94f20a7898a071728ad9c1d998323f7227e | fabf9767bc34619c1fa4ab5cc36151d33ede360e |
| control_lab/core/optimal_webgpu_rva_r80_session.py | dcc005f3f77839c3aa8a9e9856d0a79df911764fe8822452d7d7a8ad543f493b | bd3bd139fb2dcbbd593f9654dabfaf93976cf2de |
| tests/unit/f1/test_optimal_webgpu_rva_r80_session.py | c5c20e31bbe8e757870a934c4fd6a328a3a4a2770d7f7dc123ec4347e8da7b43 | 2e2b676a3de37d138695cd72718116db2825b7f0 |

Reverse_exact.json produtor (fora do produto, F9 deverá integrar como sidecar futuro gate) 16760B SHA f100fdcd636f29423a21fdcb7f8e6f5934f16be4e32b93e62881881fbd107f2a. F9 independentemente aplicou os 24 spans actor e 27 spans compose, reconstruiu exatamente byte a byte contra as anteriores fontes aceitas: actor SHA414e78951b4172f30b771d81b5f17a1efafb42fee6b16dc6709dd55a72de6bca blob7ec09b5f9414ce8ab80bc525483378c30be7530c; compose SHA28b08312b8297e719b864b9b27896e699f64b46bb98c6a8785e154d351a04a13 blob0cd2b6c45b7cfed5f67b94de07aa5e519f2ad8b8. AST comparação functions: actor somente reserve, _stats e _Session descriptor/begin/order/commit/status, adiciona _reserve_profile e _next_order; compose source_checkpoint_fields/proof/checked_proof/progress/witness/source_check/descriptor/finish e dois helpers. Outros corpos AST intactos inclusive guardas; defaults R2 exatos, histórico cap48 e membership seed0 intactos. Sem reescrever source manifests, históricos reproduzíveis nos commits originais. Novo envelope privado versionado, não rota pública.

## Estrutura, bounds e segurança da concessão

Os seis perfis R80 e progress histórico exatos de F6A são usados para revalidar source identity/owner/token, source actual complete generation40/clock960, histórico40 targets/ordens/clock e actual retained model/split/layout/network. Teacher compact LE status e exact p/m/v frozen, seed0 membership digest histórico exact; outras seeds vêm de ordered actual source split IDs e bounds, F9 native science confirmará membership/labels, sem substituir CPU. Source lease hash one-shot/tombstone sob mesmo compose._LOCK, proíbe segundo R2/R80 após close/abort. Dedicated isolated Worker garante escopo, não afirmar mutex global de todos protocolos. Source check em todo noncleanup op e before/after witness, reusa guardas antigas; foreign/stale ticket não altera checkpoint. Inicial p/m/v uma vez (4056B), orders post-init stream uma vez por epoch, só 80 hashes/digests e bounded summaries mantidos, sem raw permutation matrix/audit accumulation. Clock≤1920, 24 batches/epoch e tail62/63; all-zero mantém network/moments/clock. Final epoch80 treinada somente staged, committed epoch79 retido até post seal válido; cancel, falha, corrupções/alteração source invalidam sem promote. Source close/new token durante actor: próxima op aborta e exporta último checkpoint exatamente; novo source não consegue nova lease R2 ou R80. Ordem interna adulterada aborta sem mudar checkpoint, malformed native/status/seed/owner/cap recusados. Synthetic postseal corrupt all80-zero mantém epoch79; nenhuma promoção parcial.

Inventário modelado (96MiB total duro, não heap medido):

| Active | Lean B | Audit B | Teacher B | Witness B | Audit epoch bytes |
|---:|---:|---:|---:|---:|---:|
| 1534 | 79128096 | 84513696 | 55224 | 66560 | 448800 |
| 1535 | 79128576 | 84515904 | 55260 | 66600 | 448944 |

Inclui source71437752B, reuse actor/handoff inventory e 2MiB metadata/history; 80 summary entries bounded ≤4096B cada e checked, multiple staging/hash/export bounded. Audit temporary disk cap two epochs 897600/897888B, não 80 raws. Cap−1, device limits, zero and oversized inputs fail closed. Não claim memória física. F7 e F9 terão de confirmar lifecycle nativo, exact actual transfer/counts, no readback per-batch e streaming. A estrutura F1 não atesta hardware nem actual GPU.

## Literal e revisão

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_r80_session.py tests/unit/f1/test_optimal_webgpu_rva_compose_session.py tests/unit/f1/test_optimal_webgpu_rva_session.py tests/unit/f1/test_rva_historical_portability.py
```

Root exact source governance462/417/33, format472/Ruff, 49 new structured pass. F1 producer final194/194 15.53s, F9 independently reexecutou literal194/194 15.28s (49 novos +145 históricos). Testes estruturais todos6 source profiles, dois 80 synthetic full schedules 1920 clocks, staged postseal e all-zero/corruption, malformed witness/owner/seed/device/resource, close/reopen and foreign/stale. Source evidence é synthetic packs F1, não stock real treino ou qualidade. Metadata A CPython/Pyodide anterior aceito, B não afirma novo Node/native. Fonte histórica reversa conferida e alterações contidas ownership; nenhum retune.

## Disposição

Aceite independente somente estrutural RVA07B, permite F7 C posterior sob deps. R80 actual Worker, full actor/critic quality e física seguem gates separados, sem piloto/heldout output. Preservar R2/RVT/PH históricos e exact reverse no futuro manifest, no Auto/produção/PH04/EPI/MEPI/stable.
