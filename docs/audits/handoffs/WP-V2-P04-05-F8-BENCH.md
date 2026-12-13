# WP-V2-P04-05-F8-BENCH · Montar pesos, meta, escala, Nyquist e análise de desempenho do controlador

Registro do parecer independente F9 sobre a árvore `6f8860a350ad75af3716b0ef13abf2e676f35a4f`. O aceite para integração é exclusivo da main/prévia e condicionado ao [CI A–G do mesmo candidato](https://github.com/kozttah/ControlLab_Web/actions/runs/49148129006), confirmado nos oito jobs e na jornada do Firefox. Este aceite não prova publicação.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Pesos por canal sem remover saídas medidas, meta LMI e integral seletivo visíveis. |
| 2. | Nyquist usa o K já selecionado; o gráfico e a tabela acessível mantêm origem crítica explícita. |
| 3. | Roteiro passa pela comparação de desempenho com o mesmo K, sem ressintetizar. |
| 4. | Progresso, cancelamento, recuperação e novo cálculo após reabertura na jornada real. |
| 5. | Resolução absoluta dos coeficientes de K e inventário de escrita DOM preservados. |
| 6. | CI A–G do candidato com Chromium e Firefox; sem dispensar checks anteriores. |
| 7. | Comportamento e limites declarados na proposta e contrato; não equivale a μ exato ou ótimo global. |
| 8. | Roteiro de reprodução independente e verificação do produto são evidências distintas. |
| 9. | Compatibilidade de uso com Workspace/arquivos já existentes e recálculo de certificados. |
| 10. | Documentação de uso preparada; Wiki, verificação pública e versão estável são gate do WP06. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: 360fe5a54c0df2d747c2736a5411b09c7ca82d4a.
- Data (UTC): 2026-12-13.
- Veredito F9: accepted.
