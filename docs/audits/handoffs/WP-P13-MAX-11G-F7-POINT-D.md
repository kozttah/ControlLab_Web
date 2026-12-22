# Handoff — WP-P13-MAX-11G-F7-POINT-D

## Escopo

Aceite localizado F7 da ponte Worker/Pyodide real Chromium para refit VI harmônico em duas etapas, point LQR, D isolada ou R+B+C+D, crítico congelado e ator MLP, Rust explícito. Não é aceite do corpus independente 11H, perda E, treinamento conjunto, enumeração, outros métodos, desempenho, recursos, Automático ou release. E geral permanece bloqueado, sem inferência causal; não declarar integridade da preview nem fechamento da fase.

Base original f7cb30b3e6b618347d431dd9b8fcb7ea5c032388, árvore aeb0e6921f5aec32f534b2d196517a72605a677c. Patch aprovado SHA-256 2accb15fb8b7b766311306860bc6ca7a7051627ae603982b2c4f0b6782316b2a, árvore efetivamente testada 6e213df42c60497c7f24c06f6c2eba5428ca16de. Após aprovação real, F9 reaplicou o patch na base de dispatch 1e9d999f85708d572160c89aee8c03e5329b620b, árvore 434372ca9df36b52001ca7028b41b05ef84cee0c, obtendo árvore científica rebaseada 9df35e834778ce54beeff0a61d4a785c8c60d167 (commit remoto de árvore idêntica 19ac12c5bdf27a0be6c919e1ce4bea8f46dc0862). Somente dois arquivos inertes do diagnóstico manual diferem entre as árvores científicas; patch idêntico, cinco pós-imagens e quatro ativos de build oficial idênticos, verificados de forma independente.

| Pós-imagem | SHA-256 |
|---|---|
| web/worker/pyodide_worker.ts | 2fec0d924fb39e9dbe4d977a4a40a35326cedcd463a69d8cc43d9ad9bbc71317 |
| web/worker/scientific_wasm.ts | 81dba82bff758e1c28bf0a92e12f5706b0b2766e502a8984d6659ddc9543c71c |
| tests/unit/f7/rust_cov_bridge.test.ts | 5d7e3c810846c41a278a627d84798c657160d3f9942eeece5cd0265f93f1aa4a |
| tests/unit/f7/rust_point_d_browser.py | 911194ff4752cc963308661da1b6c2b409bbc459676b4806f69241aac5281493 |
| tests/unit/f7/rust_point_d_absent_browser.py | 9d3e7f0c8b43db9c0e110ace42f2b1fc9a48431a7afef878498b6d7d80de1fa2 |

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | Worker | Marcador v1 privado D derivado de tarefa point VI explícita, fase ator, e disponibilidade dos exports reais obrigatórios retido, domínio, adjunto físico padrão, forward/VJP MLP e terminal; F1 valida o perfil exato. Não confia em marcador do DTO. | CONFORME |
| 2 | Status/proveniência | Worker real | Professor e ator com execução física e terminal na mesma etapa; D rollout, retido e VJP entrada/parâmetros, terminal, fusão opcional; C somente RBCD. Contadores D/C não no professor/diagnóstico; soma global por etapa e guardas strict F1. | CONFORME |
| 3 | Testes científicos | F6/F1 preservados | Oráculos escalar/FD/Adam, assinatura de ativações e fallback integral permanecem. F7 não muda algoritmo; ausência de fusão mantém VJP separado. | CONFORME |
| 4 | Oráculo independente | Chromium | Seis combinações D/RBCD com custo unitário/contorno zero, quadrático/zero e quadrático/quadrático, mesmo crítico Python assinado, pesos ator, história e trajetórias diagnósticas comparados. Dois casos unitário/contorno quadrático recusados. | CONFORME |
| 5 | Ownership | F7 | Dois módulos Worker e três arquivos de teste, pós-imagens e árvores conferidos; regressões R/B/C sem alteração. | CONFORME |
| 6 | CPython/Pyodide | Chromium real | Comando no candidato isolado: 16 regressões antigas e 14 D em Worker Chromium, zero skip/falha/erro, versões fixadas; build verificado. | CONFORME |
| 7 | Schema | Preservado | Sem mudança de contrato público; assinatura/hash e pesos críticos imutáveis no refit, inclusive negativos e cancel/retry; handles de runtime privados. | N/A |
| 8 | Artefatos/testes | Gate F7 | Governança 347/33/375, formato 350 arquivos estritos, typecheck e 148/148 TAP; build de 48 ativos; JUnit 16+14 sem skips/falhas/erros; hashes do artefato conferidos independentemente. | CONFORME |
| 9 | Experimental | Sem promoção | Auto e preferência omitida mantêm Python com zero crédito D/C, paridade em seis positivos. Sem medição de tempo/memória/partida fria. | CONFORME |
| 10 | Falhas e recuperação | Worker real | Domínio, terminal, VJP retido ausentes e HTTP Wasm 404: UNSUPPORTED_MODEL, wasm_unavailable, resultado nulo e retry Auto sem crédito D, crítico preservado. Cancelamento pós-progresso >=1 e retry na mesma sessão com paridade. Export de fusão ausente mantém split nativo e zero contadores de fusão. | CONFORME |

