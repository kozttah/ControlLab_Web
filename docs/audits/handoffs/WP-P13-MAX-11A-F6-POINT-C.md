# Handoff — WP-P13-MAX-11A-F6-POINT-C

## Escopo

Aceite restrito à implementação interna F6 do refit VI harmônico em duas etapas, point LQR, C isolada ou R+B+C, crítico congelado. Não habilita despacho F1, ponte F7 ou modo Automático; não é evidência Worker, Pyodide, desempenho, demais perdas ou treinamento conjunto. A trilha aditiva preserva COV15, MAX06/11/12 e a necessidade dos próximos gates 11B/C/D.

Base `1c7f7fb4445b51c39d1d3674d341778189c785ea`; F9 reaplicou o patch congelado SHA-256 `bd1d8e55935057e6b521ad4df9254c9271d6075bd70644a94ddd3b99346c5279` em árvore independente. Commit remoto de identidade da árvore científica auditada `d1b13a695d7dc34c4f6b507507b18b865f4585e5`, tree `e838f9d23a1667f54f5192a6d06b0d023a67c6ac`, filho exato da base. A referência fixa o candidato de quatro arquivos, que deve permanecer byte a byte no commit integrado; o handoff e a transição de estado não fazem parte da árvore científica original.

| Pós-imagem | SHA-256 |
|---|---|
| actor_loss_terms.py | `18300036b9c49f757b9b4823db3682aa471a310201e2a900ed56183fe9fedff3` |
| actor_loss_train.py | `c7bfb47ac753c66c7d3aff7008250d2bf7be373252bbc00692cd294b3cbb0cd5` |
| ellipsoid_vi.py | `77a603d5ad32b904a9fc2deed5c482bf60ca81c0bd8658658bb6a78ba33bfb47` |
| test_ellipsoid_vi_c_native.py | `c69a8b3a301b29a265e16558d846cdd4518eccc6ec7e69a99d00b25348166a2d` |

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | Interno F6 | Mantém assinaturas e DTOs; marcador privado de C exige refit point Rust, crítico fornecido e terminal/RK4/VJP/MLP disponíveis. Nenhuma rota F1/F7 foi ativada. | CONFORME |
| 2 | Status/diagnóstico/proveniência | CPython nativo | Casos quatro cruzamentos e falha de custo/domínio; contadores por C isolam amostragem, objetivo retido, VJP e LQR da execução do professor/R/B; replay host explícito. Cancelamento durante VJP não aplica Adam nem credita termo incompleto. | CONFORME |
| 3 | Testes analíticos | Método e derivadas | Enumeração escalar independente dos estados visitados, FD em parâmetros mantendo distribuição destacada, limites assimétricos de ação, derivada física, máscara de B e cálculo independente da primeira atualização Adam. | CONFORME |
| 4 | Oráculo independente | NumPy/Python | Paridade de quatro refits, C/R+B+C com pesos não unitários e LQR zero/quadrático; gradiente completo comparado à referência escalar e FD, momentos e parâmetros após Adam, crítico e hash imutáveis. | CONFORME |
| 5 | Ownership | F6 | Apenas três módulos de otimização e um teste novo alterados, verificação de pós-imagens e regressões históricas sem alteração dos oráculos. | CONFORME |
| 6 | CPython/Pyodide | Aceite localizado | O comando F6 exige CPython nativo e cargo; ambos executados. A prova real de RPC/Pyodide/Worker é o objeto explícito das etapas 11B/C/D, não deste aceite. | N/A |
| 7 | Schema | Sem alteração | Nenhum schema, migração, contrato público ou armazenamento foi alterado. | N/A |
| 8 | Artefatos/testes | Gate F6 | Comando exato do PROJECT_STATE realizado em árvore privada: governança 341/33/367; formato passou; cargo test 10/10, build release passou; 23 regressões, 9 novos testes JUnit sem skips/erros/falhas. Hashes do log/JUnit abaixo; tempo dos testes não é benchmark. | CONFORME |
| 9 | Experimental | Sem ativação pública | Marcador F6 privado; sem mudança de produto exposto, motor padrão, stable ou qualificação de desempenho. Provas faltantes permanecem nos próximos WorkPackages. | CONFORME |
| 10 | Limites | Falha e próximos gates | Recusa de outras perdas e capacidade ausente, replay escalar por bloco recusado sem crédito C nativo fictício, validação finita e cancelamento antes de Adam. Continuação F1/F7/F9 explicitamente exigida para ativação. | CONFORME |

Gate independente: comando `acceptance_cmd` do próprio pacote, Rust 1.100.1 e CPython, com lockfile. Regressões 23/23 em 19,20 s, testes C 9/9 em 13,03 s, JUnit: 9, 0 skipped, 0 failures, 0 errors. Log SHA-256 `ad38ea61663333b28912796c437552afc6efdc55ec036076583a3b14e5c76b01`; JUnit SHA-256 `cfa75a1f746489e42e78de699e3be70d0da52d05acf9a9ca17ec86a00f7978ca`. Logs brutos privados não publicados; as testemunhas reproduzíveis são os testes e os comandos versionados.

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F6.
- Commit SHA auditado: d1b13a695d7dc34c4f6b507507b18b865f4585e5.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para o escopo F6 CPython nativo e a árvore científica acima.

Sem aceite de F1/F7/F9 Worker, sem qualificação de tempo/memória, sem Auto e sem execução simultânea de novos fluxos na prévia.
