# Handoff F9 — WP-V2-P02-07-F1-RPC

Parecer restrito aos contratos runtime/canônicos, sessão da síntese e persistência do motor CPython compartilhado. Não constitui aceite de Worker, navegador, cache offline ou deploy.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Sete arquivos dentro dos caminhos autorizados, sem mudança dos algoritmos F6, estado ou deploy. |
| 2. | Schema condicional específico atribui payload distinto às três operações. Validei envelopes puros e a forma do Worker com referências JSON Schema resolvidas por registro exclusivamente local. Campos extras, token ausente ou malformado são rejeitados também no despacho. |
| 3. | Integrador retomado com o mesmo token: 0,25 s encerra no horizonte com x=0,25; 0,75 s chega em t=0,50 s, x=0, e ambas as observações compartilham valor inicial 1/3. O teste do produtor impede recomputação da HJB. |
| 4. | O token só autoriza no processo da síntese, mesma configuração normalizada, projeto e revisão. Testei falsificação, revisão e projeto cruzados, dinâmica e revisão do modelo alteradas; preparação não fornece token. Mudar observação não altera a configuração de síntese. |
| 5. | Política parcial não fornece token. Caso adaptativo com solução nodal convergida, mas limite da malha, continua explicitamente parcial no solve; reutilização da aproximação da última malha ecoa adaptive_status e aviso também no rollout. Isso não anuncia tolerância adaptativa atingida. |
| 6. | Callback reporta evolução; cancelamento após sinal de progresso retorna erro tipado e não deixa um resultado aproveitável. Protocolo de término/reinício e progresso efetivo no Worker permanecem na próxima frente. |
| 7. | Armazenamento .ctrlab completo e leve exercitado pelo RPC existente. Importação conserva registro histórico e exige recálculo; versão leve retém só configuração; token, valores/política nodal e objetos do motor não vazam para o snapshot de síntese. |
| 8. | Comando exato python -m pytest -q tests/unit/f1/test_optimal_control_contract.py tests/unit/f1/test_optimal_control_rpc.py: 35 passaram sem skips em 0,94 s. Sondagens independentes e git diff --check passaram no hash auditado. |
| 9. | Traçado recusa caso acima do teto; grade 81×3 retorna plot 65×3 com valores finitos nativos. Teste de 9.000 linhas de progresso retém no máximo 512 e preserva primeiro/último e ambos os lados das transições de nível. Não se promete orçamento de RAM real com isso. |
| 10. | F7 deve manter a revisão confirmada para reaproveitar solução, distinguir resultado parcial e desacoplar snapshot portátil de token volátil; F9 ainda deve executar os fluxos de navegador/offline/cancelamento. |

## 5. Registro da revisão

- Revisor independente: F9 (RPC e persistência passiva).
- Commit SHA auditado: ba08373bca3fdf387f7ce376f5f0b207e210cc3d.
- Base: dd5ed425652a7405d3509f72f575de0dfa26ca77.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
