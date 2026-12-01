# WP-PDC12-03-F8-PDC-EXPORT-UI — Prévia e download TS/PDC na Aba 7

Na Aba 7, **Exportar regulação TS/PDC para PathView (.pvm)** oferece uma prévia experimental após a síntese e o registro do controlador no Workspace. O cenário exige a condição inicial na ordem de estados da planta, a duração e o passo fixo em segundos. O motor recebe as referências exatas de planta e controlador e confere o domínio das premissas. Para outras receitas compatíveis, a bancada indica o script PathSim.

O texto do diálogo identifica o PathView 0.21.0 com PathSim 0.31.0 como ambiente da simulação iniciada pelo usuário. O download entrega os mesmos bytes que geraram a prévia, com tamanho e SHA-256 verificados. A aplicação confere novamente a síntese, a revisão do controlador e o cenário antes do download.

## Evidência

| Verificação | Resultado |
| --- | --- |
| TypeScript e suíte F8 | 110 testes aprovados, incluindo a regressão FEMT → script PathSim. |
| Teste da Aba 7 em Chromium e Firefox | Worker Pyodide real. Cobre LMI, registro, condição inicial ausente ou fora do domínio, prévia, download por teclado, retorno de foco, cenário alterado, síntese editada e script PathSim. |
| Aceite RPC da F1 | 60 testes aprovados, incluindo determinismo, versões do modelo, importação passiva e regressões lineares. |
| Build e manifesto | Build aprovado e inventário com integridade verificada para 42 ativos. |

O teste registra uma planta setorial de dois estados e dois vértices e sintetiza o PDC pelo motor. O arquivo baixado usa condição inicial [0.7, −0.25], duração de 0,5 s e passo de 1 ms. O teste compara o Python da prévia com o campo `codeContext.code` do arquivo baixado e confere as referências. Para reproduzir, instale as dependências fixadas do navegador, compile a distribuição web e execute `python -m pytest tests/e2e/test_phase12_pdc_pvm_ui.py -q`.

## Checklist do Apêndice E

| # | Evidência |
| --- | --- |
| 1 | A Aba 7 usa `io.export_pvm` pelo cliente do motor, com o contrato de WP-PDC12-02 e referências exatas. |
| 2 | O RPC mantém status, diagnóstico e proveniência. A interface comunica erros na condição inicial, no domínio ou em prévias obsoletas. |
| 3 | A bancada usa a síntese existente e o exportador já qualificado. Os testes F1 e o ensaio independente com SciPy do pacote anterior continuam aplicáveis. |
| 4 | O ensaio inspeciona o artefato baixado e seus metadados com um leitor JSON independente da prévia. |
| 5 | A implementação fica na F8. A F9 acrescenta a regressão do download e o parecer, preservando fixtures e tolerâncias científicas. |
| 6 | O exportador foi exercitado em CPython e pelo worker Pyodide nos navegadores. |
| 7 | O contrato RPC e o esquema do arquivo permanecem na versão 1.0.0. |
| 8 | O teste automatiza a reprodução do cenário, o acionamento por teclado e a comparação do artefato. |
| 9 | A Aba 7 identifica o perfil PathView TS/PDC como experimental. |
| 10 | O fluxo pela interface oficial do PathView e o oráculo completo de trajetórias ficam no WP-PDC12-05. O roteiro ilustrado constitui o WP-PDC12-04. |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: F9 (papel de integração e revisão assumido na sessão Codex)
- **Commit SHA auditado**: 146caae6fef4fb4f92476f7fd04faf4ea28cafcc (base com o diff deste pacote)
- **Data (UTC)**: 2026-12-01
