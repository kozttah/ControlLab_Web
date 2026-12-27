# Parecer independente F9 — WP-P13-WG-RVTPH03-F9-PACKAGE-GATE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato e API | Sim | Entrada portátil privada, servidor localhost stdlib, mesma fixture Q01 e RVT; abertura e primeira tripla observacional, sem produto. | CONFORME |
| 2 | Status e proveniência | Sim | Manifest33/pin e 34/34 blobs remotos, source/tree/workflow, release e 63 assets, dois ZIPs CRC/SHA, recusa software explícita. | CONFORME |
| 3 | Testes prévios | Sim | 23/23 contrato e Node2/2, preflight Pyodide real com cleanup corrigido e double observer lean; typecheck, format, governance e build RC0. | CONFORME |
| 4 | Confronto independente | Sim, engenharia | Run 52105383311 success, Worker real software stock u2 e recusa física; dois comparadores Q01 Python/Rust efetivos completos, qualidade FP64. | CONFORME |
| 5 | Ownership e source | Sim | PH01/PH02 independentes aceitos, PH03 paths autorizados, V2 narrow pre-dispatch correction; história intocada. | CONFORME |
| 6 | CPython/Pyodide/WASM | Sim | Chromium/Worker reais, Pyodide e Rust/WASM release verificada; work principal, provenance hybrid e parity FP64 observados pelo gate. | CONFORME |
| 7 | Schema público | N/A | Q01 private original envelope, package sem public/Auto; primeira tripla sem qualificação. | N/A |
| 8 | Evidências | Sim | Artifact 17974537510, inner ZIP byte-exato, browser-status complete_engineering, teste local independente do servidor portable real. | CONFORME |
| 9 | Classificação | Sim | Software recusado como hardware; piloto não qualifica físico; sem qualificação de ganho/RAM/ator. | CONFORME |
| 10 | Limitações/falhas | Sim | V1 preflight negativo preservado sem dispatch; V2 correção sem mudança matemática; não há medição física ou raw receipts novos; PH04 separado. | CONFORME |

## 5. Revisão independente
- Revisor independente: F9 integração/QA, não implementadora F1/F6/F7.
- Commit SHA auditado: e22c62057ab632d5f8aa863d500f02673bd5fc7b
- Tree auditada: 63f43493d90607d0faecac59a999579cf04b37f1
- Data (UTC): 2026-12-27.
- Veredito F9: accepted
- Escopo: pacote portátil experimental essencial de benchmark Q01, engenharia e identidade Worker/browser, software WebGPU stock lean u2, recusa física em software, comparadores Python/Rust-WASM Q01 reais (critic only) e avaliação externa FP64. Primeiro teste físico do coordenador será somente observacional. Não medição física, ganho comprovado, Q01 física auditada, RAM física, aceite PH04, Auto, produto, ator, EPI/MEPI, stable ou garantia geral.

## Identidade e correção prospectiva de preflight

V1 source-only 23d2ec533d87b7815c5552f864c57f124d0db7a0/tree1a3f97cd41c4e71f1802f0bb6d952576950bd022 manifest ab29d55d5d6fb7fa5308989fce7c00effd3c3fec3059de0fffd1b484782ad17f nunca lançado. Seam Node/Pyodide pinado real do Worker Python reproduziu KeyError `_cl_meshless_bridge` após treino: py.globals.delete lança para chave ausente e o braço Python não cria globais Rust. Replay diagnóstico e teste independente de API confirmaram causa. V2 somente quatro paths (worker guarda existência antes de delete, regressão, prereg e manifest), sem mudar treinamento, fixture, timeout, critérios ou workflow. Node-Pyodide real boot adaptado repetiu seam inteira: 40/81/960/66.816/469.422, checkpoint b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210 igual PH02 Pyodide, cleanup true, snapshot recuperado e qualidade quatro starts aceita em plumbing de alias de CPU (não GPU/Rust real). Log privado SHA8178e388206ed86f4c1b190005f21b8ce41306f1ecc54af4e1ec79c81a89dd85. V1 negativo preservado, não conta como run.

