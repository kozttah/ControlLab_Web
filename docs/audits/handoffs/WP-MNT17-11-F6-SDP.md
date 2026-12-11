# WP-MNT17-11-F6-SDP · Handoff F9

**Escopo.** F6, Fase 1 da linha 2.0: separar responsabilidades no backend NumPy/SciPy nativo sem alterar método, precisão, tolerâncias, envelope, certificados ou o verificador independente. Base d01cdf64ee004151227795d580d6c3a933038b29; candidato 9f93cf39502898bb2d497d326e42d6af176f5c16.

Ordem auditada: instrumentação local ao contexto (27d5e6f), fatorações simétricas/Schur (ebdce79), depois cones, laços primal-dual/HSDE, certificados e pré-processamento (eb4ff6d; testes em 9f93cf3). A fachada continua dona da orquestração e dos pontos de integração, com reexports compatíveis. F9 verificou identidade AST em 51 definições/atribuições antes e depois, normalizando apenas a ordem dos nomes em imports locais; abrange os dois corpos de iteração, limites, tolerâncias e as constantes.

## Comparação antes e depois

- **CPython:** 18 casos iguais no mesmo ambiente, incluindo escada A–D em ambos os modos e quatro problemas de dimensionamento/escolha de Schur. Resultados brutos, certificados, verificação, resíduos e log de progresso têm o mesmo SHA-256, 03ab6a0627d889bf523bf3cf169d19e2cec12bb192a736cafed1f6b6e671d0ee, omitidas apenas chaves temporais. F9 repetiu o benchmark de CPU numa ordem base/candidato/candidato/base, BLAS com uma thread, duas sequências de dez amostras por caso após aquecimento.
- **Wasm:** mesmo Chromium/Pyodide fixado, máquina e problemas n=8 e n=16, builds verificados, oito amostras aquecidas intercaladas por problema e versão. Resultado bruto, auditoria e progresso coincidem, SHA-256 a581fc36ffbb7dadff919914367b8933703a52faacced951991941e086e64cb5, sem campos temporais. F9 também rodou G-0B no bundle real candidato.

| Caso | Métrica | Base (ms) | Candidato (ms) |
| --- | --- | ---: | ---: |
| n=8 empacotado | Medianas CPU das duas sequências (faixa) | 13,21–14,71 | 13,44–13,86 |
| n=16 Schur esparso | Medianas CPU das duas sequências (faixa) | 40,97–41,41 | 38,31–39,41 |
| n=20 Schur esparso | Medianas CPU das duas sequências (faixa) | 69,89–72,33 | 69,77–70,36 |
| n=16 Schur denso F3 | Medianas CPU das duas sequências (faixa) | 26,06–28,84 | 26,53–27,29 |
| n=8 Chromium | Mediana de parede aquecida | 79,60 | 85,60 |
| n=16 Chromium | Mediana de parede aquecida | 246,10 | 194,70 |

O tempo de parede variou substancialmente entre amostras (por exemplo, candidato/Chromium n=16: 135–409 ms). Não se conclui aceleração, regressão sistemática nem mudança de envelope com esse ensaio.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Fachada e imports compatíveis, contrato público inalterado. Testes F6, G-0B no browser e fluxo real de solve empacotado exercitam as fronteiras. |
| 2. | Comparação dos 18 casos conserva status, certificados, resíduos e iterações. Testes incluem erro, inconclusão, opções inválidas e limite de recursos. |
| 3. | Não houve otimização nova. Proteções de resolução por fatores sem inversão e ausência de atualização aliasada foram aplicadas a todos os novos módulos. |
| 4. | F9 resolveu independentemente o caso PSD 2×2 cuja fronteira dá ótimo −√3, erro absoluto menor que 1e-6 e dual validado em primal-dual e HSDE. Oráculos independentes preexistentes também passaram. |
| 5. | Nove caminhos permitidos: oito fontes de backend e um teste F6 adicional. Sem alterações de fixture, tolerância, expectativa preexistente ou verificador. git diff --check passou. |
| 6. | F9 repetiu 148 testes F6/remediação em CPython, todos aprovados, e o G-0B Chromium/Pyodide real (1 passou). Frente: 139 testes F6 e dois testes Chromium aprovados. |
| 7. | Nenhum schema, persistência ou perfil de contingência mudou. Os oito arquivos de produção no wheel verificado correspondem exatamente ao checkout auditado; G-0B conferiu exportações offline. |
| 8. | Resultados e hashes dos estudos pareados CPython/Wasm acima. Instrumentação em contexto preservada. F9 verificou cancelamento cooperativo nas consultas 1 e 3, com 0 e 2 callbacks, nos dois modos; exceção de callback não converteu solução válida em falha. |
| 9. | Nenhuma promoção de maturidade ou capacidade; envelopes e verificador independente permanecem os mesmos. O estudo Chromium não representa toda a matriz de navegadores. |
| 10. | Poda mecânica da dívida antiga do Ruff é da integração e não altera o método. Mantêm-se oráculos, CI A–G e verificação da publicação; tempos são descritivos, não limite novo. |

## 5. Registro de aceite

- Revisor independente: F9, revisão de integração.
- Commit SHA auditado: 9f93cf39502898bb2d497d326e42d6af176f5c16.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Aceite restrito à refatoração F6 verificada, sem aceite global de fase ou confirmação de deploy.
