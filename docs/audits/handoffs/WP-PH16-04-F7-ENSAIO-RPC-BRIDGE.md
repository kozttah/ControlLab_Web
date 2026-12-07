# Handoff F9 — WP-PH16-04-F7-ENSAIO-RPC-BRIDGE

Ponte e Worker para criação de PI e execução, mensagens de progresso/cancelamento e armazenamento por projeto, tipo, ID e revisão. Uma revisão usada por ensaio arquivado não pode ser sobreposta; a proteção também se aplica a fontes fornecidas inline.

Typecheck F7 e 104/104 testes, sem skips; 7 testes focados com CPython real, pinagem, replay, falha parcial, cancelamento e sincronização atômica de revisões restauradas no Worker. O ensaio integrado Wasm em Chromium comparou todas as séries/métricas a CPython em atol=10⁻¹⁰, isolou as duas falhas e confirmou retomada sem mudar o estado cancelado nem acessar rede externa.
[CI integrado (A–G e logs)](https://github.com/kozttah/ControlLab_Web/actions/runs/47845623646). Este registro não encerra o WP07.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | Tipos e chaves registradas definidos no contrato da Fase 16. |
| 2. Diagnósticos | Erro de transporte ou cancelamento não retorna série válida. |
| 3. Caso analítico | Acesso ao oráculo e comparação com dispatcher CPython. |
| 4. Independência | O mock usa fixtures independentes sem recálculo científico. |
| 5. Ownership | Alterações só em bridge/worker/storage e testes F7. |
| 6. Runtimes | Executado com CPython e Worker Wasm real. |
| 7. Versões | Aditivo; códigos e estrutura antiga mantidos. |
| 8. Evidências | 104 testes de ponte; evidência de corrida e cancelamento. |
| 9. Maturidade | Beta, não substitui produtor científico. |
| 10. Limites | Fontes ou snapshots inline que divergem da revisão arquivada são rejeitados. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `4f175b48c26dfd48eed2343810d944c9db51fb78`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
