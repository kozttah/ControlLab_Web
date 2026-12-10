# Parecer independente da F9 — candidato à edição didática estável

Revisão: 10/12/2026. Este parecer avalia o candidato, com a promoção e a verificação do GitHub Pages registradas separadamente.

**Veredito da validação independente:** `accepted` para o recorte didático do candidato nos ensaios independentes concluídos. A deliberação de promoção fica condicionada ao aceite do CI completo no SHA avaliado, à decisão do mantenedor e às verificações de publicação deste parecer.

| Identidade | Valor |
| --- | --- |
| Revisão do candidato no GitHub | [`cef64863b2444d09c5bb042bcf754080f2be8bfa`](https://github.com/kozttah/ControlLab_Web/commit/cef64863b2444d09c5bb042bcf754080f2be8bfa) |
| Árvore Git conferida no objeto remoto | `1dc21f5ae92f30de5a0461dcbddec6bd895748cf` |
| Revisão local usada na montagem | `5c26b4014ba2593dc3a5e2aa959d040b9acacf6e`, com a mesma árvore Git |
| Manifesto do artefato testado | SHA-256 `7eea3b87138e8ba9dbbc0859b1b99cfdbb4a867c4aac4ef4c623930834fde072`, 46 ativos |
| Binário Pyodide Wasm | SHA-256 `f7fefe563134714a17abd65516d94960e8dbd96fe6778a7a842947fc9686b3a1` |
| Wheel ControlLab | SHA-256 `d8edd0461574182583984d4666a17a87e2878b99b3e79b93baff0810bfd8ac76` |

## Verificação independente

- A F9 usou uma cópia isolada da árvore e do artefato identificados acima. `python scripts/build_release.py --verify` conferiu os 46 ativos. `python scripts/project_governance.py` confirmou 187 dos 200 pacotes aceitos e preservou os aceites de G-0A a G-0D. `python scripts/verify_fixtures.py` validou 13 schemas, sete fixtures com SHA-256 e quatro exemplos. Em CPython 3.12.16, 39 testes passaram em `tests/oracles/test_phase17_contracts.py`, `tests/unit/f1/test_phase12_pdc_pvm_export.py` e `tests/oracles/test_build_pipeline.py`.
- Em 390 × 844, a abertura do `index.html` sob o subcaminho `/ControlLab_Web/` exibiu o link focável **Status da edição**, com destino idêntico ao `release_status_url` do manifesto. Chromium 158.0.8127.0 e Firefox 153.0 chegaram a **Motor: ready | Pyodide/Wasm**, com Worker real e sem requisições a outros domínios durante a inicialização. O manifesto informa `web_maturity: external`, mantém atestação F9 externa e omite aprovação embutida. Os selos Beta de sintonia PI/PID e síntese direta, inspeção de malha e comparação de controladores continuam visíveis nos respectivos perfis.
- Chromium e Firefox passaram cada um em 11 casos E2E e três casos Wasm, sem falhas, erros ou skips. Os E2E das Fases 12, 15, 16 e 17 cobriram composição e simulação TS/PDC com observador e rejeição fora do setor, sintonia e inspeção SISO, A/B contínuo e discreto, exportação passiva `.pvm` e reabertura/replay `.ctrlab`. Os três casos Wasm exercitaram CARE 12×3, solução SDP nativa com rotas offline e execução A/B com isolamento e cancelamento. No caso do PI contínuo, a saída do simulador externo diferiu em no máximo `5,96×10⁻¹⁰` da solução analítica em ambos navegadores, dentro da tolerância `3×10⁻⁸`.
- O runtime local exercitado foi Pyodide 0.27.5, NumPy 2.0.2 e SciPy 1.14.1, com RPC 1.0, UI e wheel 1.0.0 e contêiner `.ctrlab` 1.0.x. O teste de interoperabilidade executou o arquivo gerado pelo aplicativo com as versões PathView 0.21.0 e PathSim 0.31.0. A comparação com a edição original confirmou que a mudança de hash do wheel se limita a `METADATA` e `RECORD` derivados da documentação, com os módulos Python byte a byte idênticos.
- O [job G do run 48579581947](https://github.com/kozttah/ControlLab_Web/actions/runs/48579581947) gerou o [artefato 16421750921](https://github.com/kozttah/ControlLab_Web/actions/runs/48579581947/artifacts/16421750921), ZIP SHA-256 `8c0f6e68326c2e658e8e7ab43e79e1fbecf9a59580d3f2a5d8eea36a63563539`. A F9 abriu esse ZIP, validou o inventário e comparou o manifesto e os 46 ativos byte a byte com a cópia usada nos testes. Ao fechar esta revisão, A, ambos os perfis B, C, D e F estavam verdes. A conclusão de E e G permanecia em execução. O run é da branch de release e a publicação H na `main` exige evidência própria.

## Checklist de handoff do Apêndice E

| Item | Verificação no escopo submetido |
| --- | --- |
| 1. Contrato e consumidores | Schemas e fixtures passaram. As jornadas exercitaram a UI e o Worker real. |
| 2. Estado, diagnóstico e proveniência | Comparação A/B preservou a revisão da planta, os resultados e a reexecução. As entradas incompatíveis nas jornadas foram rejeitadas. |
| 3. Teste analítico | Resposta exponencial no SISO contínuo, recorrência explícita do PI discreto e referência independente de regulação setorial. |
| 4. Confronto independente | Oráculos versionados e execução externa do `.pvm` do PI contínuo confrontada com solução analítica. |
| 5. Ownership e tolerâncias | Revisão executada em cópia isolada. Nenhuma tolerância científica, fixture ou valor esperado foi corrigido para acomodar resultados. |
| 6. CPython e Pyodide | Ensaios locais CPython e navegadores com versões fixadas no escopo. |
| 7. Schema e migração | Nenhum schema de projeto mudou. Reabertura e replay em sessão nova foram exercitados no recorte. |
| 8. Logs e artefatos | Árvore Git, manifesto, hashes do runtime e execução CI registrados com revisões identificadas. |
| 9. Classificação de maturidade | A UI distingue prontidão do motor e edição pública. Os rótulos específicos de maturidade não recebem promoção por consequência do aceite da edição. |
| 10. Limitações e diagnósticos | SISO A/B contínuo sem saturação, discreto de taxa única e regulação TS/PDC setorial nominal nos roteiros auditados. O acesso offline depende de provisionamento. |

## Publicação e escopo

O [recorte submetido](./ControlLab_Web_Edicao_Estavel_Candidata.md) cobre os roteiros SISO contínuo e discreto de taxa única, regulação TS/PDC setorial com observador, persistência, replay e exportação oficial nos casos verificados. O aceite da edição didática atesta esses roteiros e ambientes. Ele preserva a maturidade indicada por método, inclusive Beta em operações de sintonia, inspeção e comparação; disponibilizar as sete bancadas também não implica estender o aceite às operações fora da matriz.

Antes da publicação estável, registrar no próprio release a revisão, o manifesto, o recorte, as versões efetivamente ensaiadas e o parecer da F9. O link **Status da edição** abre um índice, de modo que o registro precisa identificar explicitamente a edição daquele artefato pelo SHA e pelo manifesto, inclusive se o usuário estiver com uma instalação armazenada localmente. Preservar a tag [`v1.0.0`](https://github.com/kozttah/ControlLab_Web/releases/tag/v1.0.0) e seu manifesto como identificação da pré-release original.

O README e as capturas atuais descrevem o Beta durante a validação. Na publicação, o registro editorial e os pontos de entrada públicos precisam distinguir esse contexto histórico da edição publicada. Se uma edição de texto acionar nova montagem, conferir o manifesto real da nova saída antes de associá-la a este parecer. Em particular, alterar o README muda metadados do wheel. Nenhum artefato com hash diferente pode ser apresentado como idêntico ao acima.

A promoção depende da decisão do mantenedor. O job H publica pela `main` e deve empregar o artefato verificado. Depois da publicação, registrar SHA servido, comparar o manifesto real do Pages e repetir os roteiros principais no endereço público. Este parecer não certifica uma publicação estável nem uma rodada em aparelho físico ou com participantes externos. A matriz de evidência segue [CL-DIR-001 §§ 13.11, 14.1–14.2, 15.2–15.4 e Apêndice E](../../ControlLab_Web_Documento_Diretor_v1.0.md).
## Adendo F9 — fixture da regressão de atualização offline

Revisão: 10/12/2026. O GitHub confirma que [`4d64c307c58b3a6d4534f02c3afb6a01bf25bc1e`](https://github.com/kozttah/ControlLab_Web/commit/4d64c307c58b3a6d4534f02c3afb6a01bf25bc1e), árvore `654dc893d97307b33511b4d4e63d5a54e39706d5`, descende diretamente de `cef64863b2444d09c5bb042bcf754080f2be8bfa`. A única mudança é incluir `PROJECT_STATE.json` entre as cópias feitas pela fixture `releases` de `tests/e2e/test_sw_release_update.py`. O teste passa a fornecer à montagem temporária a configuração que já existe na montagem de produção. O código distribuído, a matriz de suporte e as asserções de atualização offline permanecem os mesmos.

A F9 comparou o [ZIP do job G corrigido](https://github.com/kozttah/ControlLab_Web/actions/runs/48581634006/artifacts/16422029148), SHA-256 `0955be338fcb79f46e4daa744a386a4b08f7ab1314db7536ea7b5b18eb0e4a9d`, com o [ZIP anterior](https://github.com/kozttah/ControlLab_Web/actions/runs/48579581947/artifacts/16421750921). Os ZIPs têm hashes próprios. O manifesto tem o mesmo SHA-256 `7eea3b87138e8ba9dbbc0859b1b99cfdbb4a867c4aac4ef4c623930834fde072` e os 46 arquivos contidos neles são idênticos byte a byte, com tamanhos e hashes conferidos. Os resultados anteriores de Chromium, Firefox e CPython continuam vinculados à evidência que efetivamente os produziu.

O [CI 48581634006](https://github.com/kozttah/ControlLab_Web/actions/runs/48581634006) corresponde ao SHA corrigido. A constatação de identidade de artefatos preserva o aceite técnico para o recorte auditado. Promoção e confirmação do GitHub Pages seguem as condições do parecer, incluindo o CI completo na revisão aplicável.

## Verificação complementar da regressão offline pelo Maestro

A regressão `tests/e2e/test_sw_release_update.py` passou após o ajuste de montagem da fixture, tanto no Chromium quanto no Firefox. O teste exercita duas distribuições completas e preservação dos projetos durante atualização do Service Worker. A suíte local completa do gate G passou com 118 testes. No [run 48581634006](https://github.com/kozttah/ControlLab_Web/actions/runs/48581634006), todos os gates A–G passaram no SHA `4d64c307c58b3a6d4534f02c3afb6a01bf25bc1e`, inclusive a regressão de atualização offline no Firefox. Na primeira tentativa, G parou na instalação das dependências do navegador. A [segunda tentativa](https://github.com/kozttah/ControlLab_Web/actions/runs/48581634006/job/149289558182) passou e produziu o [artefato 16421864844](https://github.com/kozttah/ControlLab_Web/actions/runs/48581634006/artifacts/16421864844), com manifesto e 46 arquivos idênticos aos que a F9 verificou. H e H_package foram pulados porque a execução ocorreu no branch de release. A publicação pelo GitHub Pages é uma etapa posterior à decisão do mantenedor.

## Verificação pós-publicação da F9 — edição estável 1.0.1

Em 10/12/2026, o [job H](https://github.com/kozttah/ControlLab_Web/actions/runs/48643407117/job/149508830853) da `main` concluiu com sucesso às 17h59min47s de Brasília, no SHA `4d64c307c58b3a6d4534f02c3afb6a01bf25bc1e`. O manifesto da [instância pública](https://kozttah.github.io/ControlLab_Web/) tem SHA-256 `7eea3b87138e8ba9dbbc0859b1b99cfdbb4a867c4aac4ef4c623930834fde072`, igual ao artefato aceito. A F9 baixou e verificou tamanho e SHA-256 dos 46 ativos (39.808.613 bytes). O HTML entregue pela URL principal é idêntico ao `index.html` do inventário.

Na cópia baixada do Pages, Chromium 158.0.8127.0 e Firefox 153.0 passaram em seis testes cada, sem falhas ou skips. As jornadas cobriram sintonia e inspeção SISO, ensaios A/B contínuo e discreto, reabertura e replay de `.ctrlab`, regulação PDC com observador e condição fora do setor, e exportação passiva `.pvm` executada via PathView 0.21.0 e PathSim 0.31.0. No ensaio PI contínuo o desvio máximo frente à solução analítica foi de `5,96×10⁻¹⁰`. Em contextos novos sob o mesmo subcaminho `/ControlLab_Web/` da cópia local, os dois navegadores mostraram **Status da edição** e **Motor: ready | Pyodide/Wasm**.

O navegador de nuvem já tinha uma aba ControlLab da edição anterior e continuou exibindo a versão beta em novas abas e após recarregar. Isso é compatível com a estratégia de atualização atômica do Service Worker, que mantém a edição ativa enquanto houver clientes antigos e só ativa a nova após validar o conjunto de arquivos. A regressão de duas edições confirma que, depois de baixar a atualização, fechar todas as abas ou janelas do ControlLab e reabrir conectado permite ativá-la preservando projetos. O teste em navegador independente diretamente no endereço público ficou limitado pelo transporte TLS do executor. A F9 verificou o endereço por HTTPS e repetiu as jornadas em cópia de seus bytes, sem alterar dados da sessão preexistente.

A [edição estável v1.0.1](https://github.com/kozttah/ControlLab_Web/releases/tag/v1.0.1) está publicada no GitHub. A tag aponta para o mesmo SHA verificado no job H.
