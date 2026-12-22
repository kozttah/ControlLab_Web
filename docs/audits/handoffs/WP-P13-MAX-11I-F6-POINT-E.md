# Handoff — WP-P13-MAX-11I-F6-POINT-E

## Escopo

Aceite localizado da implementação interna F6 de E (estimador estocástico de score), isolada ou R+B+C+D+E, refit VI em duas etapas, crítico congelado, alvo pontual LQR e ator MLP. Não habilita F1/F7, Worker/Pyodide, treinamento conjunto, enumeração, outras famílias de perdas, Automático, desempenho ou release.

Base exata 413a914b1d3bc7ad8df6b047917d6bebd861cc3a (main conferida), árvore 42eea2361f27432294f86b7b190e66a89009ecc5. F9 reaplicou patch SHA-256 85870549589478c6ebea44dd9b343c45a5004a9a729a101df61403aa561849ef na árvore científica independente 8430343bf8e1a262ab46aeb7082c9e0faca270b5 (commit remoto de árvore idêntica 9d4a54f3f69fc0ab66f09a0ac7cd6275648629ea). A árvore científica remota foi verificada antes da transição de estado.

| Pós-imagem | SHA-256 |
|---|---|
| actor_loss_train.py | b336bede8128dd0277f0d82806e82cc079e3bb1446d0b30aad74f98ea25ed7ca |
| actor_network.py | 951f4e9f3c8cb838a8eff20f41f0484c407c80ce2e660acd1006e81342fd276e |
| ellipsoid_gpi.py | e45aba6b81f511c4b4efca8df54799e1ead10741d5fabaf8be3f10f03899bee4 |
| harmonic_score_batch.py | c70f70ad0b60b058706d794d0f37234e2a4bfa0fcbea60bd93c936253ed17a41 |
| test_ellipsoid_vi_e_native.py | 4fe0b713ab75cae6c6a066dc1a528b934b76cd68387ff9c3640ed0eae430f3d1 |

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | Interno F6 | Marcador privado E exige refit point Rust, crítico fornecido e E ou RBCDE; C/D preservados na composição; sem ativação pública. | CONFORME |
| 2 | Status/proveniência | CPython nativo | E rollout contabiliza somente endpoints nativos admissíveis, não toda tentativa RK4; VJP bruto flag3 efetivamente executado; terminal próprio de E; sem crédito de E no professor, nem em replay escalar integral, cancelamento ou endpoints absorvidos como holds. | CONFORME |
| 3 | Testes analíticos | Estimador score | SeedSequence por origem e stream, independente de largura e thinning; latente pré-tanh fixado, logdensidade/FD e Adam; custos e cauda LQR escalar; score mantém prefixo inválido com J=1, diferentemente de D, e não deriva terminal. | CONFORME |
| 4 | Oráculo independente | NumPy/Python | Seis refits positivos E/RBCDE × custo unitário/contorno zero, quadrático/zero e quadrático/quadrático; dois casos unitário/contorno quadrático recusados. Pesos customizados, trajetórias, custos, contatos, violações, truncamentos, gradientes e pesos Adam comparados; crítico imutável. | CONFORME |
| 5 | Ownership | F6 | Quatro módulos e um teste novo, cinco pós-imagens exatos somente caminhos permitidos; sem alteração de Rust ABI, F1/F7 ou oráculos existentes. | CONFORME |
| 6 | CPython/Pyodide | Localizado | Cargo e CPython nativo executados; prova real de F1/F7 e Worker permanece nos próximos pacotes 11J/K/L. | N/A |
| 7 | Schema | Preservado | Nenhuma mudança de contrato público, schema, serialização ou persistência. | N/A |
| 8 | Artefatos/testes | Gate F6 | Governança 349/33/375, formato 354 arquivos estritos; Cargo 10/10 e release build; 68 regressões e 18/18 dedicados, JUnit sem skips/falhas/erros. | CONFORME |
| 9 | Experimental | Sem promoção | Não mede aceleração, RAM total ou partida fria. Auto, stable, release e gates futuros permanecem fora deste aceite. | CONFORME |
| 10 | Limites e recuperação | Replay/cancelamento | SHA de estado/ativações/raw reavaliado, falha de forward/VJP/endpoint recusa E inteira e reproduz o stream escalar original, inclusive falha tardia após bloco anterior. Sem rollback de C/D prévios ou dupla contribuição E; cancelamento/limite de recurso propagam sem crédito indevido. | CONFORME |

## Evidência independente e limites

Comando literal de PROJECT_STATE reexecutado por F9 em árvore privada, Rust 1.100.1 com lockfile: Cargo 10/10 e build release, 68/68 regressões em 61,80 s e 18/18 dedicados em 17,26 s, zero skip/falha/erro. SHA-256 do log 263a376cd2cb7af4e521e879cff146c6f6acf0b47218f319ad59701361cc054a; JUnit 983f94183d5a51de84d09a45424b23f4b580e8b086d26bcde61d7de1647609a7. Tempos de testes não constituem benchmark; logs brutos privados não publicados.

Testes científicos independentes reproduzem a trajetória escalar com SeedSequence do stream e origem fixos, cotangentes score no latente pré-tanh com a amostra fixa, diferenças finitas de todos os parâmetros, máscaras de domínio/terminal, custos trapezoidais, cauda crítica/terminal, regra de Adam e paridade de refit RBCDE. Em E, ação amostrada e retorno são destacados: violações recebem retorno 1 sem apagar a contribuição score do prefixo amostrado; absorção inicial não produz amostra ou VJP. Não se propaga derivada da fronteira terminal pelo score.

F9 adicionou adversários no candidato exato: alteração de estado da fita após o hold, alteração da saída no forward de replay, e sucessor nativo válido declarado NaN. Os três casos refizeram os nove inícios no mesmo stream escalar, com retorno e surrogate em paridade e três aliases E nulos. Semente 173/stream (1,2,3) produziu paridade com oráculo escalar independente e contadores nativos 6 endpoints admitidos, 7 VJP brutos e 25 linhas terminais. Limite de fita reduzido para 1 byte propagou ResourceLimitError, sem fallback/créditos, e limpou a flag de execução E. Testes dedicados adicionais abrangem adulteração raw, camadas ocultas, fallback de forward/VJP, falha tardia no segundo bloco preservando contadores C/D anteriores, grazing, cancel antes de Adam, invalid prefix e absorção.

O alias rust_e_score_rk4_rows é limitado por rust_score_admitted_rk4_rows, que só credita holds efetivamente aceitos pelo adaptador nativo, por rust_score_rk4_rows e pelo agregado de domínio; o alias rust_e_actor_raw_vjp_rows credita chamadas raw flag3 reais, limitado pelo agregado raw e pelo total VJP MLP. O alias rust_e_terminal_rows corresponde à diferença do contador terminal durante E. Trabalho tentado e recusado pode permanecer nos agregados físicos; aliases de E somente após conclusão integral. A testemunha SHA-256 de ativações usa 32 B por linha/hold na fita estocástica com cap de 2 MiB, mais temporários e descritores; é custo host de integridade, não garantia de RAM total nem ganho de tempo.

## Revisão independente

- Revisor independente: F9, distinto da autoria F6.
- Commit SHA auditado: 9d4a54f3f69fc0ab66f09a0ac7cd6275648629ea.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para implementação interna F6 CPython nativo.

A identidade da árvore científica remota foi verificada antes da integração final do estado. Próximos gates 11J/K/L permanecem obrigatórios; nenhum aceite Worker, desempenho, Automático, release ou fase.
