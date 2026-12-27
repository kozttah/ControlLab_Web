# Parecer independente F9 — WP-P13-WG-RVTPH01-F7-PHYSICAL-ADMISSION

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato e API | Sim | Entrada opt-in física privada e aditiva; reusa a classe histórica de sessão RVT sem substituir o treino. | CONFORME |
| 2 | Diagnóstico e proveniência | Sim | Metadata fail-closed, candidato hardware explicitamente distinto de prova física, sem strings identificadoras de adaptador. | CONFORME |
| 3 | Testes | Sim | Literal typecheck RC0, 42/42 F7 novos e históricos, nenhum skip. | CONFORME |
| 4 | Confronto independente | Sim estrutural | F9 refez o literal em checkout isolado; confrontou função copiada com original via teste de equivalência e revisão direta. | CONFORME |
| 5 | Ownership | Sim | Somente dois novos arquivos F7 dentro de paths autorizados; F1 e RVT05 intocados. | CONFORME |
| 6 | Runtime | Sim, escopo estrutural | Seis seeds Q01 aceitas em lifecycle double, mesmas alocações21/pipelines10; 40/960/286 e final teacher via classe histórica em double. | CONFORME |
| 7 | Schema público | N/A | Entry privado sem RPC/UI/Auto; cap e perfil públicos intocados. | N/A |
| 8 | Recursos e falhas | Sim | Rejeição software/desconhecido antes de requestDevice/Python, cap insuficiente, stale options/raw e cancel com cleanup. | CONFORME |
| 9 | Aplicabilidade | Sim | Admissão física estrutural validada; não prova execução física, ciência numérica nova ou desempenho. | CONFORME |
| 10 | Limitações | Sim | Mocks/lifecycle double não medem hardware; PH03 pacote/Worker real e PH04 recibo/audit/rodadas físicas separados. | CONFORME |

## 5. Revisão independente
- Revisor independente: F9 integração/QA independente de F7.
- Commit SHA auditado: b4a73282b37c7d788ccc0dc66b8842d50076d2bd
- Tree auditada: e10054ce788dc347c56aee5f780809c632e7714e
- Parent de source-only CAS: e8aa37f3802055d69118842e3759921bb637605d, plano 402/447.
- Data (UTC): 2026-12-27.
- Veredito F9: accepted
- Escopo: entrada privada aditiva de admissão Q01 física, identidade estrutural e cleanup, ciência de RVT05 preservada no seu próprio escopo anterior; não hardware real, aceleração, ciência GPU física, promoção Auto, produto, ator, EPI/MEPI ou stable.

### Arquivos e pin
- `web/worker/optimal_webgpu_rvi_physical_session.ts`: SHA256 cad8a3e754f0e664a71416b729784d47fa37eac94540541c463a258c249c1108, blob 8417030b5b114138682eda20c237e42a9730cfa5.
- `tests/unit/f7/webgpu_rvi_physical_session.test.ts`: SHA256 bfa9f9a9fac38e21081044e1e8388dc8ee2b89ee5e4670510c6d9255e08b3455, blob 4f1a3ceae173532b1a64b5fb502dc62d700f4477.
- Fonte histórica e manifests RVT05 preservados; candidato matemático RVT05 c5d0d9e43f143ee723da43bed1c927dc53aab41c/tree89a874ab373f720987ea7668bd003a3b82bd2c39.

### Evidência
Literal executado de forma independente por F9 no candidato isolado antes do pin source-only:
```sh
npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_rvi_physical_session.test.ts tests/unit/f7/webgpu_rvi_selective_train.test.ts
```
RC0 typecheck; 42/42 tests (16 novos +26 históricos), nenhum skipped/cancelled/todo. Teste de equivalência textual dos helpers e abertura comprova igualdade normalizada com RVT05 fora da diferença de admissão. Revisão direta confirmou `openPhysicalRVT` importa a classe `PrivateRVTSession` histórica, `createSelectiveTrainer` e módulos numéricos históricos; não duplica o treino. Novo opt `physicalBenchmark:true` explícito, antiga opção software proibida; dedicated Worker secure context, sem proxies ativos, adapter status fallback false literal por ao menos uma fonte, ausência de evidência/metadata/vendedor conhecido recusa; qualquer sinal positivo de software/fallback recusa antes do device/pipeline/Python. Evidence sanitizada classificação hardware_candidate, family e fallbackFlag, physicalAttestationRequired. Não transforma metadata em prova do equipamento.

Qo1 u40 exato (seis seeds preexistentes, graph90, mesmo raw/typed hashes, F1 contrato e 96MiB private/4.817.664 work, perfil mobile public refusal preservado), limites hardware/sessão, init e operação ≤30s. Lifecycle doubles confirmam 21 buffers/10 pipelines por seed, rejeição seed/updates fora roster, cap insuficiente destrói device e token, opções/raw possuídos antes de await, request de device abandonado destruído tardio. Mesmo treino herdado `trainBlock` sem `onBoundary` roda 40 commits/960 clocks/286 teacher chunks e teacher final fresco; double constata apenas mapas diagnósticos omitidos. Guard/validator/witness e Adam históricos testados no literal de regressão. Não há mudança na matemática/precisão/parâmetros/RNG, public cap ou rotas de seleção.

### Disposição
PH01 aceita somente admissão estrutural privada. Resultados de mocks não são execução numérica ou tempo de hardware, e nenhum teste real de hardware foi executado. PH02 comparadores FP64, PH03 pacote/Worker real e PH04 receipt de hardware+qualidade, comparação auditada/essencial e cinco rodadas aquecidas permanecem em seus pacotes próprios. Não promover Auto ou alterar stable/produto/EPI/MEPI.
