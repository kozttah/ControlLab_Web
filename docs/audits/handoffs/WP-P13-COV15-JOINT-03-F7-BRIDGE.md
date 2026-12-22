# Handoff — WP-P13-COV15-JOINT-03-F7-BRIDGE

## Escopo

Ponte F7 para a VI harmônica conjunta com LQR terminal e refit externo com diagnóstico enumerativo. Mantém uma RPC de treino conjunto, distinto de crítico isolado e de refit assinado, sem trocar a matemática, criar capacidades a partir do DTO ou alterar o Automático. A execução positiva exige capacidades reais do domínio, RK4/VJP e MLP, preservando as exceções R-only e E-only. Diagnóstico por enumeração permanece seleção da ação após treino, sem crédito de inferência MLP no diagnóstico. O contador científico por etapa é distinto da telemetria física agregada do Worker: o probe de validação do professor após o ator pode aparecer na atribuição física do ator. Não se atribui artificialmente esse trabalho ao método principal.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | F7/Worker | Capacidade privada versionada a partir de ponte efetiva, PREPARE conservador, joint/train/refit assinados sem alterar DTO público. | CONFORME |
| 2 | Proveniência | Worker real | Contadores científicos por etapa e totais reconciliados estritamente nos braços; Python/Automático/legado comprovados como referência/fallback conforme perfil; físicos globais no mesmo RPC, sem atribuir professor ao ator. | CONFORME |
| 3 | Oráculo | F7/F9 | 162 casos de matriz (108 positivos, 54 negativos) mais 15 extras nomeados, 44 regressões históricas. Oráculo de corpus independente JOINT04 ainda separado. | CONFORME |
| 4 | Paridade | Chromium | 177 testemunhas reais passaram, incluindo principal e terminal quando devidos, ação pré-terminal e enumeração efetiva, critic snapshot, pesos/ações/trajetórias em tolerância original, cancelamento/retry e campos privados indevidos. | CONFORME |
| 5 | Ownership | F7 | Cinco arquivos F7 de ponte/testes; produto não foi alterado pela correção final exclusiva às duas testemunhas Python. | CONFORME |
| 6 | Gates | F7/F9 | Build oficial, 48 ativos, typecheck, TS177/177; comando normativo executado em shards serializados exatos + regressões44, predicado final merged literal, zero skip/error/failure. | CONFORME |
| 7 | Schema | Preservado | Capacidade/versão privadas e seletor público preservado, sem mudança publicamente incompatível ou promoção de Auto/rotas não suportadas. | CONFORME |
| 8 | Artefatos | Chromium real | Manifesto 48 ativos, pin exato, JUnit pseudônimo e recibo sanitizado. Rebase possui os mesmos cinco blobs e inputs científicos; prova real no candidato histórico explicitada. | CONFORME |
| 9 | Desempenho | N/A | Sem medida de speedup, perfil frio/memória, promoção Automático ou fechamento da fase. | N/A |
| 10 | Falhas/recuperação | Worker | Ausência seletiva de domínio/terminal/MLP/versão e 404, recusa de campo privado VALIDATION_ERROR ainda no build saudável, cancel/retry e snapshot sem política falsa. | CONFORME |

## Evidência e parecer

Patch V3 05bd54b7c07af052a11820b17b2c945769188878603b26d95b570bf6d1f8ac9b. Recibo F7 c512149982fc1d7e489888ec1c491c2e52adc10e3080145c385787abc28ac43c; manifest SHA-256 712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361, Worker 7958e38302241d1df1d2fcbd9faae3af4c81311f499dd9575b0095c905fe8b5f, Wasm e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d, wheel e785db8dcc37499077525c016449e8cc444408f4a04f78607f5dfd72ba49afbe. Cinco blobs exatos: bfc20bc33ef8318449cb81ed6d7a83af01929780, 2e34ddc5d86621affdabf87acb1b653a75973a3d, 8d068791df38de50c029adbea2e956c14211b762, 154d2d34ad013ab16883299061c5d68f41c100ca, 224ccead1b817b5e17cd09c7893c6274eb300a26. A F9 revalidou todos os 48 hashes e tamanhos, as listas exatas e os casos suplementares de Pyodide/WASM; não se usa Node como prova do navegador real.

Prova real no objeto diagnóstico eb31be3c13f53fe529893b199fa76604aaa63302, árvore ab6ef9a7a9a6abc2b493cdac57e9fe9e4fc0460b, pai f589b6fc8c3b139c210ccf51e9fd331d00e4ebda. Workflow manual read-only disparado na revisão e3219bd276ea393b701b71a52325fda178027593, blob a1166dcd9d66ea189f52600be6fb10b652e05196 e SHA256 8852e6d09c17660c4e3bfa12ca3c91d5c906d07cdf2e2fef2ca391c1c00b631e. Run [51055031545](https://github.com/kozttah/ControlLab_Web/actions/runs/51055031545) job 157636557518 COMPLETED SUCCESS. Recibo sanitizado 17547676139, 20.190 bytes, SHA-256 4f4a4d2c337ab66fcd70c67f958559776825ace8b987f02475167a2db39dcb90. Literal normativo SHA-256 1e2ef67ad505055f2686bc55cef4c9089e3f3b17654020e23d0b055ccdcd2246. Exatos old 44/44 e partes joint-actor 54/54, joint-enum 54/54, refit-enum 54/54 e extras 15/15, status completo e rc0 em todas. XML combinada 177/177, SHA 28c8ffebef1548f2a2db4e03fbc75eae8aea1b7b3bc6f8fa61df5587e439a3a6; zero failure/error/skip. A F9 independente recomputou pseudônimos, união disjunta das listas mandatórias, hashes dos recibos e manifesto byte a byte, sem acesso a dados brutos. O diagnóstico serial executou o mesmo trabalho numérico e o predicado exato final, sem reduzir casos.

Rebase científico de integração 609d18e084ece04d0ec605d4c2ff516f8629921f, árvore f87b375e027f4b3c7d438e119e3088371e145986, pai 2f22fd2bb048f49c48a3df4d65481ddc8a7b5af8. A F9 confirmou f589→2f22 apenas três commits de dois arquivos de workflow diagnóstico, e 2f22→609d apenas os mesmos cinco blobs F7; o manifesto não depende do SHA do commit nem de workflows, portanto os inputs científicos e do build são idênticos. Não se afirma reexecutar o Worker na SHA de rebase. CI padrão e integridade da preview permanecem verificações próprias.

Parecer F9: accepted exclusivamente no escopo funcional JOINT-03 do Worker real, 2026-12-22 UTC, relacionado ao rebase cientificamente equivalente. JOINT-04 exige 179 testemunhas/corpus e oráculos independentes, ainda pendente, assim como COV15/MAX20/Auto/performance.
