# WP-P13-WG-PROD-04-F7-SESSION — Execução residente e bridge experimental C-only

Base 45116de65792c38a95395167ccfead471f37a958. Candidato 54075e87c6a81b8ab5e0f0622db8dc37f66743ce.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Perfil inicial C-only, VI conjunta, 6D/2 ações; delimitação explícita da rota. |
| 2 | Contratos novos preservam as operações legadas; nenhuma modificação EPI ou stable. |
| 3 | Preparação e entrada Worker separadas; validação C-only, sessão real programada, guarda WebGPU e cleanup; 33 testes combinados, TypeScript, Pyodide lifecycle/preflight real sem dispatch e sem alegar GPU executada. |
| 4 | Revisões F9 independentes confirmaram componentes, composição estrutural e recusa/cleanup. |
| 5 | Arquivos da frente listados em allowed_paths; schemas aditivos revisados F9. |
| 6 | Validação focalizada, TypeScript e Ruff; sem campanha de equivalência FP64. |
| 7 | Modelo físico, custos e perdas preservados; sem afirmar qualidade de uma política não treinada. |
| 8 | Guardas públicas, limites de dispositivo, falha fechada e encerramento de sessão. |
| 9 | Nenhuma medição de desempenho, atestação física nem alteração do Automático. |
| 10 | Coordenador autorizou ensaio direto na prévia com aviso explícito; PROD06 permanece pendente. |

## 5. Revisão independente

- Revisor independente: F9.
- Commit SHA auditado: 54075e87c6a81b8ab5e0f0622db8dc37f66743ce.
- Data (UTC): 2027-01-01.
- Veredito F9: accepted exclusivamente estrutural e para ensaio experimental na prévia por decisão do coordenador; não aceite funcional nativo, desempenho ou Auto.
