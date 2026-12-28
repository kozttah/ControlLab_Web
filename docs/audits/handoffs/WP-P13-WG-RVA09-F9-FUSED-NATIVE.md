# Parecer independente F9 — WP-P13-WG-RVA09-F9-FUSED-NATIVE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | Sim | RVA08 estrutural aceito; opt-in R80 fused e default modular preservados. | CONFORME |
| 2 | Diagnóstico e proveniência | Sim | A1 ND preservado, A2 exato; 7 setup e 4 fusion reverse, sessão própria distinta. | CONFORME |
| 3 | Testes prévios | Sim | Offline 4/4, 231 hashes, build/CI; 3 canários native direct. | CONFORME |
| 4 | Confronto independente | Sim | 8 células, 48 batches cada, 192 auditados; mesmos p/m/v, ordens e parâmetros. | CONFORME |
| 5 | Ownership e expected values | Sim | 7 harness paths corrigidos, sem mudar fonte/threshold/precisão. | CONFORME |
| 6 | Worker real | Sim | Software native: dispatch/pipeline/map/bind e bytes, duas épocas/cancelamento verificados. | CONFORME |
| 7 | Schema/lifecycle | Sim | Teacher transfer same-device sem H2D; fonte intacta, último epoch2 retido, cleanup. | CONFORME |
| 8 | Evidência e resultados | Sim | Artefato A2 e recibo exatos, validate independente accepted. | CONFORME |
| 9 | Classificação | Sim | Gate curto de engenharia/ciência numérica; não full R80, qualidade ou velocidade física. | CONFORME |
| 10 | Limitações | Sim | A1 ND, canários scope limitado, sem hardware/Auto/PH04/produção. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: bf521d576dc48f6abcefe6d95911f40759e5625e
- Tree auditada: 8c84e6baa5784ac60b2d9d981fa571c74d33b83b
- Data (UTC): 2026-12-28
- Veredito F9: accepted
- Escopo: teste curto software-native de fusão de kernels R80 opt-in, Q01 seeds0/9, duas épocas/48 batches por célula, exatamente oito Worker cells e três canários. Não novo full R80, qualidade de controle, desempenho temporal/físico, memória RSS, produto, Auto, PH04, EPI/MEPI, stable.

## Identidade e evidência

A2 manifesto231 SHA256 17d0b275169be0ec49812b43aa13adfaaf589c80e9ba1ca5550326b7cf60f14d. Fonte exact remote sete harness paths, same workflow/prereg/math; RVA08/R07 e setup RVA10 aceitos, ausência experimentalSetup mantém serial default. A1 ND arquivado com canários reais, dois defeitos de harness corrigidos prospectivamente e autorização explícita para único A2. Cadeia setup7→fusion4→R80 A2/A3/R2, 17 mapas ancestrais combinados no recibo. Source_gate.verify(environment=False) e check_receipt.validate(r,v) reexecutados F9 no overlay exato: accepted. Hash regular esbuild do source session 44f670d156522215145fdf18fa86f55a45f04831508acb2a3b436d3d2d0fda47; 19 inputs e lock verificados, fonte histórica A1 permanece no commit658951b1.

Run52206584905/job161440387721 terminal success. Artefato18015091809 wg-rva-fused-short-52206584905-1, head main/bf521d57, ZIP7164B SHA256 8de96a44c1c50fcf144af630ced4f55309895f81aa4c14a73c17816b0df46811, download independente idêntico. receipt.json 50915B SHA256 4bef609700d8b235f52b778d941e6211e8c6ba673632f4eb5ae295fad56d4d6a; status.json 97B SHA256 764b42ff46187d7a7faf71e1c6c9b6d4d026187f3b6a4fe3bb6ccda3266ce1d5. Complete, success=true, hardware=false, qualified=false, full_r80=false. Nenhum novo treino do F9 durante conferência, sem raw arrays públicos.

Literal:

```sh
python scripts/project_governance.py && python -m pytest -q tests/performance/webgpu_rva_fused_short/test_gate.py && npm --prefix web run typecheck && npm --prefix web run build && RVA_FUSED_SHORT_RECEIPT=/tmp/wg-rva-fused-short.json timeout 5400s python tests/performance/webgpu_rva_fused_short/browser_gate.py && RVA_FUSED_SHORT_RECEIPT=/tmp/wg-rva-fused-short.json timeout 1200s python tests/performance/webgpu_rva_fused_short/check_receipt.py
```