Manifest33 SHA256 0536a4345ad9ebc1923cc589a315f184ac06e6297f83b06e62ce9e1e9f1379d0; F9 remote pre-dispatch 34/34 blobs (manifest +33 fontes) iguais ao candidato, main idêntica e stable42a0811792c3f160f73b42e14dbf6de52f88e591 idêntica. Workflow wg-rvt-physical-package.yml SHA c48b25dfa4633be2db2e23b15c557885e6dc91b789f217e7a7ffcfac6cf8c057. PH01 b4a73282b37c7d788ccc0dc66b8842d50076d2bd e PH02 9cd7bd258898fb0ca7e2449bc397da435af9db4f aceitos, RVT05 c5d0d9e43f143ee723da43bed1c927dc53aab41c aceito no escopo histórico software; PH03 e PH04 pending no dispatch. Manifest histórico RVT05 bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6 intocado.

Literal local root 23/23 contrato (inclui 17 adversários de receipt e cleanup), Node2/2; Ruff estrito446 e 1.982 blocos de dívida histórico/141 arquivos preservados; governance404/447/33. Browser sem env skip explícito só para suíte geral; gate real com RVTPH_PACKAGE e browser-status completo obrigatórios sem skip. Quatro entradas esbuild pass, sessão stock exatamente 19c2f744a74acca339210cbd8c0844e3ac6bc53af782e3728a902ecc17ea6e42. Preflight lean F1 real Pyodide + lifecycle double (não matemática): ring u2 três fronteiras, 250 dispatch/91 submits/103 copies (2.978.164B)/18 maps (35.920B),20 teacher chunks/48 clocks/2 packs,21 buffers+1 device cleanup/zero proxies/sessões. Verificador deriva stock por única guarda no loop de readback diagnóstico. Não inferir native math do double.

## Actual CI e gate literal

Uma execução manual attempt1 run52105383311, workflow470264015, job161115829049 package, branch/main e exact candidate. F9 monitorou queued → in_progress → complete success. Todas etapas reportadas success, inclusive Verify candidate, package and real dedicated software Worker e upload-artifact. Sem duplicação, skip, retry ou downgrade. CI verifica source/tree/ancestor/workflow/manifest/estados, locked Python3.12.14, Node24.22.1, Chromium151.0.7922.34, Rust1.100.1/wasm32, governance/format/Ruff, e literal:

```sh
python -m pytest -q tests/performance/webgpu_rvt_physical/test_contract.py && node --test tests/performance/webgpu_rvt_physical/test_observer.mjs && npm --prefix web run typecheck && npm --prefix web run build && python scripts/build_release.py --verify && python tests/performance/webgpu_rvt_physical/pack.py --root . --output /tmp/rvtphys.zip && RVTPH_PACKAGE=/tmp/rvtphys.zip python -m pytest -q tests/performance/webgpu_rvt_physical/test_browser.py
```

Teste real exige:
- Extração íntegra e servidor stdlib secure loopback; Chromium151 flags SwiftShader exclusivamente smoke CI. UI real tenta abertura física e recebe software_refused, botão tripla desabilitado, JSON opening_failed sem braços/qualidade. Bundle usuário não injeta flags CI.
- Mesmo pacote/Worker dedicado real, stock software ring0 u2 lean sem onBoundary: 20 teacher chunks,48 passos Adam,18 maps,zero diagnostic reads e cleanup true; verificador nativo derivado confere sequência/shape/bytes/roster/passes, e checks internos exigem 2 updates/4.800 origins/33.600 candidatos e fresh final teacher. Não hardware.
- Braços CPU Q01 completos no mesmo pacote/Worker: Python e Rust efetivo/hybrid, ambos 40 atualizações,81 teachers,960 clocks,66.816 origens,469.422 candidatos;1534/96 ativos e train final fresco. Contrato F6 exige rust_greedy_candidates/rust_vi_rows/rust_vi_compose_rows=469.422, rust_actor_vjp_rows=rust_saved_rk4_rows>0, zero fallback, bridge greedy/retained forward/reverse e runtime native counts >0, actor stage vazio. A execução Rust é efetiva main teacher, não capability isolada; não afirmar números não retidos. Paridade final CPU/Rust FP64 allclose atol1e-10/rtol1e-8 e qualidade Q01 Rust accepted em quatro starts, zero-control não trivial. Alias dos pesos Python para o terceiro nome WebGPU somente testa plumbing da qualidade; não crédito de treinamento WebGPU Q01 novo ou física.
- Browser-status complete_engineering gravado após todos asserts; workflow exige o arquivo exato antes de publicar. Logs privados/arrays descartados. Evidência de execução é literal pinado RC0 em Worker real; não fingir rederivar arrays ou tempos que não existem em receipt.

