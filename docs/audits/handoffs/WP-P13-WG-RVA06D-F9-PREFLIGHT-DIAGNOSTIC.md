# Parecer independente F9 — WP-P13-WG-RVA06D-F9-PREFLIGHT-DIAGNOSTIC

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Novo diagnóstico privado pré-nativo, checkout A2 exato e roster de comandos limitado; sem novo contrato público ou engine. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Receipt exato de etapas, RC, Git HEAD/tree/clean, classe de erro sanitizada; localizou prefixo literal F1, não resultado de treino. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Preregistro prospectivo e cinco testes offline parser/roster/receipt antes de dispatch; não executam Worker. | CONFORME |
| 4 | Confronto independente | Sim no escopo diagnóstico | F9 conferiu source pin, GitHub run/job/artifact, ZIP/receipt SHA256 byte a byte, reexecutou validator e verificações de identidade/Git por etapa. | CONFORME |
| 5 | Ownership e expected values | Sim | Quatro novos arquivos F9 e uma linha WP aditiva, sem alteração de qualquer código científico, A2 ou manifests históricos; expected roster derivado literalmente de PROJECT_STATE A2. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim no escopo pré-nativo | CPython CI real, locks e prefixo exatos; browser apenas instalado, zero launch/Worker/GPU/legacy/composto/treino. | CONFORME |
| 7 | Versão e migração de schema | Sim | Receipt privado versionado e sanitizado, sem schema ou motor do produto modificado. | CONFORME |
| 8 | Evidências e resultados | Sim | Commit/tree/5 blobs, run e artifact exatos, recibo e literal offline detalhados abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Engenharia de diagnóstico apenas; job failure é resultado informativo e não aprovação de RVA06. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A1 format e A2 literal negativos preservados; diagnóstico reproduz literal-f1 ValidationError porém não identifica nodeid/causa específica da exceção; A3 ainda não autorizado. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: b9037f1e82efc9bfed6ac94c46f984f66f97153d
- Tree auditada: 5a2c47c65547a2bb25ecd5346bca9f18903dd5d1
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: exclusivamente engenharia de diagnóstico pré-nativo RVA06D, uma execução fixa que reproduz a falha do prefixo A2 na etapa literal-f1. Abrange evidência de estágio e tipo de erro, não fix científico, não aceitação RVA05/RVA06, não A3, não hardware/Auto/PH04/R80/produto.

## Identidade, origem e literal

Main pré-diagnóstico RVA06 A2 = 012c65fc9305c7529648966936c7e0ef7b3e04c1, tree e0336561a2cfdb5cf6ac516310f85fc34805d1c3, manifesto162 SHA256 1896277f98454a00e692edb0ded0c4eda205addf49e3033cd5b9a786f156ae16. A2 run52123757024, job161174383763, result failure, artifact17981523500 189B SHA256 a4f185a8fa7ca6e071cd3927e25e6b93d82a7e4f299d52370509c2f38d4e95aa, somente status literal RC1, nenhum receipt legacy/composto. A1 run52122731677 falhou format, artifact17981826450 188B SHAaefd5c3243d69ca7ea766ab317a631e7868c46cc7721dfa21be65f0828f5c917. Ambas tentativas históricas preservadas, nenhum aceite científico derivado.

F9 verificou independentemente main do candidato diagnóstico e stable42a0811792c3f160f73b42e14dbf6de52f88e591; diff A2→b9037f1e exatamente 1 commit/4 adições + PROJECT_STATE 24 linhas aditivas. 5/5 blobs remotos conferidos com candidato local exato; novo PROJECT_STATE blob345d464e561cc8d36a3b43cd4da5f8e189b925be JSON igual ao draft (456 WPs/410 aceitos/33 corretivos, todos os anteriores inalterados). Nenhum arquivo A2 modificado ou manifesto reescrito.
- Workflow .github/workflows/wg-rva-compose-preflight-diagnostic.yml blob5a9df8e0dce853f152f2209de1b7afb0a7f2093d SHA4b6ea55e6a60624c3b30458b78ceae7a43d6e9cc14451d05db43f21e43d2a5f2.
- PREREG.md blob5aa252e38b83d19293a08575b330bbeb6c5b5ff1 SHA d72a3936fb9c82a19fe71d5cb9883b71b73bfd379c9b178d0fbfa47aa560386d.
- preflight_diagnostic.py blob72e3d6f9fbbcfe351c416b37620bf2723f5b0c1b SHA 2cfdb02fd8618416e4392a9a0db98777508e35cf87835c08efb4aed546d28d8e.
- test_preflight_diagnostic.py blob7a33513f2b6dbde89a3cafa50de5303b3579c8fa SHA80c03cae5cefed5aa9b5badbf289c4861646085e0151aa3f686ccaaac417361d.

