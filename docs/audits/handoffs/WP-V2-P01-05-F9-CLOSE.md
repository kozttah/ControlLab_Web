# Handoff F9 — WP-V2-P01-05-F9-CLOSE

## Escopo e evidência

Candidato de fechamento documental e de compatibilidade da Fase 1 da v2.0. O parecer encerra a Fase 1 e libera a execução dos pacotes da Fase 2 após registrar o aceite na fila; não registra um deploy novo nem anuncia a bancada. A fila canônica é PROJECT_STATE.json. A branch stable e o release 1.x não fazem parte do candidato.

- PR de validação: https://github.com/kozttah/ControlLab_Web/pull/4 (rascunho).
- Execução pull_request: https://github.com/kozttah/ControlLab_Web/actions/runs/48690297709 (oito jobs concluídos com sucesso: A, B nas duas matrizes, C, D, E, F e G). O merge sintético do PR, d351c410ad31a17e2b9bde3e40bb3739118145ae, tem exatamente a árvore ce8e89544d905d72f63ace035f72864eab8efb7e do candidato. E verificou 82 casos Chromium e a atualização offline em Firefox; G verificou 118 casos.
- Documentos do produtor: commit local 4ebbf8f534be26c4733fbaa367f3c9a29df9bdb6, quatro arquivos: README.md, docs/README.md, plano de fases v2.0 e relatório de compatibilidade. Não confundir este commit documental com o SHA integrado auditado abaixo.
- Wiki: revisão e45ef132def90c800ddff169fc2c82beb061269b, cuja publicação foi conferida pelo Maestro; sem declaração de encerramento. Nenhum diff em docs/manual/ e contracts/ contra o marco 2731fd784bb95ceb46671b8a8b72b0021ffd5277. Manuais e exemplos não precisaram de regeneração: os passos que instruem e os formatos publicados continuam os mesmos.
- Comando do produtor para o WP: python scripts/project_governance.py && python -m pytest -q tests/integration/ && npm --prefix web run typecheck. Governança 204/215, 29 integrações passaram sem skips em 50,99 s e tsc saiu 0. O ensaio antecede a assinatura e não substitui o CI do candidato integrado.
- Baseline aceita da manutenção: main 9cee44294dd59aae8e3d97cb3a23bfe25e2caa82, execução 48687927776: A, B (core/no SDP e SDP disponível), C, D, E, F e G, oito jobs verdes. E2E Chromium: 82; ciclo de vida Firefox também validado; G: 118. Jornada independente direcionada anterior: 7/7 na baseline. Nenhum desses números é atribuído à execução do candidato final.
- Limitação preexistente: exportação PNG no Chromium bloqueada pela CSP em imagens blob:. Foi reproduzida no predecessor e no candidato da extração de gráficos, sem mudança da CSP. Preferir SVG; não se declara que PNG foi corrigido.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Fechamento sob F9; candidato documenta alterações herdadas e verificações sem modificar algoritmo ou API no patch de documentação. |
| 2. | Documentadas a entrada pública de preview, compatibilidade e limitação PNG; sem mudar erros tipados nem proveniência. |
| 3. | Nenhum cálculo novo no WP; evidência científica integra a baseline e os gates do candidato final. |
| 4. | Evidência de compatibilidade, sem equivaler uma linha de base verde a aceite do candidato. |
| 5. | Sem mudança de tolerâncias, CSP, contratos, fixtures ou manuais no WP documental; diff limpo na candidatura. |
| 6. | Sete jornadas reais direcionadas passaram tanto na baseline (90,05 s) quanto no candidato exato (85,15 s): comparação e replay, relatório PRBS, exportação PathView, persistência LMI/ctrlab e três regressões de recuperação do Worker. |
| 7. | Contratos e manuais preservados byte a byte em relação ao início da fase; Wiki revisada separadamente. |
| 8. | Governança, TypeScript e 29 testes de integração passaram no commit documental e na árvore candidata. CI A–G concluído com sucesso na árvore comparada, com build e inventário de 47 ativos. |
| 9. | Registra risco PNG antigo sem alterar política de segurança nem confundir preview e stable. |
| 10. | Os comprovantes da Wiki, a identidade do candidato, os resultados dos navegadores e os oito jobs verdes acima sustentam o aceite. A liberação da fila não equivale à entrega da bancada. |

## 5. Registro da revisão

- Revisor independente: F9 (validação do candidato integrado e dos oráculos).
- Commit SHA auditado: 12f232ab1750099935463d135ad768e14e581183.
- Árvore esperada: ce8e89544d905d72f63ace035f72864eab8efb7e.
- Base: 9cee44294dd59aae8e3d97cb3a23bfe25e2caa82.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