## Artefato verificado independentemente

Artifact ID17974537510, nome wg-rvt-physical-package-52105383311-1; outer ZIP 26.255.976B SHA e3c1dd2fea5adca0c7c8c58e6c909abd4900831b23340ad2c1bc9cf29aa517af igual digest GitHub, CRC íntegro, somente quatro nomes e extração byte a byte. status.json792B SHA7373437f04d8f1c2547b419fedb2cd78c282a7d1d6f6f7c0cb6bd9c2b08b55c9; browser-status.json51B SHA912c8c4fc9dd3a409542d199ee04d29ec460bc8b7a1d49df77aa60ab3a4d358d. Status complete success true, engineering_only, physical false, qualification false, source/tree/manifest exatos.

**Inner rvtphys.zip: 26.290.884B SHA256 57ee77af863f5f5be8b92c60a7acfca11435b45e35c78bf9b6eb078403a9d348**, CRC íntegro, 64 arquivos (63 assets + bundle-manifest), sem duplicatas/escape; bundle-manifest9.506B SHA67e60ffc7b1103ba421d6a25a9e9c46dfd85a242d2901668e9d8f44bfc132fc5 byte idêntico dentro/fora. Release manifest SHA c052e07209e0144bfc05002989149306ff9c53aa152f83459d12ee3940406453, todos49 release assets (incluindo binário Rust WASM real, Pyodide e wheel) roster/size/SHA conferidos. Independent F9 verificou todos os 63 assets, exact session bundle 19c2f744..., F6 wheel fonte SHA2afe4e9769d0cf9fe8dffa852b8d80efef7c64949a8e6025463bee943ab53b89, Worker.js/app/server/observer/HTML/instruções byte a byte prospectivos. Fixture seed0 raw bridge e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e; typed a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e e 40/66.816/469.422/reserva modelada71.437.752B intactos.

F9 independentemente extraiu inner ZIP real e iniciou serve.py stdlib em 127.0.0.1: index, COOP same-origin/COEP require-corp, fixture, WASM magic header+MIME application/wasm e rejeição path não manifestado verificados; limpeza. Verificador de artefato independente local SHA4409d27a7650eb0143d78dd198833541dd3565dc692fedf0327de76a1cb28ad0. Nenhuma medição física foi realizada.

## Disposição

PH03 aceita entrega desse inner ZIP específico. Extrair, Terminal na pasta, python3 serve.py (Windows py -3 serve.py), Chrome ou Edge em http://127.0.0.1:8765/, confirmar computador físico, abertura, depois tripla Q01 u40 com qualidade. Baixar JSON e informar dispositivo/navegador; se falhar, enviar JSON sem repetir seletivamente. Classificação adapter é candidata, atestação externa necessária; primeiro teste físico é observação, não speed qualification. PH04 permanece PENDING e exige auditoria integral same-device e cinco rodadas aquecidas pré-especificadas, além de hardware e qualidade. Não exigir cinco rodadas para entregar o piloto. Não alterar stable, produto, Auto, EPI/MEPI ou ator.

