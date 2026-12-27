# Parecer independente F9 — WP-P13-WG-RVSP03-F7-SELECTIVE-KERNEL

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | SelectiveResident e sessão privada isolada, A mask-only P01/P02, C256, explicit opt-in, mesmas ações e ordem. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Escopo software experimental, identity exact bytes/signed zero, guard original/used masks, counters comprovados por P04 no mesmo SHA. | CONFORME |
| 3 | Testes analíticos prévios | Sim | DS raw física hi/lo, Taylor grau17 faixa, corpus independente Fraction/Decimal, guard/unresolved/zero prospectivos, h/k±. | CONFORME |
| 4 | Confronto independente | Sim | P04 A2 6/6 real Worker software, 30 fronteiras, atual VJP correto, local/final regret e conformance; handoff distinto P04. | CONFORME |
| 5 | Ownership e expected values | Sim | Apenas três paths F7 novos, fontes originais RVI03/RVS00 intocadas, F6 referência e F9 gate independentes. | CONFORME |
| 6 | CPython/Pyodide | Sim | Sessão real Pyodide0.27.5, Chromium151 software GPU real; CPU comparadores. GPU física não qualificada. | CONFORME |
| 7 | Versão e migração de schema | Sim | Contrato P02 privado additive, sem rota pública/RPC, sem Auto, sem alteração EPI/stable/produto. | CONFORME |
| 8 | Evidências e resultados | Sim | Literal P03 e build reais em seis jobs P04, 25 testes F7+RVI03, 120 calls teacher native, 18 snapshots. | CONFORME |
| 9 | Classificação experimental | Sim | Aritmética/teacher-only isolado em software, sem garantia formal universal, benchmark, memória real, ator ou treinamento. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Revisões prepin F1/F9, A1 matriz incompleta por harness/watchdog preservada, A2 full success sem alterar F7, RVI04 negativo intacto. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F7.
- Commit SHA auditado: 7ccd877ff22ecd769129aaecefe231221e7a5df9
- Tree auditada: 956853e6c16563e5e470b7502d16db220f2976c7
- Base de A2: 9e38dbdc6cad952a3471ad7bf58f72e21f32532b; P03 bytes invariáveis.
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: engenharia de kernel WebGPU seletivo A e bridge privado teacher isolado, software real; depende formalmente do parecer P04 aceito no mesmo candidato. Não é treino GPU, ator, integração pública, lançamento, benchmark ou qualificação física. Integrar P04 antes de P03 conforme dependência formal.

## Fonte auditada e literal

| Path F7 | Blob Git | SHA256 |
|---|---|---|
| web/worker/optimal_webgpu_rvi_selective.ts | e7d544181366c91c51d9cbff0325b362822472e3 | 5fb89ed9e3f14eb365bb30873fe6bb9bd57727bd619aa66ce0b2dbfb535abfcb |
| web/worker/optimal_webgpu_rvi_selective_session.ts | a12faf24649c02f89d32391c16129eb625e4bf95 | 044a68e2bec5f5631f3351377547c74a819c50ea18c18165dd44a6664b0fb201 |
| tests/unit/f7/webgpu_rvi_selective.test.ts | bd42fefa052d44091011cf724d1cac735c8985cb | f6e71515122835ffd19531927f34402887054c99d9d86b5ba288cbc2027149a1 |

Commit origem candidato9e38dbdc6cad952a3471ad7bf58f72e21f32532b, P03 fonte publicada PENDING e auditada; A2 commit muda só quatro F9 harness/history/manifest paths, nenhum byte F7, F1 ou F6. Manifest bd5d3590ab7fe1699cc79c9d2532241db6a8c535c729c36936d9e2bea4e4bf80 (35 fontes), release49 assets/manifest08a035d4092a9dcc0440223406a169db6314580e7d09be46d124dc8a8a64b27f, wheel c77125e3e494c140edf5bee95980522165b11164fa3c57fd8004685dd415079d, production_worker c2720d8edd03499daeda84551d226c0421e6acc75c1bd8e91477577f2e7faf94, Pyodide0.27.5, Chromium151.0.7922.34 software opt-in.

