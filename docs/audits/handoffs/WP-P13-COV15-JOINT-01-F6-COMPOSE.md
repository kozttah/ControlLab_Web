# Handoff — WP-P13-COV15-JOINT-01-F6-COMPOSE

## Escopo

Composição privada da VI harmônica conjunta com LQR terminal e refinamento do ator. Usa uma única chamada ao treino da VI e seu professor guloso final, congela internamente o crítico, conserva a sequência de treino original do ator e separa refit de crítico externo. Não altera o objetivo, atualização, RNG, Adam, parada, ordem dos alvos, rede, custo ou definição de diagnóstico. Não divide o treinamento em dois RPCs nem regenera o professor fora da sequência inicial. A enumeração é somente seleção da ação no diagnóstico; não substitui a MLP treinada. O marcador privado condiciona a composição aos kernels exigidos e mantém a rota histórica sem marcador. A F1 ainda deve provar contrato/proveniência e recusar publicação de pesos ou política após cancelamento, execução auxiliar isolada ou capacidade parcial.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | F6 | Marcador privado para treino conjunto, distinto de refit; sem alteração do DTO/ABI pública e sem modificar o algoritmo. | CONFORME |
| 2 | Proveniência | Nativo | Relatos separados critic_vi e actor_refine; nada de crédito nativo por diagnóstico ou só terminal. R isolado exige MLP, não terminal no ator; E isolado não exige RK4 retido. | CONFORME |
| 3 | Oráculo | F6/F9 | Comparação do professor final, ordem/RNG/Adam/pesos, congelamento do crítico, custo simbólico não constante, caso simbólico-quadrático recusado. | CONFORME |
| 4 | Paridade | CPython/Rust nativo | Matriz exata 162: 108 positivos e 54 negativos, mais 10 testemunhas nomeadas; início exterior ao LQR, ação pré-terminal e enumeração efetivamente calculadas. Comparação em tolerância histórica; hash do crítico assinado dentro de cada braço, sem exigir identidade bitwise entre motores. | CONFORME |
| 5 | Ownership | F6 | Somente actor_loss_train.py, teste F6 dedicado e handoff; rotas F1/F7 permanecem para os pacotes seguintes. | CONFORME |
| 6 | Gates | F6/F9 | Comando literal sobre novo plano 357/33/385, Rust 10/10 e build release, format, regressões 61/61, matriz exata 172/172 sem omissão, falha ou skip. F9 adicional executou 14 casos independentes e uma comparação simbólica GN-on. | CONFORME |
| 7 | Schema | Preservado | Mesma matemática, custos e casos recusados; sem alterar política pública, seleção Automático ou critic-only. | CONFORME |
| 8 | Artefatos | Nativo | Patch corrigido e postimages exatos, árvore científica remota, comando literal e JUnit verificados; sem dados brutos publicados. | CONFORME |
| 9 | Desempenho | N/A | Não houve benchmark, aceite Worker, promoção Automático ou conclusão da fase. | N/A |
| 10 | Falhas/recuperação | F6 | Cancelamento em crítico e ator testado; mantém comportamento interno histórico, F1 deve recusar publicação de resultado cancelado na RPC; sem crédito de marcador incompleto ou falso. | CONFORME |

## Evidência e parecer

Patch final d18910f36b30df48fa9c7b8b109380b53a30ee86d15fffbea27d49db672789f0. Postimages SHA-256: actor_loss_train.py a337e7a96e86a903889bbd1961ef02fb29873cf9dac6d091cd885d8757a05957; test_ellipsoid_vi_joint_native.py d6390773b73b97ec3cd69ecc7ac7edcbcd8192786e7c9bea383cbc4dbb773813. Objeto científico remoto 029c4e7050d40b122764762a5b7c4c51adcb72db, árvore baedb714b21090521163d025b4abf46e6e46da37, pai f02379ac42d0a307f1af5e3aec3dd82d18bd584b. F9 conferiu o diff exato, reexecutou 14 testemunhas nativas (19,94 s), inclusive R simbólico, E simbólico por enumeração, RBCDE quadrático, refit simbólico, custo inválido, marcador/phase/partial, professor final, Adam/RNG, não retreinar crítico, enumeração exterior e cancelamento nas fases, além de verificar caso simbólico com GN e contagem separada por etapa. O primeiro falsificador de enumeração detectou que os pontos de partida internos ao elipsoide não exercitavam o seletor; o fixture revisado usa pontos efetivamente exteriores, sem mudança de algoritmo, e a matriz corrigida passou. O resultado prova o seletor e a paridade, não qualidade universal da política.

Comando de aceite SHA256 8b7f930735a98e445d968ff458761e1578b595ff99baab24b923f4d03cb5c3ca (script com newline 3ac650e59683fcc5cd2e7a5bb3f2e094f1a57865b301637cfb09816ed3fb262f). Rebase exato: 61 regressões passaram em 69,76 s; 172 testes passaram em 240,65 s, XML de 25.657 bytes SHA256 a9fb956a924cae5c476eac38a5988c98a045d91fc1a667251dde7f20673abe20. Rust 10/10 e release nativo, formatação e governança passaram. Nenhum array, peso, política, DTO ou trajetória brutos publicados.

Parecer F9: accepted exclusivamente para JOINT-01 no escopo científico CPython/Rust nativo, 2026-12-22 UTC. JOINT-02, JOINT-03, JOINT-04, ADAPT-02 e COV15 seguem pendentes. Sem aceite no Worker real, desempenho, alteração da stable ou Automático.
