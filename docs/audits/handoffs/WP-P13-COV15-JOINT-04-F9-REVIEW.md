# Handoff — WP-P13-COV15-JOINT-04-F9-REVIEW

Parecer F9: **accepted** no escopo funcional histórico do Worker Chromium, em 22/12/2026 UTC. Aceite do rebase exato `f358bc37278a32fee970904eb417dc1c8eb23cee`, sem atribuir ao rebase a execução histórica. Ver [auditoria, identidades e artefato sanitizado](../FASE_13_COV15_JOINT_ENUM.md).

## Checklist do Apêndice E

| Item do Apêndice E | Evidência | Resultado |
|---|---|---|
| 1. Contrato | 108 combinações suportadas, 54 recusadas sem política; contratos públicos e tolerâncias preservados. | CONFORME |
| 2. Proveniência | Critic/teacher e ator nas etapas reais; LQR no mesmo RPC, não somente kernel auxiliar; classificação DE/CDE honesta. | CONFORME |
| 3. Oráculo | 6 oráculos e 5 testes de corpus independentes; 476 RPCs, 179 hashes únicos e replay de 39 testemunhas C/H/E. | CONFORME |
| 4. Paridade | 179/179 casos Worker (162 matriz e 17 complementares); comparação de ação, custo, valor e trajetória, sem alteração matemática. | CONFORME |
| 5. Ownership | Exato delta de quatro arquivos F9; blobs iguais à candidata realmente testada, estudos paralelos preservados. | CONFORME |
| 6. Gates | Run 51085040142, 32 etapas rc0; 6/6,179/179,5/5; nenhum skip, erro ou falha. | CONFORME HISTÓRICO |
| 7. Schema | Pinos independentes, comparador tipado, corpus integral revalidado, sem coerção de flags, alteração de política ou regra. | CONFORME |
| 8. Artefatos | ZIP sanitizado de oito membros, SHA-256 e manifesto 48 ativos verificados; dados brutos retidos no runner. | CONFORME HISTÓRICO |
| 9. Recursos | Nenhum limiar de RAM, cadência, tempo ou custo alterado; este gate não mede recursos nem desempenho. | CONFORME FUNCIONAL |
| 10. Falhas/recuperação | Run V4 reprovado preservado; os seis testes isolados V5, refusas marker/ABI/404, cancelamento e retry real passaram. | CONFORME |

CI padrão B/D/G com novas testemunhas e recibos atuais, todos os oito canais e verificação dos bytes servidos na preview permanecem pendentes após integração. Sem promoção do Automático, medição de desempenho, encerramento COV15 ou MAX20.
