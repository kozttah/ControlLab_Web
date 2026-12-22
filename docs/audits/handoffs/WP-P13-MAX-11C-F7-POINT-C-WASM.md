# Handoff — WP-P13-MAX-11C-F7-POINT-C-WASM

## Escopo

Aceite da ligação F7 do refit VI harmônico point LQR, exclusivamente C ou R+B+C, ator MLP e crítico congelado, Rust solicitado explicitamente. O modo efetivo das etapas compostas é híbrido. Não é aceite da matriz/corpus independente MAX11D, de desempenho/recursos, Automático, treinamento conjunto, enumeração ou outros métodos/perdas.

Patch F7 congelado SHA-256 `602a2fdec37a83e50a9cf71212879720d986e3e26f270250bb2532b4d2925894`, base científica `3d8d08db2df54e5a115637a5c2c7b3d397d25fc6`, árvore realmente testada `0ed08bd16fd592b32554bc24f387158b2a1c60cc`. O gate isolado foi despachado na revisão `3ec9682a8a4b08f709294079b8ea27f06e2ccee1`. F9 reaplicou o patch na última revisão, obtendo candidato remoto `68b2dc3d141f03ef2e10dbbf11591602b7387420`, árvore `7c4fc435165fc34c1ae33762284c52f25b7b64e6`. A diferença para a árvore testada são somente os dois arquivos de diagnóstico inertes: workflow manual e cópia do patch. Pós-imagens idênticas e build oficial independente idêntico a nível de manifesto integral, binário Wasm e Worker; a integração deve preservar essa árvore de produto.

| Pós-imagem | SHA-256 |
|---|---|
| web/worker/pyodide_worker.ts | `99ab7ed30676c1dfbe5d26aa6b8046eadcbbff0c58d12450df5c4db74fe62567` |
| web/worker/scientific_wasm.ts | `c7658ddb57784fdb15354b6162d31ded24f7085e12314f27522d4e14565b310a` |
| tests/unit/f7/rust_cov_bridge.test.ts | `cb8e119129de899c6bb5d021f7091b27755d957bb29c030aa73335efbfd8c999` |
| tests/unit/f7/rust_point_c_browser.py | `c88cb365ba4d7253d95228ecd94560b0782440a676200810dfe2c382b719db8a` |
| tests/unit/f7/rust_point_c_absent_browser.py | `92c60eb83f26b64167a8ef4ad77227def0b62c9767cb20fde4524991286eb698` |

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | Worker real | Marcador interno versionado literal 1 derivado apenas das pontes reais abertas no contexto da tarefa: RK4 retido de domínio, VJP físico, forward/VJP MLP e terminal. F1 continua validando família de perdas e seleção de motor; o DTO não estabelece capacidade. | CONFORME |
| 2 | Status/diagnóstico/proveniência | Worker real | Quatro cruzamentos comprovaram trabalho físico de professor e ator, cinco contadores específicos de C e LQR na etapa ator; nenhum deles atribuído ao professor/diagnóstico. Diagnóstico permanece host. | CONFORME |
| 3 | Testes analíticos | Ciência F6/F1 | Handoffs MAX11A/B preservados: FD, referência escalar, Adam, crítico congelado e recusa de proveniência contraditória; F7 não modifica método matemático. | CONFORME |
| 4 | Confronto independente | Worker Python/Rust | Quatro cruzamentos C/R+B+C × zero/quadrático, mesmo snapshot crítico assinado, pesos do ator, história e corridas diagnósticas comparados na tolerância vigente. Não se alega identidade binária do ator. | CONFORME |
| 5 | Ownership | F7 | Dois módulos Worker e três testes F7; pós-imagens conferidas e nenhum oráculo, tolerância ou outros módulos modificados. | CONFORME |
| 6 | CPython/Pyodide | Chromium real | A referência CPython está nos aceites F6/F1; a prova de 16 casos reais Chromium/Worker em build isolado passou integralmente, incluindo os oito casos R/B precedentes. | CONFORME |
| 7 | Schema | Sem alteração | Sem migração ou nova serialização de handles. Assinatura e hash do crítico obrigatórios e iguais no retorno; cancelamento e tentativa negativa não modificam o snapshot fornecido, que permanece reutilizável. | N/A |
| 8 | Artefatos/testes | Gate completo 11C | Governança, formato, typecheck, TAP147/147, build 48 ativos, oito regressões R/B e oito casos C reais, JUnit 0 skipped/0 errors/0 failures. O revisor baixou e reproduziu independentemente a identidade do artefato e a conferência dos 16 casos nomeados. | CONFORME |
| 9 | Experimental | Sem promoção | Rota explícita somente; testes verificam que Auto permanece Python. Sem prova de aceleração, memória, partida fria ou cobertura fora deste recorte; stable preservada. | CONFORME |
| 10 | Falhas e limites | Recusa e recuperação | Export de domínio ausente, terminal ausente e HTTP Wasm 404 retornam UNSUPPORTED_MODEL sem resultado, seguido de retry Auto sem crédito nativo; cancelamento após progresso e repetição na mesma sessão preservam crítico. | CONFORME |

