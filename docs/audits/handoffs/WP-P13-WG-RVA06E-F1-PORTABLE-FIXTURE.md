# Parecer independente F9 — WP-P13-WG-RVA06E-F1-PORTABLE-FIXTURE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Somente fixtures/testes; os três módulos F1/F6 de produção mantêm bytes, guardas, hashes e contratos originais. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Diagnóstico RVA06D, erro explícito B-sdp A2, reprodução independente Haswell vs SkylakeX; distinção explícita estrutural/fresh real/native. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Todos 143 testes históricos preservados nos corpos/decorators, 2 aditivos, negativas e hashes históricos. | CONFORME |
| 4 | Confronto independente | Sim | F9 comparou fonte remota, reconstruiu bytes antigos e verificou AST; 182 testes independentes Haswell e execução Node stock real. | CONFORME |
| 5 | Ownership e expected values | Sim | 9 paths de teste F1 e ADR, duas substituições de fixture, dois nomes positivos claros, nenhuma matemática ou allowlist nova. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim no escopo de teste | CPython Haswell/SkylakeX; Node Pyodide2.0.2 stock real e transações com packs sintéticos; sem Worker/GPU. | CONFORME |
| 7 | Schema e migração | Sim | F1 histórico intacto, uma fixture privada versionada com hashes e bytes LE imutáveis; nenhum schema público alterado. | CONFORME |
| 8 | Evidências e resultados | Sim | Commit/tree/13 paths remotos conferidos, hashes, literal, resultados CPU e Node detalhados abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Correção de portabilidade de teste; não é aceite de execução nativa, desempenho, qualidade ou produção. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A1/A2 preservados, A3 ainda não executado, R80, PH04 e cobertura não promovidos; F6 tem gate separado. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 0eeead138b0059427b0b05d0d7ff0540a1364a1e
- Tree auditada: 9f80f122fe873208c2b908a61bee5a25a3034d3e
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: exclusivamente portabilidade prospectiva dos testes estruturais F1 e prova stock real Node Pyodide histórica. Não aceite de RVA06F, RVA05/RVA06, R80, hardware, desempenho, Auto, PH04, EPI/MEPI, produção ou stable.

## Proveniência e falsificação original

RVA06 A1/A2 negativos continuam imutáveis. A2 commit012c65fc9305c7529648966936c7e0ef7b3e04c1, treee0336561a2cfdb5cf6ac516310f85fc34805d1c3, manifest1896277f98454a00e692edb0ded0c4eda205addf49e3033cd5b9a786f156ae16. RVA06D único run52126406630 reproduziu etapa literal-f1, RC1, ValidationError, sem Worker/native. A CI ordinária de A2 (run52123594214, B-sdp job161173867304) explicitou três erros de fixture F6 de guarda “RVA R: unfrozen critic checkpoint”. Não inferimos ISA do runner. F9 independentemente reproduziu o comportamento em CPython/NumPy2.3.5/SciPy1.17, threads1, OpenBLAS SkylakeX versus Haswell, original stock u40 auditado. Hash histórico 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6 versus dffb424cc7faf747bc775220a06009da6ec81bb0fd7697f57404bd1e17f404b6; 323 doubles, max abs5.551115123125783e−16, rel95 2.312548501041997e−15, TOL64 original atol1e−10/rtol1e−8. Mesmo 40 updates, 960 clocks, 81 teachers, 469422 candidatos, todos 81 masks/ordens/evals/active e inputs, auditoria same-snapshot. Nos quatro starts Q01 enumeração, ambos 4/4 reached/stayed/window/admissible, custos [.54,.36,.36,.54], zero0/4; cada runtime dá hashes de trajetória iguais entre os dois críticos, mas uma trajetória difere bitwise entre runtimes. Não impor igualdade bitwise inter-ISA. F6 também confirmou diferença máxima scores raw64 de 5.55e−17 para crítico histórico fixo, estados/ações/representação32 iguais. A guarda de produto continua rejeitando o alternativo.

F9 confirmou independentemente canonical.json SHA b7a110961dbcf983d1df4b6f884335079ea71a92a74df08bcb538d99a3470995, haswell.json SHA cd77cf6f481942efe9e4ff255a0f639f0c13b4305df1aec04485806cfe61d6c6, quality-Haswell.json SHA06802851ec3e150fbe0135ee27a02be7133cbc8112540cb2141248e3a91a800c e quality-SkylakeX.json SHA c06a7829c5cc13c6d6b236a0cb1ad99fb69cd0e0125e064002964b316c73932f. Bytes critic64 canônicos SHA58479f5358584c3a98f56697cf11228f62f5ee4655372ff6477536d1b26dcaea exatamente iguais à fixture F1, não uma referência escolhida após observação do candidato WebGPU.

## Fonte pinada e escopo exato

13/13 blobs do diff remoto conferidos com bytes locais; F1 9 paths, F1 ADR blob836661dd8ee888d5190486868a205fc0e3c90d99; F6 teste e ADR separados, state blobfcea66d45986d239f768fc15bfae84ce07d3f5dc, governança458/411/33, anterior aceito inalterado. Stable não modificado. F1 paths (prefixo tests/unit/f1):

