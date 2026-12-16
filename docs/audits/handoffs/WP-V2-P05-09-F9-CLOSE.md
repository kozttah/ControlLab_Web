# WP-V2-P05-09-F9-CLOSE · Parecer independente F9

O candidato foi auditado quanto ao escopo de fechamento da Fase 5. Aceite científico e de interface do candidato, incluindo os ensaios de fechamento explicitados abaixo. Publicar o registro junto com os documentos e verificar a revisão efetivamente servida.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Operações novas exercitadas pelo Worker real; Chromium verificou UI GN ligada/desligada, download e reabertura, repetição com pesos idênticos e cancelamento. |
| 2. | Respostas apresentam causas, pesos, resumos e estados da bateria. O Worker Chromium real passou em três casos novos: saída com retorno na janela, não chegada no prazo e saída do domínio apesar de defeito de Bellman menor que 3e-9 nas duas sondas iniciais (crítico logit 20, continuação sentinela 1). |
| 3. | 25 referências racionais e tolerâncias fixadas antes da implementação. |
| 4. | Análises unitárias e reais independentes em 6/12/20D; complemento pareado seed 73 com GN ligada/desligada no mesmo desktop, problema 6D, duas atualizações, mesmas partidas: 2/2 em chegada, janela concluída e permanência ininterrupta nos dois modos, refinamentos aceitos 0 e 1.942, respectivamente. |
| 5. | Não foram relaxados gates, fixtures ou tolerâncias nesta auditoria. |
| 6. | Real Pyodide/Chromium: nove ensaios de Worker e memória, mais quatro provas novas em Chromium 158 (20,33 s). CI 49920075650 passou na tentativa 2 conforme evidência de publicação; a reexecução do job E cobre a regressão Firefox legada e não foi usado como evidência das novas provas Chromium. |
| 7. | Registro versionado e reabertura pelo navegador; trilhas completas podem ser regeneradas pela bateria. |
| 8. | Perfil Linux Chromium em viewport 1180/390 px: 20D, GN ligada, duas atualizações, cerca de 1,05/1,04 GB RSS da árvore do navegador; não é dispositivo móvel físico. |
| 9. | Prévia 64bd86de42dd1a6afa3f4a76255df5191ef2f643 traz aviso de aproximação, GN opt-in e bateria; canal estável permanece 42a0811 segundo manifesto conferido pelo coordenador. |
| 10. | README, índice e suplemento verificados no pacote de publicação; PDF de três páginas renderizado. Wiki Manual-didático em cd0a8033f7fc37664b4403df51757d22763784d3. Conferir os documentos no Pages após publicar; não declarar suporte móvel físico. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 64bd86de42dd1a6afa3f4a76255df5191ef2f643.
- Data (UTC): 2026-12-16.
- Veredito F9: accepted.

As quatro provas novas usam testes em tests/wasm/test_meshless.py (SHA-256 baf3a681d2853fda9bbb2130bcfd2c8ef33b548101d9a70eec9f8aac3062afa9), contra manifesto local SHA-256 12669adc8db7f3ea6cdee0e0f1405e10bd6b0b1eb6f8fbb8bf28d253fa70c665; não se confundem com o hash do Pages. O complemento local de B=1, B=8, GN e passo reduzido em CPython, seeds 17/23, 10 atualizações, não substitui a evidência de navegador ou o perfil de 64 épocas. O ensaio de h/2 chegou em 4/4 mas não manteve o alvo, apesar de RMS menor; não transferir a conclusão a outros modelos.
