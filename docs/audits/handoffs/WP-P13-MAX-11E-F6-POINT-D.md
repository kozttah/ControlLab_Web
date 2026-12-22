# Handoff — WP-P13-MAX-11E-F6-POINT-D

## Escopo

Aceite localizado da implementação interna F6 de D (retorno harmônico de trajetória com BPTT) e R+B+C+D, refit VI em duas etapas com crítico congelado, alvo point LQR e ator MLP. Sem ativação de F1/F7, Worker/browser, treinamento conjunto, perda E, modo Automático, desempenho ou recursos. E geral continua bloqueado; nenhuma inferência sobre preview, release, outras frentes ou fechamento de fase.

Base original 70f89e723aa635f1bcf64fd3e244e58dadb37f41, árvore 334126d1fb1b0b4f240f3242d33ce3f8722f91ac. Patch V2 SHA-256 f6966e7ca5951dfcfb26ef0f6f2755b02a2a698ce1a5053d01437a98c0a298e3, árvore científica testada d6201a80b73d15637a367b8bb8a81cb02f181215. Rebase exato na base de8bc3601750b4e637969d7c9fe7c848f9a6749e, árvore d0a87a78680cd41691071f0bf1b4c28677b19d6e, produziu candidato científico 11e1d499de1daf4c148066f207efc373d60a8c37 (commit remoto de árvore idêntica, verificado antes da integração), árvore 0f3740d318a567f29841572bafd81cf62c35fbf1. Os índices das duas árvores candidatas diferem somente por dois artefatos manuais inertes do diagnóstico E Firefox; os seis pós-imagens científicos são idênticos.

| Pós-imagem | SHA-256 |
|---|---|
| actor_loss_bptt.py | 4ae138c995e91214e944c925f584356e2873aad38e809be9a05d2c69c6890dd3 |
| actor_loss_train.py | b718dc69bf67dcc76775b567df90013b4c90caa496f98b236043e56020b2e14c |
| actor_network.py | fd987546e07472b74e01a17ce700e08d9f6388701d80a1aa8c831d5b859e2217 |
| ellipsoid_vi.py | a7f785fd05141dfa6e3edda2da582f3fbadb8d8f81d0f199db9c9e7f198b9e47 |
| harmonic_batch.py | 7b4fcc4452961b2592e2f2684322362b9b33f23c3699ef74e73bb551da98d301 |
| test_ellipsoid_vi_d_native.py | 01cdc1ab1a0517cda5b2f61121683e4f0a7b0d438c9ad2a3e57a1e8336193da3 |

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | Interno F6 | Marcador privado para refit point com crítico fornecido e D ou R+B+C+D; sem alteração de contrato público. | CONFORME |
| 2 | Status/proveniência | CPython nativo | D registra rollout domínio, VJP RK4 retido, VJP de entrada e parâmetros do ator, linhas terminais, adjunto de trajetória opcional realmente chamado. Crédito por bloco completo; replay escalar explicitamente contabilizado. D isolado não recebe C, e professor não recebe os créditos D. | CONFORME |
| 3 | Testes analíticos | BPTT integral | Oráculo escalar independente de retornos por trajetória, FD de todos os parâmetros, limites assimétricos, corte no primeiro contato amostrado e cauda LQR ativa, falha posterior invalida retorno inteiro e gradiente, inclusive prefixo válido. | CONFORME |
| 4 | Oráculo independente | NumPy/Python | Seis refits positivos D/RBCD × unitário/terminal zero, quadrático/terminal zero, quadrático/terminal quadrático; dois casos unitário/terminal quadrático rejeitados pelo contrato. Pesos customizados, gradientes, pesos antes/depois Adam e crítico imutável comparados. | CONFORME |
| 5 | Ownership | F6 | Cinco módulos e um teste novo, somente caminhos permitidos, pós-imagens exatos após rebase. Nenhuma mudança de Rust ABI, F1/F7 ou oráculos históricos. | CONFORME |
| 6 | CPython/Pyodide | Aceite localizado | CPython nativo e Cargo testados. Prova real RPC/Pyodide/Worker permanece nos próximos pacotes F1/F7/F9, não neste aceite. | N/A |
| 7 | Schema | Preservado | Sem mudança de DTO público, serialização, schema ou arquivos de estado além do aceite localizado. | N/A |
| 8 | Artefatos/testes | Gate F6 | Governança 345/33/375, formato 347 arquivos estritos; Cargo 10/10 e build release; 43 regressões e 19/19 dedicados, JUnit sem skip/falha/erro. | CONFORME |
| 9 | Experimental | Sem promoção | Sem benchmark, memória total, ganho de tempo, Auto ou release; marcador interno não habilita novo despacho público. | CONFORME |
| 10 | Falhas e limites | Replay e cancelamento | Verificação de endpoint/custo/contato e ação repropagada, assinaturas de todas as ativações e saída bruta nas três varreduras; divergência ou fallback de forward recusa bloco e refaz Python, sem Adam antes da validação e sem crédito D falso. Cancelamento durante VJP preserva crítico e não aplica Adam. | CONFORME |

## Testes e limites técnicos

Comando literal de PROJECT_STATE reexecutado pela F9 em árvore privada, Rust 1.100.1 com lockfile; log SHA-256 5620751a8dfd229ee07180fbc4156ba0c1552d2ca8a6898dcfa401c4273ec3d5, JUnit SHA-256 d9425fff4fb990ee7d67ae48e5b3ac7d6f9dae6de2bd864f3724cc57d0245824. Regressões 43/43 em 43,18 s e dedicados 19/19 em 16,82 s; são tempos de teste, não benchmark. Os brutos não são incluídos no repositório.

O V1 aprovava seu gate mas permitia adulteração da saída da terceira varredura: no exemplo quadrático (uma origem, horizonte 1), erro máximo de gradiente 0,08593064428335148 sem fallback e com todos os créditos D. V2 foi testado independentemente em sete injeções: saída, camada oculta, saída bruta e fallback na terceira varredura; camada oculta e fallback na segunda; fallback na primeira. Todos produziram replay escalar com valor e gradiente idênticos ao oráculo (diferença de gradiente 0), uma origem fallback e seis contadores específicos D nulos. A ausência do callback opcional de adjunto de trajetória preserva paridade e não credita esse kernel. O regressivo para grazing, mismatch de endpoint e cancelamento também passou.

As assinaturas SHA-256 ordenam os campos de ativação, vinculam dtype, forma por linha e bytes lógicos em ordem C; testes independentes distinguem forma, endian, zero assinado, divisão e ordem dos campos. SHA é testemunha de identidade, não prova matemática de igualdade bit a bit. O trabalho de hash fica no host; memória adicional das assinaturas retidas limitada por 32 B × 128 linhas × 64 holds (256 KiB, mais temporários atuais limitados e descritores); não é medição do consumo de RAM total nem evidence de aceleração. Costura de campos preserva informação da camada oculta mesmo quando a ação não muda.

## Revisão independente

- Revisor independente: F9, distinto da autoria F6.
- Commit SHA auditado: 11e1d499de1daf4c148066f207efc373d60a8c37.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para implementação interna F6 CPython nativo.

A identidade da árvore científica remota foi verificada antes da integração final do estado. Próximos gates F1, F7 e F9 obrigatórios; sem aceite de E geral, Auto, desempenho, preview, fase ou stable.
