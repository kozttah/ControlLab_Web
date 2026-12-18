# WP-V2-P10-08-F1-RPC · Parecer F9

Parecer **restrito a este pacote**. Árvore verificada independentemente no GitHub: `f84a2d8c83fcb880687106a14ab3c19a6f84f080`. Este parecer não constitui o fechamento da fase nem confirma entrega no Pages.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Orçamento do professor e das trajetórias separado; refit não realiza épocas de crítico e rejeita referência incompatível. |
| 2. | Diagnóstico de malha fechada separado de ajuste, com recusa explícita de orçamento. |
| 3. | Oráculos independentes aprovados no WP10-01 antes do aceite do motor. |
| 4. | Confronto analítico com a implementação e ensaio real Chromium/Pyodide; não se usa o runtime como oráculo de desempenho. |
| 5. | Ownership separado e nenhuma tolerância legada alterada para aprovação. |
| 6. | 2 passed no comando exato do pacote. |
| 7. | Arquivo legado não tem migração forçada. O refit confere a identidade da planta e do crítico, preservando tensores. |
| 8. | Evidências nos arquivos test_actor_loss_*.py; 54 regressões da malha, incluindo 5D. |
| 9. | D16 é uma sugestão editável para VI em projetos novos sem malha, sem migração forçada dos legados e sem garantia de desempenho. |
| 10. | Distinguir ensaio leve Pyodide e 28 casos VANT CPython. Não inferir estabilidade, vantagem geral, capacidade do aparelho ou tempo do perfil padrão. |

## Evidência específica

O RPC recusa orçamento ou crítico incompatível e preserva ambos os hashes e pesos do crítico no refit com topologia do ator alterada; orçamento de refit registra zero épocas de crítico.

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 027786bf7645395f82a9166638d875594f31c4e3.
- Data (UTC): 2026-12-18.
- Veredito F9: accepted.