Pré-voo root231 hashes, quatro testes offline, format489/Ruff, governança466/422/33; peer GO exact source. Literal fail-stop e pré-voo da workflow concluídos, sem claim CI global verde. Aprovação limitada ao gate.

## Canários nativos

Três canários diretos stock/fused WGSL em Worker software com buffers sintéticos (não lease R80 artificial): zero-gradient com momentos não nulos, atualização positiva perto do kink ReLU, flag não canônica. Todos bitwise pack iguais entre variantes, actual=true, cleanup true; modular seis dispatch/pipelines, fused três, cada variante dez buffers criados/destruídos, um map. Mesmo exato SHA A1: flag 65626a6d9a0e88e1c0f9779877d083b405d9f305d691c66ba742b1d1696330e2, positive 5f60a8b3f648f067f7eb46354b4b24987c9a6c03b32a89f0d5e43aaef0b0ae8f, zero 826aa959336f2c68beb0e758d3a78fc5d942f85200f0fbf721cef3416ead31a0. A1 canários aprovados e ND de integração distintos. Invalid-readback permanece evidência real histórica R2 + mock estrutural RVA08, não novo native corruption neste gate, conforme prereg.

## Oito células reais curtas

Ordem exata seed0 modular lean, modular audit, fused lean, fused audit; depois seed9 mesma sequência. Cada Worker source u40/960, 41 boundaries, 81 teachers, 66.816 origins e469.422 candidates, active1534/1535 tail62/63, source native confirmado. Source agregados 320 critic updates, 7680 minibatches, 33008 dispatches,7152 maps,2288 chunks. Fonte final independente e binary witness/teacher exatos dentro de cada seed, sem reexecutar CPU full critic ou rollout. Cada célula exatamente 2 épocas e 48 nonzero actual Adam clocks, nenhum skip, cancelamento real após commit2, razão cancelled, retorno último próprio checkpoint epoch2/clock48 com bytes de network iguais ao pack, no epoch3/postseal. Cleanup true oito vezes. Total 16 actor epochs, 384 actual attempts, 192 audited batches. Cada source digest próprio em quatro Workers distintos, todos hashes 64 válidos e diferentes por seed; não comparar random owner/token, integrity own-lane antiga mantida.

Por seed witness/teacher, final actor network e os dois epoch packs **bitwise iguais** entre todos quatro braços. Modular audit/fused audit também os dois raw audit SHA exatos. Seed0 network 10c4ab0938b9… coincide R2 antigo; seed9 network160d89876196…; teacher421791fef105… e6fccec392794…, witness69522ac13441… e72c74de7d6d6…. Sem claim de igualdade source session digest (justamente distinct). Auditoria por snapshot raw64/represented64/ordered32 original, sem retune.

| Modo | Modular dispatches/epoch | Fused dispatches/epoch | Map/epoch (ambos) | Pipelines modular→fused |
|---|---:|---:|---:|---:|
| Lean |121|49|1|6→3|
| Audit |169|73|2|8→4|

Contagem real comprovada por API observer e result markers, não estimativa: redução lean59,50% (razão contagem2,469×) e audit56,80% (2,315×), **não aceleração em segundos**. Agregado quatro células modular1160 dispatches, quatro fused488, total1648; cada variante 12 maps,28 writes,67376 B upload,1839264 B copies,192 updates/0 skip; pipeline creates28→14. Handoff oito transferências same-device, zero teacher H2D, uma preseal por célula, duas dispatches, 5 copies e um map por preseal, cleanup sem double destroy; nenhuma pós-selo por cancelamento. Reserva modelada 79.128.096/79.128.576 B lean e84.513.696/84.515.904 B audit, não RSS.

Máximos independentes same-snapshot quatro audit cells: raw64 gradient1.137750263e-7, p5.857321828e-8, action1.772321384e-7, loss1.507745546e-7, m1.921454706e-8, v1.247751113e-10; ordered32 gradient5.960464478e-8; represented64 gradient1.130735114e-7; full same-label replay drift3.819255767e-7. Nenhuma discordância de sinal, far mask0 em todos comparadores. Valores dentro tolerâncias originais, exatos binary cross-variant hashes preservados.

## Disposição

Aceite F9 scoped RVA09 exclusivamente oito células curtas native software e três canários. Demonstrada redução de dispatch/pipeline mantendo mesma matemática e resultado nos ensaios. Não executar automaticamente R80 completo, novos perfis ou novo benchmark físico, nem promover engine default. Preservar todos aceites históricos, A1 ND, escopo setup RVA10/11 separado, no product/Auto/stable.
