# WP-PDC12-04-F8-PDC-PATHVIEW-GUIDE — Roteiro ilustrado do pêndulo setorial

O [manual em Markdown](../../manual/Manual_de_Uso_ControlLab_Web.md#9-regulação-tspdc-setorial-no-pathview) e o [PDF A4](../../manual/Manual_de_Uso_ControlLab_Web.pdf) mostram a derivação, a confirmação do PDC, a prévia passiva e o download real na Aba 7. Os arquivos auxiliares incluem o projeto, o .pvm e a série de referência. O projeto foi reaberto no ControlLab e a síntese foi repetida.

O .pvm foi aberto com **Open/Import** e executado com **Run** na interface oficial do PathView 0.21.0 com PathSim 0.31.0. O exemplo fixa a condição inicial [0.35, 0], a duração de 2 s e o passo de 2 ms. O editor usa passo inicial de 2 ms com RKCK54 adaptativo. A seleção de RK4 em Fixed permitiu repetir a grade de 2 ms no editor. A referência publicada compara o conversor oficial com RKCK54 explicitamente fixo e SciPy/DOP853 em 1.001 amostras. O maior erro absoluto em estados, atuação e saída foi 8,011 × 10⁻¹¹. Os três testes de regressão RPC/UI da Fase 12 passaram.

O PDF preserva links clicáveis para os materiais, tem paginação A4 e foi revisado página a página em imagem. A qualificação didática usa uma receita de setor e encaminha outras receitas compatíveis ao script PathSim. O parecer final de interoperabilidade pertence ao WP-PDC12-05.

## Publicação no Wiki

A seção [Regulação TS/PDC setorial no PathView](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico#regula%C3%A7%C3%A3o-tspdc-setorial-no-pathview) foi publicada no Wiki na revisão `9fc3fd353c7e0306222d4e4750bf7766253bb845`. A seção contém os links para o roteiro, o PDF A4, o projeto, o .pvm e o CSV.

## Checklist do Apêndice E

| # | Evidência |
| --- | --- |
| 1 | O roteiro foi reproduzido nas Abas 6 e 7 com o motor do build publicado e o RPC do pacote anterior. |
| 2 | O roteiro mostra a confirmação das revisões e como corrigir condição inicial inválida ou prévia obsoleta. |
| 3 | As equações do pêndulo e os dois pesos setoriais foram usados para construir uma referência independente. |
| 4 | O teste com PathSim e SciPy/DOP853 confrontou estados, atuação e saída na mesma grade. |
| 5 | A entrega altera documentação e materiais didáticos, preservando contratos, fixtures e oráculos anteriores. |
| 6 | O modelo, o controlador e o arquivo foram produzidos no Pyodide. O ensaio de referência foi executado em CPython. |
| 7 | O exemplo utiliza o perfil .pvm 1.0.0 com as versões fixadas de PathView e PathSim. |
| 8 | O PDF A4 inclui capturas reais, sinais observados e resultados de referência. O CSV fica disponível com o projeto e o diagrama. |
| 9 | A opção setorial está identificada como experimental e o roteiro explica a execução externa explícita. |
| 10 | A documentação registra a escolha de solver para passo fixo no editor e aponta alternativas por tipo de modelo. |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: F9 (papel de integração e revisão assumido na sessão Codex)
- **Commit SHA auditado**: 22f41193c67738e9acfe926da203ba378ec284a2 (roteiro, PDF e arquivos)
- **Data (UTC)**: 2026-12-01
