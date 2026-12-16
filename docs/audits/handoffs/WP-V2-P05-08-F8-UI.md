# WP-V2-P05-08-F8-UI · Parecer F9

Aceite da jornada de interface separada, não fechamento da Fase 5.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Prévia RPC antes do treino; operações distintas de treino e repetição da bateria. Chromium 6D real executou GN ligado e desligado. |
| 2. | Estado explícito de diagnóstico e denominadores; métricas de contato e janela separadas, gráficos temporais em detalhes sob demanda. Aviso experimental permanece. |
| 3. | Nenhuma referência ouro foi derivada da interface; caso piloto de 6D exercita a jornada. |
| 4. | Seis testes dirigidos do formulário passaram; ensaio navegador executou Pyodide/RPC, não mock do motor. |
| 5. | Alterações de apresentação e acoplamento do Workspace; não relaxa tolerâncias ou edita fixtures ouro. |
| 6. | Chromium real: dois ensaios passaram em 390 e 1180 px, sem overflow horizontal; repetição conservou hashes. Evidência colhida antes das últimas correções exclusivamente RPC; Firefox e nova compilação ficam no fechamento. |
| 7. | Registros sem malha e da malha separados; reabertura restaura pesos versionados e resumo, permitindo recuperar traços ao repetir a bateria. |
| 8. | Verificação dirigida com node --test tests/unit/f8/optimal_control_form.test.ts: 6/6. Jornadas em tests/e2e/test_meshless.py. |
| 9. | GN opt-in, desligado por padrão e invalida pesos quando alterado. Alternar opções ou revisar projeto invalida resultados vencidos. |
| 10. | Mudança só na bateria preserva pesos. Reabertura de arquivo real, cancelamento sob carga e perfis 12/20D ainda aguardam aceite de fechamento; não inferir estabilidade ou envelope de navegador. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: de743c558a5345f91863974a7d16745202369b10 (base do candidato; patch F8 SHA-256 27c5316d037ed472f971fe7030c0db2ea314f962888aafeea21b0bb3589598de).
- Data (UTC): 2026-12-16.
- Veredito F9: accepted.
