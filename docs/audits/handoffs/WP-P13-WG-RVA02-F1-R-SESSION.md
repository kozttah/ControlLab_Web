# Parecer independente F9 — WP-P13-WG-RVA02-F1-R-SESSION

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Nova sessão privada R2, Q01 seed 0, duas épocas, descritor e inputs de emissão única, tickets vinculados a proprietário, token, identidade, geração, época, checkpoint anterior e permutação; sem RPC público. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Hashes raw/typed, crítico stock por runtime, split, teacher64/32, ator inicial, ordem e reserva; bytes imutáveis e status ready/active/complete/aborted/closed com erro tipado. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Contrato R2 prospectivo RVA, inventário de buffers e progress, aritmética independente de bytes, cap exato/cap−1, índices válidos, relógio e retenção quando todos os gradientes são zero. | CONFORME |
| 4 | Confronto independente | Sim | F9 regenerou crítico stock real CPython e conferiu casos estruturais adicionais, 52/52 testes independentes; dois epochs sintéticos de controle e rollback, não prova de matemática GPU. | CONFORME |
| 5 | Ownership e expected values | Sim | Apenas dois arquivos novos F1; R2 CPU oracle previamente aceito e preservado; nenhum ajuste de fixtures, tolerâncias ou algoritmo; F9 não implementou rotinas F1. | CONFORME |
| 6 | CPython/Pyodide | Sim no escopo estrutural | CPython e reexecução independente Node/Pyodide NumPy 2.0.2 da sessão com crítico stock real por runtime, dois pacotes explicitamente sintéticos, cleanup; não é prova Worker WebGPU. | CONFORME |
| 7 | Versão e migração de schema | Sim | Contrato versionado optimal-webgpu-rva-r-session/1 privado, sem modificar rotas, schemas, limites, defaults, fontes RVT ou produto público. | CONFORME |
| 8 | Evidências e resultados | Sim | Commit/tree e blobs exatos; literal positivo e duas execuções independentes do corpo de testes; logs, hash e limites abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Contrato e reserva isolados R-only, não qualifica execução nativa, treinamento residente, qualidade de política, desempenho físico, Automático ou produção. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Negativo raw não normalizado recusado; testes de pacote sintético não provam execução; reserva modelada não mede heap físico; integração real, audit digest de bytes GPU e zero PyProxy durante await são gates subsequentes. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F1.
- Commit SHA auditado: 0533374b5970522a5d6485b3cba5b3e51fbebbf0
- Tree auditada: 0841a2d393c0de9c1ad1f5ba94adedb759d1a923
- Base: 37a0572029e557e074cbb99d0d800bb21a7b76b5
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: contrato privado RVA02 para R2 sobre crítico stock Q01 seed 0 congelado e teacher residente a ser consumido em F7; identidade, emissão de bytes, reserva modelada, tickets, retenção atômica e cleanup no protocolo estrutural. **Não** confere aceite a RVA03–07, treinamento GPU, qualidade da política do ator, presença de hardware físico, PH04, Auto ou produto.

## Identidade e testes literais

Conferência independente pelo conector GitHub no SHA fixado: ahead 1, behind 0, total 1; somente os dois novos arquivos (784 e 461 linhas), sem alteração do estado ou rotas. Comparação exata das blobs remotas com as calculadas localmente. Árvore fixada pelo Maestro no CAS. A main aponta ao SHA auditado e stable permanece 42a0811792c3f160f73b42e14dbf6de52f88e591. A blob do estado é 23f66d7946bad565f41c003ed93a297427d89933, governança 406 aceitos / 454 pacotes / 33 corretivos. RVA02 PENDING, RVA01 e RVT01 ACCEPTED_BY_F9, PH04 PENDING. O oráculo F6 aceito permanece com blob 178dbff52186294b25662a244b7f3f58176f054b.

