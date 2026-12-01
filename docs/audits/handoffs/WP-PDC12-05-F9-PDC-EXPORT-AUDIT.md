# WP-PDC12-05-F9-PDC-EXPORT-AUDIT — Encerramento da Fase 12

A auditoria aceita a exportação experimental de regulação TS/PDC contínua e autônoma por setor. As premissas são medidas e calculáveis a partir do estado. A malha usa controlador confirmado para a revisão exata da planta e condição inicial explícita dentro do domínio. O escopo desta fase está definido no [plano da Fase 12](../../architecture/Phase12-TS-PDC-PathView.md).

## Execução e comparação independentes

O ensaio resolve a LMI e confirma o PDC no Workspace, baixa os bytes pela Aba 7 e abre esse mesmo arquivo com **Open/Import** no PathView oficial 0.21.0. A simulação usa PathSim 0.31.0. A auditoria verifica que o pedido de simulação ocorre somente depois de **Run** e lê os canais do Scope devolvidos pelo backend do editor. Para controlar a grade temporal, usa **RK4** no grupo **Fixed**.

A referência em SciPy/DOP853 integra diretamente as equações originais da planta e avalia as pertinências setoriais de forma independente. O oráculo obtém os ganhos do controlador registrado no Workspace. As matrizes e o Python do arquivo exportado servem exclusivamente à simulação no PathView. A tolerância absoluta fixada antes do ensaio foi de 10⁻⁶ por amostra e canal. A rotina compara a grade, as dimensões e a finitude dos estados, dos comandos e das saídas.

| Modelo e sinal | Condição inicial | Duração / passo / amostras | Erro máximo em estados | Erro máximo em atuação | Erro máximo na saída |
| --- | --- | --- | ---: | ---: | ---: |
| Pêndulo, quatro regras, positivo | [0,35; 0] | 2 s / 2 ms / 1.001 | 2,279 × 10⁻¹¹ | 7,673 × 10⁻¹¹ | 6,366 × 10⁻¹² |
| qLPV MIMO afim, duas regras e D variável, negativo | [0,7; −0,25] | 0,5 s / 1 ms / 501 | 2,118 × 10⁻¹² | 1,085 × 10⁻¹² | 1,831 × 10⁻¹² |

O ensaio usa Chromium 158.0.8127.0, Pyodide 0.27.5 e SciPy 1.17.0. O SHA-256 do manifesto do build foi `7a85ecde381c12b1027ef315a9f7dbd5a960d3cb0df72a9e0f923dc61f3a7ee5`. O teste grava os erros, as versões e os hashes dos dois downloads em `reports/browser/phase12-pathview-*.json`, disponíveis como evidência dos jobs de integração. O cenário positivo foi reaberto a partir do projeto didático. O cenário negativo exige duas entradas, duas saídas e transmissão direta, para que verificar os estados também não oculte diferenças na atuação ou na saída.

## Regressões e documentação

| Critério | Evidência |
| --- | --- |
| T-PDC-PVM-01 e 02 | Protótipo qualificado no conversor oficial, perfil de produção aditivo e regressões de versões, referências, sinais, limites, exportação linear e script PathSim. |
| T-PDC-PVM-03 | Reimportação passiva em CPython e Pyodide, com verificação de metadados adulterados, código recebido como dados, rótulos escapados e limites de entrada. |
| T-PDC-PVM-04 | Dois downloads nativos da Aba 7, abertura no editor oficial, execução explícita e comparação do Scope com o oráculo a cada amostra. A prévia, o retorno de foco e os bloqueios de estado obsoleto têm regressões próprias. |
| T-PDC-PVM-05 | Manual Markdown, PDF A4 de 28 páginas, cinco figuras do cenário setorial, projeto reaberto, diagrama exportado, CSV de 1.001 amostras e revisão do Wiki `9fc3fd353c7e0306222d4e4750bf7766253bb845`. |

A verificação local aprovou 81 testes de integração, importação, exportação e segurança, além de 20 testes de governança e ownership. As verificações de TypeScript, schemas, fixtures, build e manifesto também passaram.

Para repetir o ensaio automatizado, instale as dependências de CI e de navegador, gere o build estático e execute `python -m pytest tests/e2e/test_phase12_pdc_pathview_export.py tests/security/ -q`. Os jobs E e G coletam o teste pelos diretórios de integração existentes.

A identificação experimental permanece na bancada beta. TPMT e FEMT continuam no caminho de scripts PathSim para casos compatíveis. A auditoria cobre a receita de setor e a fronteira entre a prévia passiva no ControlLab e a execução externa iniciada pelo usuário. O [manual ilustrado](../../manual/Manual_de_Uso_ControlLab_Web.md#9-regulação-tspdc-setorial-no-pathview) registra a escolha de RK4 fixo para reproduzir a grade no editor.

## Checklist do Apêndice E

| # | Evidência |
| --- | --- |
| 1 | O teste percorre a Aba 7, o RPC de exportação e o editor externo sem alterar o contrato. |
| 2 | As regressões conferem integridade, revisões, status, erro tipado, prévia e passividade. |
| 3 | Os modelos do pêndulo e do qLPV afim foram escritos diretamente para o oráculo. |
| 4 | SciPy/DOP853 e os sinais medidos no Scope permitem comparar a trajetória ponto a ponto. |
| 5 | A auditoria acrescenta testes e evidências, preservando as fixtures e tolerâncias anteriores. |
| 6 | A geração roda em Pyodide. O simulador externo e o oráculo rodam em CPython. |
| 7 | O formato .pvm permanece em 1.0.0 e as versões externas são fixadas. |
| 8 | Os relatórios registram hashes, hipóteses, grade, versões e erros máximos. |
| 9 | A bancada indica o perfil experimental e a execução externa. |
| 10 | O roteiro delimita as receitas, o domínio e os caminhos de exportação alternativos. |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: F9 (papel de integração e revisão assumido na sessão Codex)
- **Commit SHA auditado**: 76448efa895906ec404c1ea56a6d357365e7bdc3 (base de produção com o diff de auditoria)
- **Data (UTC)**: 2026-12-01
