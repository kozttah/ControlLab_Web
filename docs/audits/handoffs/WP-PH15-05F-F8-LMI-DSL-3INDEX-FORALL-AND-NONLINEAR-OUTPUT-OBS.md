# Handoff F8/F9 — WP-PH15-05F

**Base:** `498075717490ecfced2cd0cba61dea5e8f1f1c54`.
**Data:** 2026-12-07 (UTC).
**Parecer F9 independente:** `blocked_by_gate`. T-PH15-05F ainda não aprovado: falta executar a exportação MATLAB/YALMIP, não apenas revisar sua estrutura.

## Escopo

Aba 7: ampliação de `forall` a três ou mais índices, com limites independentes e guardas; fusão compara pares espelhados no mesmo domínio e mantém os demais índices fixos. A prévia conta relações da DSL após a guarda, antes da fusão e do desdobramento de igualdades em cones. O observador TS gera os termos diagonais e a soma cruzada **integral** (sem dividir por 2), preservando a base medida, a recuperação do ganho e o significado legado de `N` no observador. Os exportadores canônicos serializam os coeficientes e a margem do mesmo problema usado no editor numérico. Os scripts são baixados para execução externa, nunca executados na aplicação. O editor exige que o motor confirme a decomposição para resolver ou exportar e não reaproveita ganhos obtidos sob parâmetros diferentes.

## Evidência

- Oráculo independente, obrigatório: `CL_REQUIRE_PHASE15_05F=1 TS_OBS_05F_DSL=docs/audits/evidence/phase15-05f/observador.lmi node --test tests/oracles/phase15_ts_observer_cross.test.mjs`. Passou nos três testes, inclusive com DSL gerada no Chromium 158 pelo botão da Aba 7 e dados fornecidos ao Worker Pyodide; casos com 7 e 10 blocos (densos e packed) e contraprovas dos índices.
- F9 verificou, por cálculo matricial separado, todos os sete blocos de um caso com dois estados/uma saída, erro absoluto inferior a `1e-11`. Também conferiu 125 casos de contagem por enumeração independente e a fusão limitada ao valor apropriado de um índice espectador.
- `npm --prefix web run typecheck` e build de produção (46 artefatos locais): passaram. A suíte dedicada F8 cobre a prévia, fusão, fluxo da Aba 7 e a execução do CVXPY com 7 e 10 blocos.
- [DSL](../evidence/phase15-05f/observador.lmi), [CVXPY](../evidence/phase15-05f/observador.py) e [YALMIP](../evidence/phase15-05f/observador.m) foram capturados sem edição na mesma sessão. Os blocos seguem a ordem `P`, `(i,k)=(1,1),(1,2),(2,1),(2,2)`, `(i,j,k)=(1,2,1),(1,2,2)`.
- `python docs/audits/evidence/phase15-05f/verificar_cvxpy.py`: executado com CVXPY 1.9.4, sem solver; 7 cones, margem na origem de `-1e-4` em todos, erro absoluto máximo medido `0` nos vetores unitários.
- MATLAB/YALMIP indisponível no ambiente utilizado. A estrutura foi revisada, mas não conta como execução. De um MATLAB com o YALMIP no path, rode a partir da raiz:
  ```matlab
  run('docs/audits/evidence/phase15-05f/verificar_yalmip.m')
  ```
  O verificador não chama o solver. Ele testa as sete folgas na origem e nos vetores unitários, compara a margem e os coeficientes a `1e-9` e imprime a versão MATLAB. Anexe a saída, a versão/revisão do YALMIP e o SHA do commit candidato.

## Checklist do Apêndice E

| Item | Evidência ou limitação |
| --- | --- |
| 1. Contrato e consumidores | F8 mantém os DTOs e usa a mesma decomposição tipada do Worker. |
| 2. Diagnóstico e proveniência | O editor não resolve/exporta com dados de prévia nem publica ganhos de uma decomposição anterior. |
| 3. Caso analítico | [Tabela de referência escrita antes da implementação](../../architecture/Phase15-Engine-To-UI-Feature-Parity.md#t-ph15-05f--oráculo-independente-dos-termos-cruzados-do-observador-ts). |
| 4. Oráculo independente | Comparação F9 com cálculo analítico escalar e matricial; scripts não fornecem os valores de referência. |
| 5. Ownership e ouro | Código e testes de produto restritos à F8; handoff/evidência pelo Maestro. Sem alterações em contratos, fixtures ouro ou oráculos F9. |
| 6. CPython / Pyodide | Decomposição real na Aba 7 e exportação CVXPY executada fora do navegador; MATLAB/YALMIP pendente. |
| 7. Versões e schemas | Sem mudança de schema/RPC. Compatibilidade do limite legado verificada. |
| 8. Evidência anexa | DSL e scripts originais, comandos e verificadores numéricos acima. |
| 9. Maturidade | Sem promoção de maturidade ou alteração de método experimental. |
| 10. Limitação | Falta o runtime MATLAB/YALMIP para o teste obrigatório, documentado neste handoff. |

Não marcar `ACCEPTED_BY_F9` nem encerrar a Fase 15 até anexar a evidência do MATLAB/YALMIP ao commit integrado.