## Evidência independente

[Run diagnóstico 50995614738](https://github.com/kozttah/ControlLab_Web/actions/runs/50995614738/job/157436310975), job 157436310975, dispatch fixado acima, todas as etapas concluídas em sucesso. Runtime Node 24.22.1, Python 3.12.14, Rust/Cargo 1.100.1, Playwright Chromium instalado conforme lockfile; o comando de aceite foi executado com navegador real e prebuild Wasm com remapeamento de caminhos. F9 reexecutou localmente o prefixo sem navegador (build real, verificação de 48 ativos, 148 TAP sem falha/skip/cancel e coleta exata 30 casos) e conferiu o mesmo build nas duas árvores.

[Artefato 17520424368](https://github.com/kozttah/ControlLab_Web/actions/runs/50995614738/artifacts/17520424368), ZIP de 20.109 bytes, SHA-256 1a6381077068c773ba30a1127525aecb035c2b47c0d6da1b0b465a5ed3adbdb7, conferido por download independente em memória. O log do candidato confirma base, patch, cinco pós-imagens e árvore; o log final confirma a mesma árvore e os quatro hashes de ativos. JUnit antigo: 16/16 (129,56 s), SHA-256 1359b4c56bae54d26d6dc8c06a894e884242f9a030c29bb51197ba7908932bcd; D: 14/14 (105,98 s), SHA-256 6c8c615e446f5d63efdbdec33b485cf07641361d31dbf19e32a96a82878a4b50; ambos zero skips, falhas ou erros. Log de aceite SHA-256 cdc8a9e79703a37a0e55d95d8042f884874b510c06fb86e107fdfe7f24008f43. Tempos de teste não são benchmark.

| Ativo | SHA-256 |
|---|---|
| Manifesto 48 ativos | 9595754ad2cf8c3ac1c2ab1581c6b2c21d363769023f76a6f1fa5e001da72ef8 |
| Worker | f8f8e96f7490c582d148f8a50162072ff04f2472473b3f4d2ed681f0520946b9 |
| Wasm | e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d |
| Wheel | 58fafb0aa6b948ae11b32792ab4762ae51d8ccd85c94bfd78aa2712ee0412de9 |

Os quatorze nomes JUnit conferidos abrangem seis positivos D/RBCD e dois casos de contrato recusados, quatro negativas de backend, cancel/retry e fusão opcional ausente. Os dezesseis antigos abrangem R, B, RB, C, RBC, Auto/legado/perdas não qualificadas, cancel/retry e negativas. Os testes reais verificam composição D/C+LQR na etapa principal e paridade contra Python congelado, não apenas contadores auxiliares. O ZIP contém logs e JUnit, não corpus numérico bruto independente; não inferir medidas ou testemunhas ainda não executadas na etapa 11H.

## Revisão independente

- Revisor independente: F9, distinto da autoria F7.
- Commit SHA auditado: 19ac12c5bdf27a0be6c919e1ce4bea8f46dc0862.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para ponte funcional F7 em Worker real no recorte acima.

A identidade da árvore científica remota foi verificada antes da integração final do estado. MAX11H permanece obrigatório, sem aceite de E geral, performance, Auto, release ou fechamento.
