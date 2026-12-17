# WP-V2-P08-03-F6-TRIM · Parecer F9

Aceite local do pacote produtor; integração e publicação ficam nos respectivos gates.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Entrada de equilíbrio sem deslocar o ponto, com escalas e limites explícitos. |
| 2. | Casos inválidos são recusados; evidências distinguem margem, resíduos e natureza da verificação. |
| 3. | Oráculos foram escritos antes da integração; a Riccati escalar vem de completar quadrados. |
| 4. | Vínculo independente com o caso x+=x+u-0,25: u*=0,25, P=√3, K=√3−1, rho=0,1636225721. |
| 5. | Sem ajustes de tolerância de testes legados. Módulos isolados em optimization/optimal_control. |
| 6. | CPython verificado; paridade do Worker aguarda integração. |
| 7. | Nenhuma alteração de persistência neste pacote. |
| 8. | Nove testes focados aprovados entre trimagem, Riccati e oráculos. |
| 9. | Resultado é verificação numérica amostrada, não certificado da planta não linear. |
| 10. | O mapa implícito de trapézio verifica instantes de amostragem; não atribuir segurança interamostral. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 8d1a6d7a4c0f0e773dfd8f39c689505a797f6afe.
- Commit isolado da auditoria: 74fd012985f7cd6d3df2d1bdf2ee1683bf948e7a.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
