# WP-MNT17-05-F1-PVM · Handoff F9

**Escopo.** F1, Fase 1 da 2.0, refatoração da conversão, inspeção passiva, empacotamento e projeção/simulação de PVM v1.0.0. Base auditada `c3ba2a4f3b59f5ef29d7dd0f5648d6a03d006749`, que corresponde ao candidato F1-RPC aceito, e candidato PVM `2857b2fae618c33d959825f0baae76cdf5ca6cb0`. A API pública permanece na fachada `control_lab.io.pvm` e nos aliases de `control_lab.io`. Nenhuma mudança de domínio, hipóteses matemáticas, formato do produto ou versão.

F9 verificou independentemente `git diff --check`, os nove caminhos do pacote e a igualdade da AST de **51 nós executáveis de topo** (definições, sobrecargas e atribuições, incluindo os textos de callbacks gerados) entre o monólito e seus módulos sucessores. A comparação ignora posições e apenas ordena nomes em imports internos; nenhuma expressão científica, regra de inspeção ou constante mudou. Também confrontou byte a byte os oito fontes PVM no wheel produzido com os fontes do candidato.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | O teste de fachada verifica identidade entre os aliases públicos e as etapas de conversão, empacotamento, carga e projeção. A suíte RPC/IO aprovada inclui os contratos consumidos pela interface. |
| 2. | Os testes preservam a saída tipada e diagnósticos, incluindo rejeição de entrada inválida, parâmetros adulterados, versões não suportadas e topologia inviável; a importação declara `code_executed: false`. |
| 3. | As referências analíticas existentes não mudaram; a fachada foi testada em malha de um estado com (A_{{cl}}=-0{,}7), nos perfis contínuo e discreto. |
| 4. | Os dois ensaios da frente usaram conversor oficial fixado e oráculos por EDO ou recorrência síncrona independentes: 9 e 39 execuções aprovadas. F9 conferiu 22 arquivos PVM e 61 CSVs idênticos, e 22 scripts pvm2py idênticos removendo somente o carimbo de geração pvm2py. |
| 5. | O diff limita-se a `control_lab/io/` e `tests/unit/f1/`. Não alterou fixtures, tolerâncias, testes de oráculos, executor externo, derivações científicas ou fronteira de passividade. |
| 6. | F9: 79 testes de IO/PVM/fachada em CPython e 68 oráculos PVM aprovados. O wheel efetivamente produzido contém os módulos separados; CI A–G e evidência de execução no navegador ainda são exigidos para deploy. |
| 7. | Nenhum schema ou versão mudou. A leitura e as exportações nativas mantêm PVM v1.0.0 e a representação interna legada validada. A nova regressão confere bytes canônicos, SHA-256 e ciclo de leitura. |
| 8. | Evidências: inventário do diff, contagem AST, wheel e artefatos diferenciais acima; build verificada com 46 ativos. Este pacote não reporta ganho de desempenho. |
| 9. | Nenhuma maturidade promovida. Um arquivo recém-gerado não é rotulado como externamente verificado; os ensaios com o conversor fixado não equivalem a abrir a interface oficial do PathView. |
| 10. | No produto, entrada importada continua passiva e os testes F1 de não execução e de expressão adulterada passaram. Os ensaios externos executaram só código recém-gerado a partir de casos fixos confiáveis. Poda mecânica da dívida Ruff e validação CI permanecem na integração. |

## 5. Registro de aceite

- Revisor independente: F9, revisão de integração.
- Commit SHA auditado: `2857b2fae618c33d959825f0baae76cdf5ca6cb0`.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Aceite restrito ao pacote de refatoração F1 e ao domínio já suportado. Não é o aceite da fase nem dispensa o CI A–G, os oráculos de outras frentes ou as condições de publicação.