- `control_lab/core/optimal_webgpu_rva_session.py`: Git blob 7ec09b5f9414ce8ab80bc525483378c30be7530c, 27.754 bytes, SHA256 414e78951b4172f30b771d81b5f17a1efafb42fee6b16dc6709dd55a72de6bca.
- `tests/unit/f1/test_optimal_webgpu_rva_session.py`: Git blob 8303d69022c1c7fb8de75cdf871a4938047fb3a7, 17.554 bytes, SHA256 fdb3ed19a07369633e67c26ec05292f900170b74936568cfb1fc571ab35ee37e.

Aceite literal executado pelo Maestro no espelho exato após pin; F9 verificou hashes do espelho e leu o resultado integral:

```sh
python scripts/project_governance.py && python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_session.py
```

52/52 em 36,50 s; log SHA256 718d5b88495fda9a9722281e1183321c76ab989d6d774b079e4cac3f70f61229, governança 406/454/33. F1 reportou 52/52 em 37,27 s, Ruff format/check PASS; primeira revisão do produtor após reforço do audit digest tinha 51/52 por invocação incompleta do próprio teste (omitira digest obrigatório na segunda época), corrigido exclusivamente no teste antes da execução independente. Duas execuções F9 do mesmo corpo de testes, sem captura/cache do pytest devido ao sandbox read-only (`-s -p no:cacheprovider`), 52/52 em 36,20 s e 37,06 s. Nenhuma exclusão de casos, fonte de teste modificada, flexibilização ou alegação nativa.

## Auditoria estrutural independente

Admissão recusa configuração não congelada, mutação do crítico, tamanho/shape/dtype, valores não finitos, teacher coerentemente forjado, índices ativos/ordens duplicados e pesos não conformes. A identidade raw exige formato exato da ponte JS, não o JSON desktop indistinto: a primeira invocação F9 com valores float integrais serializados sem normalização foi corretamente recusada (`unfrozen bridge raw roster`), antes da abertura. Repetição com a conversão prescrita pela ponte (números inteiros para os originais integralmente representáveis) admitiu o mesmo stock Q01 CPython regenerado, sem editar fonte ou referência. A referência por runtime é hash de crítico congelado admitido e teacher preparado pelo F6: crítico CPython 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6 ou Pyodide b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210. Teacher64 respectivamente bfa0817c69da107c7d16e4377b33bd0fcc9e8f9cd72ee20a27eabed26d153184 e 850a5e925c99eab8ee151adec63d6d2e076162264a627c2c29801e2b0d07290a; teacher32 353efcf17c447a5b2f95f902e83e2065b6a4f195848fccd025b3c4fd03196344 e orders c8944dcb72ce5558b7f1c32c749f24000d9ead0adcd0bd2951714b5a6e0588ff, ambos comuns. R-only, peso 1, 1.534 linhas ativas de 1.536, 10.782 candidatos, rede [6,14,14,2], P338, lotes 64 (último 62), duas épocas / 48 tentativas Adam. O próprio F6 é independente da rotina de treinamento GPU futura; esta etapa não atesta a procedência GPU de um pacote por seu hash.

F9 calculou independentemente a memória do inventário pelas dimensões do problema (teacher 9N f32, permutation N u32, network 3P f32, rowGradient BP f32, rowStats 3B f32, reduced P f32, progress 16 u32, corrections 2×24 f32, pack e packMap cada 4P+16 palavras; audit e auditMap cada 448.800 bytes). Resultado:

| Modo | Buffers | Device modelado | Host modelado | Total modelado |
|---|---:|---:|---:|---:|
| lean | 10 | 165.264 B | 2.758.208 B | 3.088.736 B |
| audit | 12 | 1.062.864 B | 6.348.608 B | 8.474.336 B |

Host = 4× device + 2 MiB, total = 2× device + host. Limite privado máximo 16 MiB, cap exato aprovado, cap−1, zero e cap máximo +1 recusados, sem extrapolação para treinamento/heap físico ou composição. O gate literal também cobre limites mínimos de dispositivo e tipos inválidos. Payload 59.280 bytes, ordem 6.136 bytes por época, pack 5.472 bytes, progress 64 bytes; duas testemunhas audit de total máximo 897.600 bytes. A reserva protege o caso isolado e não a preparação prévia stock do crítico (declarada separadamente), nem substitui observação nativa do uso e liberação de buffers.

