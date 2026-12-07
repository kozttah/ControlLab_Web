# Handoff F8/F9 — WP-PH15-06-F8-PHASE15-MANUAL-UPDATE

O Manual ilustrado agora tem a seção 12 para o fluxo da Fase 15, incluindo PRBS e seleção de ordem, síntese SISO, Espaço de Estados, interconexão e PVM passivo, observador TS com DSL de três índices, presets e composição PDC + observador. A seção 12.6 distingue o resultado nominal do estudo futuro da lei dinâmica não linear; não declara estabilidade conjunta. O índice de documentação navega diretamente aos novos roteiros.

O PDF foi regenerado do Markdown, preservando o conteúdo anterior, com 31 páginas A4, 33 figuras, 129 expressões e 1.124.714 bytes. Inclui imagem capturada do fluxo real no Chromium. A frente produtora conferiu o texto, o layout renderizado das novas páginas e 79 links/âncoras/figuras relativos. F9 verificou de forma independente as seções, a captura, os links de entrada, o tamanho A4 e a ressalva de nominalidade no texto extraído do PDF. `git diff --check` e `python scripts/project_governance.py` passaram.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | Manual habilita o uso dos fluxos existentes sem alterar RPC. |
| 2. Diagnósticos | Texto distingue validações, falhas e limitações do resultado nominal. |
| 3. Caso analítico | Remissão ao oráculo T-PH15-05F e aos coeficientes do caso documentado. |
| 4. Independência | F9 leu Markdown e PDF gerado; não usou apenas confirmação da frente. |
| 5. Ownership | Manual, índice e figura dedicados; contratos e ouro intactos. |
| 6. Runtimes | Captura em Chromium/Worker; roteiro distingue runtime Web e MATLAB externo. |
| 7. Versões | Edição Fase 15, mantendo fluxos e caminhos existentes. |
| 8. Evidência | 31 páginas A4, 33 figuras e 79 referências relativas verificadas. |
| 9. Maturidade | Resultado composto explicitamente nominal, sem alegação de execução não linear. |
| 10. Limitações | Auditoria integrada da fase e testes navegadores ficam no 07. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `b62ef64cb8d4281ab8e8af7c584fc999ba5c236a`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
- Escopo: documentação do T-PH15-06, sem encerrar a fase.
