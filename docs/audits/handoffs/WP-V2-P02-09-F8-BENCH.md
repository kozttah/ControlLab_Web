# Handoff F9 — WP-V2-P02-09-F8-BENCH

Parecer da bancada de controle ótimo na aplicação e Worker reais da prévia. Não é certificação de otimalidade contínua, limite medido de RAM do navegador ou aprovação para a versão estável.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Candidato restrito a módulos da interface e testes F8; não altera versão estável, deploy, solver nem contrato RPC. |
| 2. | Aba 8 integra a navegação e preserva ordem/seleção acessível das sete bancadas anteriores, verificadas antes e depois em 1.180 e 390 px pelo ponto de entrada publicado. Formulário segue estados/ações, dinâmica, alvo/custo, malha, síntese e observação. |
| 3. | Galeria do integrador 1D gera 17 nós e resíduo nodal zero no Worker Pyodide real. Sem nova versão de política durante a observação: 0,25 s termina em x=0,25; horizonte 0,75 s chega em t=0,5, x=0, custo 0,5, u=-1 enquanto aplicado. |
| 4. | Visíveis curva de média harmônica, séries de estado/ação em patamares e unidade, e mapa 2D com opção de elementos adaptativos. Galeria 2D com 81 nós e custo estruturado; limite de refinamento mostra política discreta convergida, resultado adaptativo parcial e aviso da última malha. |
| 5. | Símbolo matemático não declarado produziu erro tipado, marcou a entrada com aria-invalid e permitiu correção. Valor inicial saturado parou sem comando. Limite interno parcial não habilitou simulação. |
| 6. | Grade 1001×1001 recusada no preparo sem despachar síntese. A interface fala em estimativa, não medição de pico de RAM. Sem extravasamento horizontal em 390 px após traços, resultados, mapa e diagnóstico. |
| 7. | Arquivo .ctrlab criado por Guardar ensaio e Salvar, reaberto pela entrada nativa. Passo efetivo RK4 persistiu com campo opcional em branco; horizonte 0,75 reapareceu, política não. Versão leve omitiu observação e resultados; sem token no arquivo. |
| 8. | Comando exato de typecheck e testes Node repetido por F9: 309 passaram sem falhas ou skips, com CVXPY disponível. Build independente verificou 47 recursos. O cancelamento real de uma síntese com 19.683 nós reiniciou o Worker e a nova execução do integrador convergiu. |
| 9. | Verificado manifesto/integridade dos recursos. Sem requisição externa ou erro global JS nos dois percursos. Linter de DOM sem novos pontos de inserção dinâmica insegura no escopo. |
| 10. | Teste do pacote apresenta apenas observação nominal e indicadores amostrados. Firefox headless local não iniciou com sucesso no baseline devido ao ambiente gráfico; matriz completa e ensaio do deploy real pertencem ao fechamento F9 da fase. |

## 5. Registro da revisão

- Revisor independente: F9 (interface e gráficos).
- Commit SHA auditado: 6196e7c41643b745badde2f81a8c22dab592136b.
- Base: 8d4c7e7b0f4cc1aadbe96a8802da3f8e0176ace9.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