| Arquivo | SHA256 |
|---|---|
| rva_canonical_q01_v1.json | 25035b5e9fb2a1fbe529e8a3961865621d97bfa0031e92aacf250f2907cbeb86 |
| rva_f1_portability_delta.json | 3c920fb2b64e5951c0f7398594293fc1f513320c348f420bb275728f0ab8d71c |
| rva_historical_fixture.py | 574f5a3d16c639a19978311fa97cd59391d13b58565bf9e4d387812982295b7f |
| rva_pyodide_contract.mjs | 9f411a4c91a7384bfef5a7cd97a11cf3417966f10a263094d336860525e2c014 |
| rva_pyodide_contract.py | aac29793c590012cf19fa3d371e4fbb98175b899a6af3f1711dadf024955e273 |
| rva_q01_alternate_refusal_v1.json | e3a43e585cf11b821eb05744ed4b778915908115c8a923daf92f29714c8da431 |
| test_optimal_webgpu_rva_compose_session.py | bc25fa68ebdca14fce7fac78db7f6321f7fb8d88afe91341ae4c9a17fbbf67a1 |
| test_optimal_webgpu_rva_session.py | 50bf5393fffa2b6ce0302c93842af232f01a1c87c934a3fd9da2bc960a1dbd85 |
| test_rva_historical_portability.py | 3f93082a2e985798663fdf32a28169f2dcb5764b16e5e403b706cf9e64adda93 |

Revisão F9 reconstruiu independentemente os originais exatos fdb3ed19a07369633e67c26ec05292f900170b74936568cfb1fc571ab35ee37e e 1035a6239dfdaae52ffb29e77b9975e261ec04fec42175a9e76de05a9b5ec979 via 5/4 blocos; comparação byte a byte contra candidatos aceitos, não apenas hash declarado. Comparou AST integral de 13+20 funções test históricas (incluindo decorators/parametrizações), renomeando em memória exclusivamente os dois testes agora explicitamente frozen. Corpos e rosters idênticos. Fixture181738 B, canonical DTO e typed DTO, geometria do split, identidade, input p64/32, ações, scores, active/order, init, hashes e finitude são verificados, arrays read-only. O provider estrutural F1 só fornece bytes históricos depois de conferir runtime e hashes; o produto ainda executa _critic/_prepared, reserva, validação e lifecycle. O teste alternativo exige dffb424… fora de ambas allowlists, TOL64, recusa real F6 e F1 e registro vazio. Nenhum hash alternativo aceito.

## Literal e evidência independente

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_session.py tests/unit/f1/test_optimal_webgpu_rva_compose_session.py tests/unit/f1/test_rva_historical_portability.py && node tests/unit/f1/rva_pyodide_contract.mjs
```

Root candidato exato: governança458/411/33, format466 strict, Ruff pass, teste integrado Haswell161/161 45.18s (inclui F6). Produtor F1 145/145 Haswell8.94s e SkylakeX8.74s (logs SHA1ec4908852d366dce179b1dc87e530738c4900160a20c674dc2cea419e8a7291 e f5871b1cfc4ab100f42fd95a17c69358b27e91d4f127014d3a387a13130faac3). F9 reexecutou independentemente candidatos exatos sob Haswell, incluindo seletivo histórico adicional, 182/182 10.97s; sem captura falseada, sem mudar backend do runner. F9 verificou rota de teste e produção intacta.

F9 reexecutou Node proof exato independentemente, com carrier wheel/distribution previamente construído e três fontes críticas originais verificadas antes e dentro da wheel: F1 isolated SHA414e78951b4172f30b771d81b5f17a1efafb42fee6b16dc6709dd55a72de6bca, F1 compose SHA28b08312b8297e719b864b9b27896e699f64b46bb98c6a8785e154d351a04a13, F6 SHAa9b7dee07c97c2a6a422dd3c8471783a57b186547f6608336fbac5bc59d05549. RC0. NumPy2.0.2/emscripten, scope actual_stock_node_pyodide_structural_synthetic_packets_no_gpu, actual stock u40 critic hash b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210, teacher64 850a5e925c99eab8ee151adec63d6d2e076162264a627c2c29801e2b0d07290a, teacher32 353efcf17c447a5b2f95f902e83e2065b6a4f195848fccd025b3c4fd03196344, active ee08f07c3063e0970bc88927dc6f967279ab5cac0a5a15ab5ba8a6c5a213668c, orders c8944dcb72ce5558b7f1c32c749f24000d9ead0adcd0bd2951714b5a6e0588ff. Prova F1 isolated real admission com stock F6 real, composed 40 transações source sintéticas, 2 épocas sintéticas, clock0 zero skip, reserve77030944, post seal, cleanup true. Resultado igual ao produtor e root. Não representa GPU ou desempenho. A prova é exigida separadamente no A3 com carrier exato pós-build.

## Disposição

Aceite independente restrito a RVA06E. F1/F6 produto e aceites anteriores preservados, A1/A2 negativos preservados, guarda histórica ainda rejeita alternativo. CI ordinário associado run52128895390 não é gate nativo; F6 requer seu B-sdp bem-sucedido em revisão separada. A3 segue não executado e deverá preservar os manifests históricos por delta inverso e a referência canônica, comparando separadamente stock atual sob TOL64 e qualidade. Não criar nova tentativa, não promover produto/Auto/hardware/qualidade R80/PH04.
