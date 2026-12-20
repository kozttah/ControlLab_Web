# Parecer independente F9 · WP-P13-PERF-04-F6-GREEDY

Base `f8d163e47522a4c59d1b01ab8d6135914cf7476c`; árvore científica auditada `8b82ac2a0ed16cc798a7d6e2b634de07574684d8`; patch científico e de proveniência SHA256 `f29ab6c67fa5be49d3d903033127dfebd7bfc550f17fa8414ab5f11efe43a7b9`. Correção adicional estritamente de tipagem SHA256 `6be2b462fb94ca052d4caf690dd9f4f9f5ceb5a56a0afdba670a9bfc6abc14e6`, AST normalizada idêntica. Git diff --check limpo, sem modificações fora do escopo da frente F6.

A cadeia de aceite exata passou, e o mypy integral de CI A não encontrou problemas nos 235 arquivos: Cargo 10/10; build release wasm32; pytest 15/15, sem skips. Separadamente, um ensaio executou o próprio binário Wasm sob Node via trampoline/callback indireto: nenhuma importação nova, busca nas duas linhas com ações [3, 5], dez avaliações observadas e um despacho GN com sete chamadas de custo/cauda. Os símbolos ABI novos executam em Rust a busca ordenada, deduplicação, ranking e o GN amortecido com projeção e teste de descida; a avaliação da função valor congelada permanece no host. O algoritmo conserva a ordem da versão de referência, escolhe o candidato anterior nos empates e mantém os limites físicos assimétricos. Num oráculo independente, transição afim, integração trapezoidal e composição com cauda geraram referência fechada, e derivadas contra diferenças centrais. Confirmada paridade para custo simbólico e quadrático, entrada no alvo e saída inadmissível, que evita VJP; o GN nativo concordou com referência Python na caixa de ação assimétrica a 1e−8.

Reexecutei as duas contraprovas de proveniência: GN puramente escalar em duas linhas registra somente `python_scalar_gn_rows=2`; duas linhas na região terminal com avaliação inteiramente escalar registram somente `python_scalar_boundary_rows=2`. Em ambas o montador de proveniência registra `executed_in_rust=False`. Rejeições de VJP e avaliações internas de modelo isoladas não contam como chamadas Rust por si; o contador de reutilização RK4 é carregado após VJP nativo bem-sucedido. O contrato F7 existente continua utilizando ABI anterior se os callbacks opcionais ainda não estão conectados. A ligação do novo caminho da ABI no Worker é do WP06, a paridade da aplicação e o benchmark são do WP07; não há alegação de nova aceleração publicada, navegador real ou dispositivos físicos neste aceite.

## Checklist do Apêndice E

| Item | Área | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | Contrato | Símbolos adicionais; ABI anterior preservada, callbacks host isolados, uso válido no teste Rust/Wasm. | CONFORME |
| 2 | Diagnósticos | Proveniência | Oráculos escalares negativos não atribuem Rust; observação positiva por contadores reais e ensaio de ABI. | CONFORME |
| 3 | Oráculo | Matemática | Transição afim, trapézios e composição confirmados com fórmula e derivada por diferenças centrais. | CONFORME |
| 4 | Independência | F9 | Testes de F6 e referências independente analítica e GN escalar executadas separadamente. | CONFORME |
| 5 | Ownership | F6 | Diff limitado à área da frente, testes próprios e handoff; nenhuma fixture ouro alterada. | CONFORME |
| 6 | Ambiente | Perfil anunciado | CPython nativo e Wasm em Node; entrega é ABI, não um aceite do novo caminho do navegador. | CONFORME |
| 7 | Compatibilidade | Esquemas | Sem alteração de schema ou quebra dos pontos anteriores da ABI. | N/A |
| 8 | Evidência | Reprodução | Cadeia 10+15, build Wasm, oráculos, contraexemplos e execução real da ABI documentados. | CONFORME |
| 9 | Produto | Maturidade | Nenhum default, rótulo ou capacidade pública nova foi habilitado. | N/A |
| 10 | Limites | Risco residual | Ponte de navegador, medições pareadas e critérios de performance seguem em WP06 e WP07. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9, sem autoria do patch.
- Commit SHA auditado: `5abb1a3ecfed052533394772334d115ae9300d3f` (árvore `8b82ac2a0ed16cc798a7d6e2b634de07574684d8`).
- Data (UTC): 2026-12-20.
- Veredito F9: accepted exclusivamente no escopo WP-P13-PERF-04-F6-GREEDY.
