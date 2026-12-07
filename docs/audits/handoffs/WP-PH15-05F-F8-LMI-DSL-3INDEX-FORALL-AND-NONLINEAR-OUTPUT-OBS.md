# Handoff F8/F9 — WP-PH15-05F-F8-LMI-DSL-3INDEX-FORALL-AND-NONLINEAR-OUTPUT-OBS

**Base:** `498075717490ecfced2cd0cba61dea5e8f1f1c54`.
**Data:** 2026-12-07 (UTC).
**Parecer inicial F9:** `blocked_by_gate` até a execução MATLAB/YALMIP. A evidência numérica de runtime foi obtida abaixo; o encerramento desse bloqueio está na seção 5.

## Escopo

Aba 7: ampliação de `forall` a três ou mais índices, com limites independentes e guardas; fusão compara pares espelhados no mesmo domínio e mantém os demais índices fixos. A prévia conta relações da DSL após a guarda, antes da fusão e do desdobramento de igualdades em cones. O observador TS gera os termos diagonais e a soma cruzada **integral** (sem dividir por 2), preservando a base medida, a recuperação do ganho e o significado legado de `N` no observador. Os exportadores canônicos serializam os coeficientes e a margem do mesmo problema usado no editor numérico. Os scripts são baixados para execução externa, nunca executados na aplicação. O editor exige que o motor confirme a decomposição para resolver ou exportar e não reaproveita ganhos obtidos sob parâmetros diferentes.

## Evidência

- Oráculo independente, obrigatório: `CL_REQUIRE_PHASE15_05F=1 TS_OBS_05F_DSL=docs/audits/evidence/phase15-05f/observador.lmi node --test tests/oracles/phase15_ts_observer_cross.test.mjs`. Passou nos três testes, inclusive com DSL gerada no Chromium 158 pelo botão da Aba 7 e dados fornecidos ao Worker Pyodide; casos com 7 e 10 blocos (densos e packed) e contraprovas dos índices.
- F9 verificou, por cálculo matricial separado, todos os sete blocos de um caso com dois estados/uma saída, erro absoluto inferior a `1e-11`. Também conferiu 125 casos de contagem por enumeração independente e a fusão limitada ao valor apropriado de um índice espectador.
- `npm --prefix web run typecheck` e build de produção (46 artefatos locais): passaram. A suíte dedicada F8 cobre a prévia, fusão, fluxo da Aba 7 e a execução do CVXPY com 7 e 10 blocos.
- [DSL](../evidence/phase15-05f/observador.lmi), [CVXPY](../evidence/phase15-05f/observador.py) e [YALMIP](../evidence/phase15-05f/observador.m) foram capturados sem edição na mesma sessão. Os blocos seguem a ordem `P`, `(i,k)=(1,1),(1,2),(2,1),(2,2)`, `(i,j,k)=(1,2,1),(1,2,2)`.
- `python docs/audits/evidence/phase15-05f/verificar_cvxpy.py`: executado com CVXPY 1.9.4, sem solver; 7 cones, margem na origem de `-1e-4` em todos, erro absoluto máximo medido `0` nos vetores unitários.
- **MATLAB Online/YALMIP (T-PH15-05F): passou numericamente.** MATLAB R2026b Update 2 (`26.2.0.3468271`), YALMIP `R20250626_fix2`, e `observador.m` sem edição do commit candidato `a1ec7bbf23784ad55489c8fd253edeaaa21b22bd`. A execução montou sete restrições. As sete folgas na origem foram `-0.0001`; os coeficientes nos vetores unitários coincidiram com a tabela de referência (erro absoluto máximo `0`, tolerância `1e-9`), sem chamar solver. A única correção no verificador foi contar as restrições com `length(Constraints)`, pois `numel` conta o objeto YALMIP, não as restrições que ele agrega. Nenhum workflow foi alterado.
  ```text
  lmi_0                  -0.0001    1.0    0    0
  lmi_1_i=1,k=1          -0.0001   -0.4   32    0
  lmi_2_i=1,k=2          -0.0001    5.6   36    0
  lmi_3_i=2,k=1          -0.0001    5.6    0   36
  lmi_4_i=2,k=2          -0.0001   11.6    0   40
  lmi_5_i=1,j=2,k=1      -0.0001    5.2   36   32
  lmi_6_i=1,j=2,k=2      -0.0001   17.2   40   36
  T-PH15-05F YALMIP: erro máximo 0; MATLAB 26.2.0.3468271 (R2026b) Update 2
  ```
  Para repetir, com o YALMIP disponível no path: `run('docs/audits/evidence/phase15-05f/verificar_yalmip.m')`.

## Checklist do Apêndice E

| Item | Evidência ou limitação |
| --- | --- |
| 1. Contrato e consumidores | F8 mantém os DTOs e usa a mesma decomposição tipada do Worker. |
| 2. Diagnóstico e proveniência | O editor não resolve/exporta com dados de prévia nem publica ganhos de uma decomposição anterior. |
| 3. Caso analítico | [Tabela de referência escrita antes da implementação](../../architecture/Phase15-Engine-To-UI-Feature-Parity.md#t-ph15-05f--oráculo-independente-dos-termos-cruzados-do-observador-ts). |
| 4. Oráculo independente | Comparação F9 com cálculo analítico escalar e matricial; scripts não fornecem os valores de referência. |
| 5. Ownership e ouro | Código e testes de produto restritos à F8; handoff/evidência pelo Maestro. Sem alterações em contratos, fixtures ouro ou oráculos F9. |
| 6. CPython / Pyodide | Decomposição real na Aba 7 e exportação CVXPY executada fora do navegador; MATLAB Online/YALMIP executado com erro máximo 0. |
| 7. Versões e schemas | Sem mudança de schema/RPC. Compatibilidade do limite legado verificada. |
| 8. Evidência anexa | DSL e scripts originais, comandos e verificadores numéricos acima. |
| 9. Maturidade | Sem promoção de maturidade ou alteração de método experimental. |
| 10. Limitação | Evidência de runtime acima, no mesmo código exportado do candidato. |

## Regressão verificada antes da integração

O navegador real confirmou que uma base sem premissas medidas e com vértices idênticos tem um ganho e um vértice de perturbação nulo. O editor agora aceita esse retorno certificado pelo motor sem substituí-lo por uma prévia. Passaram os dois E2E no Chromium: exemplo TS/observador com dois ganhos e cadastro pelo Workspace sem premissas medidas com um ganho. O caso manual do oráculo e os arquivos exportados não foram alterados.

## 5. Registro de aceite

- Revisor independente: F9 (revisão científica e parecer inicial); Maestro (registro da execução que encerra o bloqueio).
- Commit SHA auditado: `cac1aec883226c0ef386127eededacb760509099` (regressão de interface corrigida). O snapshot MATLAB auditado permanece byte a byte igual ao do candidato `a1ec7bbf23784ad55489c8fd253edeaaa21b22bd`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
- Escopo: **T-PH15-05F aprovado**. A execução dos sete blocos em MATLAB Online/YALMIP satisfez a única ressalva do parecer inicial. Este aceite não encerra a Fase 15 nem altera o CI.