Em prova adicional F9 com crítico stock CPython íntegro, sem escrever a fonte ou usar a rotina GPU como oráculo, a permutação emitida continha exatamente todos os IDs e a SHA256 correspondia ao ticket. Cinco forjamentos distintos (epoch booleano em lugar de inteiro, prior alterado, owner alterado, generation fora do intervalo JSON seguro e campo extra de tamanho excessivo) recusados sem abortar o titular ou alterar seu checkpoint. Em seguida um pacote sintético integral de zero-gradiente, R=3,999, último loss 4, margin zero e 42.952 kinks consistentes, audit digest válido de teste, manteve bytes da rede/m/v e clock0, incrementou apenas epoch a 1. Segunda época emitiu ticket com generation2 e prior do checkpoint1, e a tentativa malformada com pack truncado e digest maiúsculo foi recusada como invalid_readback, sem mudar a exportação anterior. Close limpou o registry. Esta prova é estrutural e não usa gradientes fabricados como evidência de treino; os testes literais ainda cobrem mutações finitas de p/m/v em uma época toda zero, cancelamento/lost/timeout, carimbo de auditoria ausente/indevido, overrun, stale/foreign, sobreposição local e integridade de bytes.

O protocolo F1 conserva somente o último checkpoint completo, preserva exatamente p/m/v e relógio no skip total, impede reutilização de inputs/permutação e geração stale, e não executa o otimizador; audit mode exige digest de testemunho e lean o proíbe. O digest representa metadado da testemunha verificada no futuro pelo F7/F9, não atestado criptográfico de execução nativa por parte do F1. A sobreposição de registries é recusa local; o uso de Dedicated Worker isolado e zero PyProxy durante await são obrigações do F7/F9, não se afirma mutex global entre Workers.

## Seam real Node/Pyodide

Script diagnóstico do F1 `node_check.mjs`, SHA256 4ff63c13b4220e86f0f1a17c3fcab63f82522aaa352c499be4663a6ab65e105b, preservado sem commit, log produtor SHA256 ee728dcc89341c960a15b26670fc30c5297346aab0168ba34837d024d3b97d5e. F9 releu o script e reexecutou independentemente o mesmo script (RC0), com Pyodide/NumPy2.0.2 e wheel PH03 fixados, overlays exclusivamente dos blobs F6 e F1. O crítico stock real foi treinado no runtime, o teacher real admitido com hashes Pyodide acima, a ordem conferida e payload de 59.280 bytes, reserva 3.088.736 bytes; duas épocas sintéticas de gradientes zero retornaram clock [0,0], sem alteração da rede, registry final vazio e remoção/destruição explícita do proxy inicial. Retorno F9 consistente com log produtor, status structural_node_pyodide_no_gpu, closed true. **Os pacotes epoch são sintéticos**: não há execução de shader, cálculo de gradiente real GPU, ganho de tempo, validação de qualidade ou evidência de todos os proxies no Worker. Não confundir com os resultados científicos do RVA01 ou com o piloto físico anterior.

## Disposição

Aceite RVA02 limitado ao contrato estrutural privado de R2 isolado. F9 deve observar o mesmo candidato em RVA04 com Dedicated Worker real, identidade e fonte pinadas antes de qualquer saída nativa, execução WebGPU software explicitamente autorizada, caminhos lean/audit e witness independente por minibatch, composição dos contadores e bytes, proteção de progresso desconhecido, cap e rollback diante de perda/cancelamento/corrupção reais; sem feedback CPU ao treino. RVA03 formal só após esse gate. A composição com crítico residente é separada (RVA05/06), assim como qualidade R80 actor-only (RVA07, seeds e critérios anteriores intactos). O R2 é diagnóstico, não política qualificada. PH04 continua PENDING (piloto hospedado não isolado), sem alterações a Auto, stable, UI, EPI/MEPI, GPI generalizado, DTO público ou histórico.