## Evidência reproduzível

[Run diagnóstico 50970114374](https://github.com/kozttah/ControlLab_Web/actions/runs/50970114374), [job 157353178330](https://github.com/kozttah/ControlLab_Web/actions/runs/50970114374/job/157353178330) concluído com sucesso. Runtime fixado Node 24.22.1, Python 3.12.14, Rust 1.100.1, Playwright Chromium instalado 151.0.7922.34. Comando de aceite do PROJECT_STATE executado na árvore isolada e JUnit de ambas as baterias sem skips/falhas: R/B 8/8 em 72,30 s e C 8/8 em 73,34 s. Tempos de testes, não benchmark comparável.

[Artefato 17509923765](https://github.com/kozttah/ControlLab_Web/actions/runs/50970114374/artifacts/17509923765), ZIP 19.595 bytes, SHA-256 `8c6a86e42dced42011956d84286ff495e388ef1356ccc34a38abd3fe55e04238`, validado por download independente. JUnit R/B `22d8576dc616020a754f8a529a11d0ba833cfe7521041695cdc341f572a2fa59`, JUnit C `6cf2e190839f0389559970ca45bfc36acd803258aca1e80af4919697ef36d2d5`, log aceite `27ded740f0683359f86b0a1ce64f4b66f46a3e60ae40cd264aaa718ee923d16e`. Os nomes coletados são R, B, RB, legado/Auto/termo E, cancel/retry R/B, três negativas R/B; C-zero, C-quadratic, RBC-zero, RBC-quadratic, cancel/retry C, três negativas C.

Manifesto do build real SHA-256 `a5067ab7b8078ba4bfa546a230c55904974e1caadddbab70022cd4b9ad7814f6` (48 ativos verificados), Wasm `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`. F9 reconstruiu independentemente a árvore original e a árvore rebaseada, com manifesto integral e Wasm idênticos; Worker `51d38a8272735f63505be9b1e06e0272543be8082ab238fd5f81e8f368d779eb` idêntico nos dois builds locais e correspondente ao ativo do manifesto do build remoto verificado. O ZIP diagnóstico não contém pesos nem trajetórias científicas brutas, e não substitui o corpus normativo MAX11D.

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F7.
- Commit SHA auditado: 68b2dc3d141f03ef2e10dbbf11591602b7387420 (árvore rebaseada com mesma distribuição testada, identidade científica acima).
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para a ponte funcional F7 e o escopo acima.

A maratona de gate real suporta a ativação explícita desta composição em produto após integração, mas não comprova publicação Pages da integração antes da CI própria. O MAX11D deve aferir a matriz/corpus independente; sem aceite de desempenho, Auto, MAX06/11/12 ou COV15.