Literal do WP:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/performance/webgpu_rva_actor_compose/preflight_diagnostic/test_preflight_diagnostic.py && python tests/performance/webgpu_rva_actor_compose/preflight_diagnostic/preflight_diagnostic.py --validate-receipt /tmp/rva06-preflight-diag.json
```
Root preflight exato RC0 governança456/410/33, format463 strict, Ruff e testes5/5. F9 executou 5/5 parser/fixture no candidato isolado, Ruff com pyproject exato, Bash syntax do workflow. Após a execução, F9 reexecutou validator exato sobre o receipt baixado independentemente, RC0, scope=pre_native_diagnostic_only, stage literal-f1, reproduced=true; verificação adicional independente de todas identidades Git e 162 paths. Caminho local de recibo reservado ao reenactment do literal pelo Maestro; receipt sanitizado como evidência de auditoria, não dados de treino.

## Execução única e resultado concreto

[Run 52126406630](https://github.com/kozttah/ControlLab_Web/actions/runs/52126406630), job161182913992 pre-native, tentativa única, checkout A2 fixo (não HEAD do diagnóstico), script recuperado do GitHub SHA b9037f1e e hash conferido. Setup Node24.22.1, Python3.12.14, RUSTUP_TOOLCHAIN1.100.1, OPENBLAS_NUM_THREADS=OMP_NUM_THREADS=1, mesmas dependências e comandos, max90min. Job failure RC1 é o resultado esperado quando uma falha é reproduzida, não falha de engenharia do diagnóstico. Upload success. Artifact17983495386, ZIP752B SHA256 4414c74345bd152be214871f4b8b1f9352d8c378e996b4afdce42b9deef1a57e verificado por metadata/log e download independente. Exclusivamente receipt.json, 3353B SHA256 8ac44d5c3db21c7c314de6bf8e5b5df3a840d1bd94ed72b8fc185670c22d8e14. Script SHA exact2cfdb02f…; source commit/tree/manifest exatos acima. Todos steps executados com HEAD/tree match true, tracked_clean true, tracked_changed 0, 162 pins. Roster ordenado, sem extra command de treino. Sem raw logs, URLs, paths locais, arrays, tokens, credenciais ou polí­tica.

| Etapa | RC | Observação |
|---|---:|---|
| source-precheck | 0 | 162 SHA paths exatos, Git clean |
| dependencies | 0 | 23.837 s |
| browser-install | 0 | 19.918 s, somente instalação |
| rustup | 0 | 9.675 s |
| npm-ci | 0 | 0.824 s |
| governance | 0 | 0.212 s |
| format | 0 | 0.678 s |
| lint | 0 | 0.034 s |
| test-fixtures | 0 | 2.388 s |
| literal-governance | 0 | 0.218 s |
| literal-format | 0 | 0.350 s |
| **literal-f1** | **1** | **105.261 s; exception_classes=[ValidationError]** |

Receipt status success=false, stage=literal-f1. Os campos failed_test_ids, http_status, rust_error_codes e kinds são vazios. Este é o primeiro comando de testes F1 do literal ("python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_compose_session.py tests/unit/f1/test_optimal_webgpu_rva_session.py"). Os passos seguintes não executaram: literal-old-node, literal-typecheck, literal-new-node, literal-build e source-verify-only. **native_calls=legacy_calls=composed_calls=0**. A hipótese antiga de falha específica build/Git pós-build não é suportada por este diagnóstico, pois a execução parou antes. A classe ValidationError e a ausência de nodeid apontam à fixture ou erro de execução Python; não há detalhe suficiente para declarar qual teste/condição efetivamente falhou. Não apresentar hipótese de hash CPython/BLAS como fato até confirmação independente.

No espelho root, o mesmo prefixo F1 143/143, Node antigo79/79, typecheck e Node novo51/51 passaram, build local incompleto por ausência de cargo; isso não substitui o resultado CI real. Push CI E/G build e C Web contracts passaram no source A2 (toolchain default) em runs separados; não são crédito RVA06. F1 acionada para localizar causa específica, inclusive fixtures que chamam stock CPython train e allowlist de critic hash; a falha de CI precisa de reprodução concreta ou evidência segura, não relaxamento de fingerprint, tolerância ou gate. Não há autorização para outro diagnóstico repetitivo ou A3 cego.

## Disposição

Aceite independente RVA06D limitado à engenharia de localização **pré-nativa**, não ao sucesso científico. O resultado reproduz a etapa bloqueadora A2 literal-f1, mas a raiz de ValidationError permanece a identificar. RVA05/RVA06 continuam PENDING; A1/A2 negativos imutáveis, uma última tentativa A3 disponível somente após causa concreta/correção prospectiva e GO independente em fonte exata. O diagnóstico separado não executou nem consumiu A3. Nenhum retry, retune, extensão temporal, qualidade, hardware, Auto, PH04, R80, stable ou produto. Preservar todos aceites históricos.
