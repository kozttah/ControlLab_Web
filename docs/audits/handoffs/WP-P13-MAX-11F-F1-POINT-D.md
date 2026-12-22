# Handoff — WP-P13-MAX-11F-F1-POINT-D

## Escopo

Aceite localizado F1 CPython/RPC para despacho interno de refit VI em duas etapas, point LQR, D isolada ou R+B+C+D, crítico congelado e ator MLP. Requer marcador confiável e versionado e callbacks reais; não habilita ponte F7/Worker real, perda E, treinamento conjunto, outros métodos, enumeração, modo Automático ou qualificação de desempenho. Gate E geral continua bloqueado; não é aceite de preview, release, fase ou stable.

Base exata f23e47a88f26c90fa2b1911dd09bcca467bfe493, árvore 1a15fdd78e24cbc333f75d85cde52283bf8681bd. Patch V3 SHA-256 2d4a16bcd03092304f8b22e9c819b201ccddc448b90495d0d9fd3c2785c89b9f, reaplicado em árvore independente e testado integralmente: árvore científica 07af9b58236a9f046fc2f023fe36cf47cc4f4cca; commit remoto de árvore idêntica 866999db57f787983ae720c21adc8a4ad71fbd1c. A árvore científica remota foi verificada antes da transição de estado.

| Pós-imagem | SHA-256 |
|---|---|
| optimal_kernel_dispatch.py | 9a580f3df910975453b6d522c0c821418d46f723a177a8b1b94e2165079535e1 |
| rpc_meshless.py | 227cc12edf56bd9c32f9e8d26e6a52bfebcb1848c1739b626b2d0f27aa04ad6c |
| test_rust_cov_point_vi_d_refit.py | c9c5c0a564ed56c3211c69354e643f731340f3868e3fefa6283e8bd7dbd7633b |

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | F1 | Apenas marcador interno D attempted booleano true e version tipo inteiro literal 1, retained_rk4 true, domínio/VJP/Rede e terminal chamáveis; sem nova chave pública de seleção ou mudança de schema. | CONFORME |
| 2 | Status/proveniência | RPC nativo | Provas separadas e obrigatórias do professor e ator na etapa correta. D rollout, RK4 retido, VJP de entrada/parâmetros, terminal; C separada em RBCD; adjunto fundido opcional só com callback real. Contagens positivas, inteiras, não negativas, estágios únicos, limites de agregados e somas disjuntas, sem crédito de diagnóstico/terminal auxiliar como operação principal. | CONFORME |
| 3 | Testes científicos | F6 preservado | Oráculo escalar/FD/Adam do F6 permanece íntegro, sem mudança de algoritmo. O gate F1 compara seis matrizes reais e dois casos rejeitados no contrato de custo-contorno. | CONFORME |
| 4 | Oráculo independente | RPC CPython | D/RBCD × custo unitário/contorno zero, custo quadrático/contorno zero e custo quadrático/contorno quadrático; custo unitário/contorno quadrático rejeitado. Snapshot crítico Python congelado e pesos/políticas dentro da tolerância. Autorização de rota e paridade do fallback legado/Auto conferidas. | CONFORME |
| 5 | Ownership | F1 | Dois módulos core e um teste novo, somente caminhos autorizados; sem alteração de F6, F7, oráculos históricos ou motor padrão. | CONFORME |
| 6 | CPython/Pyodide | Localizado | Cargo e RPC CPython com kernels reais nativos testados. Prova da ponte Worker/Pyodide e corpus F9 pertencem a 11G/H, não ao escopo deste aceite. | N/A |
| 7 | Schema | Preservado | Nenhuma nova chave de contrato público ou persistência; hash do crítico verificado, assinatura e snapshot congelado preservados. | N/A |
| 8 | Artefatos/testes | Gate F1 | Comando literal: governança 346/33/375, formato348 arquivos estritos, Cargo 10/10, release build, 28 regressões e 29/29 dedicados, JUnit zero skip/falha/erro. | CONFORME |
| 9 | Experimental | Sem promoção | Automático e legado mantêm Python, rota explícita depende de marcador interno; sem prova de aceleração ou consumo de memória/partida fria. | CONFORME |
| 10 | Limites e recuperação | F1 | Marcador ausente/falso/incorreto, capacidades ausentes/não chamáveis, snapshot forjado e perfil não suportado recusados; fallback inteiro do forward não credita D; cancelamento VJP retorna CANCELLED e preserva snapshot. Retry de input VJP após fusão recusada preservado. | CONFORME |

## Evidência independente

V1 e V2 aprovavam seus comandos, mas F9 mediu contradições aceitas em proveniência: soma dos VJP distintos C+D excedia o agregado; fundido excedia input/retido; após V2, agregados globais D-active mais C excediam o total, ou D retido excedia rollout, ou VJP de parâmetros excedia retido. V3 recusa todos os falsificadores e preserva o caso consistente. Foram reexecutadas 12 negativas independentes incluindo limites/somas/subconjuntos, tipos float/bool, zero/valor enorme, etapa movida, professor sem execução e etapa duplicada. Testes adicionais de marcador attempted com valores truthy não booleanos e capacidades presentes mas não chamáveis também recusados.

Conferência real nativa F9 no caso quadrático/contorno quadrático: D total VJP MLP 258 = input129+param129 com C0; RBCD total561, input129+param129, C143, D rollout143/retido129/param129/fundido129. Como oráculo de não sobre-restrição, callback fundido recusando todas as linhas no RBCD retorna sucesso com total VJP690, input258 devido retry, param129, C143, D rollout143/retido129/input258/param129/fundido0. Totais RPC iguais às somas das etapas; nenhuma alegação de ganho de tempo.

Gate F9 independente na árvore científica V3: Rust 1.100.1 com lockfile, Cargo 10 testes aprovados, release build, 28 regressões em 12,51 s e 29 dedicados em 28,41 s. JUnit 29 casos, zero skips, falhas ou erros. SHA-256 do log a7c7374d2b67e971903425e774cc03c2e4f73610abecc24233fa21faad07e153, JUnit 5f438f4f3201bbb3d132a5eefdf3a3c4b748b6489db9081e5e08b71bbc4af3a7. São tempos de testes, não benchmark. Brutos privados não publicados.

## Revisão independente

- Revisor independente: F9, distinto da autoria F1.
- Commit SHA auditado: 866999db57f787983ae720c21adc8a4ad71fbd1c.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para F1 CPython/RPC interno de D/RBCD no escopo acima.

A identidade da árvore remota foi verificada antes da integração final do estado. F7/F9 Worker real continuam obrigatórios; não promover Auto, desempenho, E geral, preview, fase ou release.
