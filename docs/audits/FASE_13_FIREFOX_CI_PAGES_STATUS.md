# Fase 13 — diagnóstico Firefox, gates A–G e identidade da prévia pública

**Parecer factual F9, 23/12/2026.** Evidência diagnóstica e estado observado; não altera produto, aceites, governança ou Automático.

## 1. Diagnóstico Firefox na revisão atual

O run [51229860666](https://github.com/kozttah/ControlLab_Web/actions/runs/51229860666), tentativa 1, concluiu com sucesso em main `8b4eed0b0e538bfa35301bd967c05daafd4dd738`. O workflow `.github/workflows/e-firefox-current-sanitized.yml` tem blob `10212fb264a23b1d7815b1629e7ca2e44a7bbad9` e SHA-256 `31dd31322fd38e588d8f49c52a8ede76fe7ec16d98ffc5bdb40e3e76de56f09a`. A execução fixou fonte `9930311bce0fe8072ef4517ce77a9a8b2da6557d`, árvore `bae827b0e395c67ee7a2cc1445b5a4277e42aa87`, patch observador opt-in SHA-256 `ff4384978a728b94d0abaf481d20444f7e6dde04cf000f4c47b35e1eb8b279c0`, pós-imagem do teste SHA-256 `c9aca012f5af5d035a37b5e24a528ff25ff937488e4d41e7b0560139088febe1` e manifesto do produto `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361`. O patch altera apenas observação e mantém original o trabalho numérico, os dois tamanhos de tela e os prazos. O workflow verifica o manifesto antes e depois; não modifica o CI habitual.

Artefato 17621611438, ZIP de 2.690 bytes, SHA-256 `ab1bb229de4ccbc6d8ed24c637cfede0cc50e75aee6e8efd2dbdbd6d39b4d0ee`, igual ao digest informado pelo GitHub. Contém exclusivamente `public-firefox-diagnostic.json`, CRC conforme; recibo SHA-256 `6c6821c2a89009158eceb0f1c6943acf7229b20433eb42f2f8752a53092a2a01`, JSON sem chaves duplicadas. Pins confirmados. Chromium E, Firefox Service Worker e teste harmônico Firefox retornaram código 0.

| Largura | Resultado do teste | Eventos | Chamadas RPC com resposta | Init OK (s desde início da observação) | Primeira resposta prepare (s) | bench_complete (s) |
|---|---|---:|---:|---:|---:|---:|
| 1180 | PASS | 129 | 17 | 24,135 | 26,866 | 29,545 |
| 390 | PASS | 129 | 17 | 24,005 | 26,745 | 29,570 |

Nenhum truncamento; ambos tiveram dois downloads e importação completos, além de respostas esperadas de sucesso, aviso, inconclusão e recusas tipadas VALIDATION_ERROR e RESOURCE_LIMIT nos negativos do próprio teste. São **2/2 casos e 34 chamadas RPC registradas**, não 34 novos testes científicos nem uma medição de desempenho. Os tempos são do relógio de observação local e não comparação pareada entre motores. Os resultados mostram que a falha anterior não se reproduziu nesta execução de diagnóstico com observador. Não estabelecem causa, correção de produto, estabilidade em todos os ambientes ou aceite de pacote.

## 2. CI habitual e tentativas Pages

Os runs A–G [51220142188](https://github.com/kozttah/ControlLab_Web/actions/runs/51220142188), [51220238920](https://github.com/kozttah/ControlLab_Web/actions/runs/51220238920) e [51225544157](https://github.com/kozttah/ControlLab_Web/actions/runs/51225544157) completaram 7/8 jobs, com falha na etapa Harmonic optimal-control bench in Firefox do job E. Depois, [51229559505](https://github.com/kozttah/ControlLab_Web/actions/runs/51229559505) (main `4f674b3`) e [51229803220](https://github.com/kozttah/ControlLab_Web/actions/runs/51229803220) (main `8b4eed0`) completaram 8/8 jobs do CI padrão, sem alteração daquela etapa. Os históricos de falha são preservados; não se atribui causalidade ao diagnóstico.

No publicador Pages, [51237183289](https://github.com/kozttah/ControlLab_Web/actions/runs/51237183289), head `8b4eed0`, falhou em Publish após verificação da origem, download dos bytes testados, montagem, reconferência do head, configuração e upload. Verificação da identidade ao vivo foi pulada. O posterior [51238078637](https://github.com/kozttah/ControlLab_Web/actions/runs/51238078637), também em `8b4eed0`, terminou success administrativo: download, montagem, upload, Publish e verificação ao vivo foram todos pulados. Logo não se atribui deploy novo a nenhum dos dois. CI verde não é sinônimo de publicação.

## 3. Identidade pública observada, sem extrapolação

O Maestro acessou pelo navegador [pages-channels.json](https://kozttah.github.io/ControlLab_Web/pages-channels.json) e [manifesto da preview](https://kozttah.github.io/ControlLab_Web/preview/release-manifest.json). O índice público indicava preview commit `d441d2c7d4ad43f76dbb238db9263e31b1690ee9`, com manifesto SHA-256 `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361`; stable commit `42a0811792c3f160f73b42e14dbf6de52f88e591` e manifesto de prefixo `2bc6a2f9`. A preview retornou manifesto declarando 48 ativos. Os três ativos essenciais abaixo conferem, em identidade declarada e tamanho, com o manifesto do run Full45 (artefato 17618282538). A F9 verificou separadamente a referência no ZIP Full45; as observações públicas do navegador foram fornecidas pelo Maestro.

| Ativo | Bytes | SHA-256 declarado |
|---|---:|---|
| `worker/pyodide_worker.js` | 265312 | `7958e38302241d1df1d2fcbd9faae3af4c81311f499dd9575b0095c905fe8b5f` |
| `wasm/optimal_control_rust.wasm` | 171865 | `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d` |
| `wheels/control_lab-1.0.0-py3-none-any.whl` | 888811 | `e785db8dcc37499077525c016449e8cc444408f4a04f78607f5dfd72ba49afbe` |

**Disposição:** a identidade declarada do produto já servido coincide com a referência científica Full45. Não foi verificado byte a byte o conteúdo dos três ativos ao vivo, nem demonstrado que o último commit main foi publicado. Não afirmar deploy recente, promover perfis de motor ou encerrar COV15/MAX com esta evidência. Manter stable intacta e preservar o CI padrão; qualquer nova publicação deve atender o procedimento dos canais e a verificação ao vivo, sem reprocessar stable.