Literal P03:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts && npm --prefix web run build
```
Executado integralmente como prefixo literal P04 nos seis jobs run52040973921 (todos success) e build_release.py --verify, nenhum skip. F9 prefixo local independente até Node25/25 rc0 (governança393/436/33, format427 strict, typecheck, stdout+stderr 2484B SHA22b82e9523c3625ceb0a1240bd825478c336cb499683ccf2850d892d0b22abc7), build real demonstrado pelo gate remoto completo. Ambiente somente leitura sem cache, sem modificar código. Referência de auditoria independente detalhada e seis artifacts completos em `docs/audits/handoffs/WP-P13-WG-RVSP04-F9-REAL-WORKER.md`; conferir aceite P04 primeiro. Preflight Node/Pyodide lifecycle com double não usado como evidência matemática.

## Contrato matemático e engineering

A escolhido no P01: no VJP inicial do vencedor admissível não terminal, min|h/k|≤1e−4, reavaliar same state/action/snapshot forward raw64 via DS para recuperar máscaras de derivada ReLU; aplicar somente essas máscaras no backward FP32 original, sem alterar tape/score/forward, candidato inicial, três passos projetados, dedupe, strict order, final VJP sem guard. Não B VJP64 completo; não suavizar ReLU, alterar ação ou inserir nova. Physics high/low do raw64 original, prefixo K+46 e quadraturas, weights FP32 exatos. Comparador raw64 obrigatório e represented secundário distinto. DS twoSum/produto split4097, div residual e sin Horner grau17 abs≤1; F6 peer revisou constantes pares, erro representação dos coeficientes≤1.49936e−16 e resto analítico≤1/19! ≈8.22e−18, erro de execução medido separadamente. Não presumir FMA/FTZ; bit patterns de input aritmético u32 checados antes bitcast, faixa abs≤4096, divisores qualificados, exact zero somente quando prova estrutural (bias/entradas matematicamente zeros), |h/k|≤1e−9 incerto salvo zero provado. Unexpected unresolved sempre typed refusal, sem fallback. Nenhum universal sign bound anunciado.

P02 ABI seis binding, 7 buffers (input/model/original output/enlarged terminal staging/scratch/raw physics/guard metadata), 3 módulos/4 pipelines, 6 passes, 2 copies, 1 map terminal de 512*n, 100 metadata words/origin. Actual explicit allocated319200B ring e319092B VANT, cap modelado conservador P02 62733872/59064280, não heap/RSS. Sem hidden host work entre score inicial→guard/VJP→descida→final VJP; model e physics uploads 1 cada por snapshot. Python sessão distinta ordinal0/1/2 com full schedule, rejected foreign/stale/parallel/malformed, no proxies vivos durante native await e close libera descriptor pesado. Exact signed-zero bytes preservados via Uint8Array little-endian→Python builtins.bytes, sem conversão JS list para Python int, detach caller raw/frozen/options antes primeiro await; independent check actual VANT0 signedZero identity/nativeBits true. Abort/cancel/loss/timeouts mantêm last_completed1 no fault segundo chunk, recusas nativas e recuperação; sem publicação parcial.

Revisões prepin preservadas: F1 falsificou conversão list→Python −0 (actual Node/Pyodide) e pointer caller após await; F7 corrigiu detach sync e packed bytes, teste deferred mutation + descriptor cleanup. F9 identificou `meta` reservado WGSL oficial (W3C WGSL §16.2), substituiu somente identificador emitido por guard_meta, teste lexical lista completa; nenhuma mudança de ABI ou matemática. Testes F7 structural incluem lexical, cap, restrição device, shader source preservation, exact pass order, metadata corruption, terminal zeros, bit pattern refusal, lifecycle; native proof posterior P04 obrigatório.

## Resultados independentemente confrontrados

P04 A2 6/6 jobs complete, 30/30 boundaries/28800 origins/188571 candidatos; 131/14857 nonterminal guard (.88174%), todos 131 resolvidos, 0 unresolved/falso negativo natural; 1 natural h discrepancy VANT0 ordinal1 train corrigida naquele snapshot, não afirmar identificar row1141 a partir de receipt sanitizado. RVI04 histórico original row1141 guard passou na referência CPU e neste gate, sem reconstruir checkpoint GPU perdido. Quatro adversários reais h/k±, todos discrepância de sinal orig native vs raw64 e correta A, du change≈1.4804–1.4809e−4; regret 9.179115295410156e−6 max, zero x→inativo, uncertain typed numerically_uncertain. Actual DS conformance dot10k max2.708944180085382e−14, sin1029 max2.55351295663786e−15, edge18 max4.440892098500626e−16; DS initial h/k max7.549516567451064e−15. Raw64 max final regret1.3363092055129755e−7/p952.3651086644704833e−9; local raw64 regret1.1859748438869389e−7/p950, max erro score/endpoint/gradient across comparators1.134924780266111e−6/7.072137480412799e−6/1.3103703517536314e−6, rel95 max4.8965609064908794e−6. All thresholds 1e−4/1e−5, DS1e−9 preserved. No candidate count reduction, same order (projection nonbitwise0), exact flags and admissibility. 120 native teacher calls/720 dispatches/240 copies/120 terminal maps, uploads 18 model+18 physics, 740748 B up/14745600 B down. Diagnostic all_vjp separate 753 dispatch/maps, no influence CPU no candidate addition; supplemental RVS00 four fixtures real pass. All sessions/proxies/errors zero. Complete faults and receipt identity in P04 handoff.

A1 P04 3/6 success ring incl conformance and witnesses, VANT0 harness error normal timeout config (reproduced actual Pyodide double); VANT9/17 watchdog without stage. A2 corrigiu somente teste arm normal deadline30s preexistente e progresso F9 sanitizado, mesma fonte científica P03; seis jobs A2 completos. Registro histórico A1 em PREREG integral. Nenhuma A3 usada; não inferir causa do timeout variante VANT9/17 e não reinterpretar RVI04 A1/A2 anteriores.

## Disposição

Aceite de P03 no mesmo exato candidato de P04, somente mecanismo isolado seletivo de teacher em Worker software real. P01/P02 CPU/contrato e Q01 referência qualidade CPU mantidos. Não certifica precisão universal WGSL, GPU hardware, velocidade, memória física, política completa, garantia de estabilidade ou treinamento residente. P04 não qualificou treino Adam/ator, RVI04/04A continuam PENDING negativos e RVI05/06 bloqueados. Nova campanha de integração/treino e qualidade requer disposição explícita coordenador, mesmo workload e referência Q01; u40 não liberado automaticamente mesmo com P04 positivo, Auto/produto não alterados. EPI/MEPI/stable inalterados.
