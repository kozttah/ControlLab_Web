# Handoff WP-UX11-05-F8-FUZZY-ANFIS-MULTIIO-UI

## 1. Escopo e rastreabilidade

A aba **5. Controle Fuzzy e ANFIS** preserva o identificador de navegação `fuzzy_ts` e o exemplo PD. O usuário pode editar entradas e saídas Mamdani/Sugeno, as regras correspondentes e fatias da superfície de controle. O painel ANFIS aceita CSV por arquivo ou colagem e reutiliza séries de um Dataset do Workspace. Permite selecionar, ignorar e atribuir funções às colunas, configurar cada partição e escolher os parâmetros de treinamento.

Referências: CL-DIR-001, CL-UX-DIR-001 §9.4, R-02, R-13, R-14 e R-26. Dependência aceita: WP-UX11-02-F7-FUZZY-ANFIS-CSV-BRIDGE. Ensaios associados: T-FZ-01, T-ANFIS-01 e T-UI-01.

## 2. Evidência científica e de integração

Em Chromium com o worker Pyodide da distribuição, a F9 adicionou uma entrada e uma saída ao PD Mamdani, acionou o editor tabular de cinco colunas de variáveis e selecionou a terceira entrada para o eixo horizontal, a primeira entrada fixa em 0,25 e a segunda saída. A interface renderizou o SVG de uma malha 7×7 e o registro da chamada real confirmou eixos, valor fixo e saída. O ensaio utiliza a resposta do motor sem substituí-la por um mock.

Para o ANFIS, a F9 carregou pela UI um arquivo com 81 amostras sobre uma malha uniforme de 9×9 em [−1,1]². As colunas físicas do CSV foram `ya,x2,junk,yb,x1`, com `ya=2*x1-x2` e `yb=x1+3*x2`. A coluna constante `junk` foi omitida. Para as entradas `x2,x1` foram escolhidas, respectivamente, três pertinências sino e duas gaussianas, com três épocas e fração de validação 0,2. O ensaio verificou o payload RPC, os nomes após o treino, a curva RMSE em SVG e a contenção da página a 390×844. O RMSE agregado ficou abaixo de 10⁻¹⁵ em treino e validação. Depois do treino, a inferência pontual do sistema exportado para a bancada em x2=0,37 e x1=−0,12 retornou ya=−0,6100000000000007 e yb=0,9899999999999999. O teste de compatibilidade exercitou o preset anterior e a exportação PathSim.

## 3. Execução

- `python3 -m pytest -q tests/unit/f5`: 153 testes aprovados.
- `node --test tests/unit/f7/fuzzy_anfis_bridge.test.ts`: integração RPC F7 aprovada.
- `python3 scripts/verify_fixtures.py`: 11 schemas, 7 fixtures ouro por hash e 4 exemplos verificados.
- Comando de aceitação do pacote: typecheck aprovado, 107 testes F8 aprovados, build de 42 ativos locais verificado. A regressão web completa aprovou 190 testes.
- Playwright em Chromium 158.0.8127.0 com Pyodide real: ensaio multi-I/O da seção 2, teste de arraste real de T-UI-01 e três regressões históricas da interface aprovados.
- SHA-256 de `web/dist/release-manifest.json`: `813d03a2320f6dbd6273c04ec6ade6da9bcf1fd6f39eb85b0d164ec515d08ca3`. SHA-256 do diff de implementação (`git diff --binary HEAD -- web tests/unit/f8` contra a base auditada): `d0053e05a0a98bad9d671ad1b1ab50cb320b6f46c67e9ea0eca8cfa298e71756`.

## 4. Checklist do Apêndice E

| # | Verificação | Evidência |
|---|---|---|
| 1 | API e consumidores | A UI utiliza o RPC F7 aceito com entradas e saídas nomeadas, eixos, valores fixos e partições por entrada. A F9 inspecionou o payload do navegador e o resultado do worker. |
| 2 | Status e falhas | Os erros de dados malformados e de dimensões recebem diagnóstico no painel de importação. O fluxo de cálculo utiliza o envelope RPC e o mecanismo de apresentação de erros da shell. |
| 3 | Referência analítica | A malha e as duas leis afins acima determinam os alvos antes do treinamento. |
| 4 | Confronto independente | Upload e treino foram exercitados no navegador pela F9 com duas leis distintas, ordem de colunas permutada e coluna descartada. O RMSE e o modelo devolvido foram verificados contra essas condições. |
| 5 | Ownership e oráculos | Os arquivos de implementação e testes ficam nos caminhos autorizados da F8. O diff contra a base preserva contratos, fixtures e tolerâncias dos oráculos. |
| 6 | CPython e Pyodide | A suíte de F5 e o ensaio de ponte em CPython complementam a avaliação de superfície e o treinamento no Chromium com Pyodide. |
| 7 | Compatibilidade de schema | O pacote usa campos do contrato aprovado no WP de F7. Permanecem disponíveis o treinamento com saída única, o preset e os seletores históricos do fluxo. |
| 8 | Logs e medições | A seção 2 especifica o experimento numérico, o critério e os resultados. A seção 3 identifica a distribuição auditada e os comandos executados. |
| 9 | Métodos experimentais | A interface identifica a natureza estática do aproximador fuzzy e apresenta métricas de treino e validação. O WP habilita a configuração dos métodos existentes da F5. |
| 10 | Limitações e próximos ensaios | Os testes unitários fazem parte deste pacote. A matriz de auditoria da fase, os oráculos adicionais e a suíte Playwright permanente do fluxo CSV multi-I/O estão previstos em WP-UX11-06-F9-PHASE11-UX-MULTIIO-AUDIT. |

## 5. Assinatura da auditoria independente

- **Veredito F9**: accepted
- **Revisor independente**: `f9-integration-qa`
- **Commit SHA auditado**: `114044136926444cbecae21ecef566b08a08d956` (base da árvore candidata identificada pelo manifesto e pelo diff acima)
- **Data (UTC)**: 2026-11-30T02:37:28Z

## 6. Revisão pós-aceite da matriz de regras e do ANFIS

A revisão testa a matriz como única representação para duas entradas, incluindo duas saídas editáveis na célula central. A inferência Sugeno com as duas entradas nulas devolveu −10 e 0,75, conforme os dois consequentes configurados. A sequência de dimensões 2→3→2→1 verificou a troca entre matriz e tabela. A interface mantém os recursos de edição para cada representação.

Um CSV com 81 amostras e duas leis afins independentes reproduziu as saídas −0,61 e 0,99 fora da malha de treinamento. O ensaio digitou as contagens, constatou o bloqueio de um ajuste com 300 colunas e 65 amostras de treino e retomou o treinamento com seis regras e 18 colunas. A prévia e os campos de configuração ficaram legíveis a 390 px. O mapa de colunas permaneceu dentro da largura disponível sem rolagem lateral.

Um Dataset do Workspace com 13 amostras e fração de validação 0,5 produziu sete amostras de treino e seis de validação. Isso verifica a paridade com o arredondamento do motor no empate. Com entrada constante, o total de amostras sustentava o tamanho do problema, e o motor detectou posto deficiente e a interface apresentou o diagnóstico. O painel identificou o resultado anterior como desatualizado até a conclusão do novo ajuste.

- Playwright em Chromium 158.0.8127.0 com Pyodide real, três testes aprovados em `tests/e2e/test_fuzzy_post_acceptance.py`.
- TypeScript, suíte web com 193 testes e build com 42 ativos verificados.
- CPython F5 com 153 testes. As sete fixtures ouro, 11 schemas e quatro exemplos foram verificados.
- Base auditada `b26b12d554db1ee1c2f7c1599b087cfdd8de953e`. SHA-256 do manifesto `dba3427ea0da330da03ae9e0add141136efad3069d525ed1e3edaaab64b37f18`. SHA-256 do diff F8 `5a6ef9adb708a7adb4694bacdc325a6e790222e92bdeecb557d746c44d8e96f0`. SHA-256 da regressão Playwright `32b0e24ac13ca2eaa21f55b03a4a2b98caafbc6946492b23e60c960004e1b600`.
- Parecer F9 da revisão `accepted`, em 2026-11-30T12:02:38Z.

## 7. Revisão pós-aceite da importação FML

A regressão Playwright confirma que o botão **Importar FML** aciona o seletor nativo por teclado e por clique. Encerrar a seleção sem arquivo não envia RPC de importação nem exibe alerta. Escolher o mesmo arquivo `.fml` duas vezes carrega o modelo e restaura as nove regras em ambas as tentativas. A regressão F8 confirma a importação do conteúdo colado pela ação **Importar texto FML**.

- Chromium 158.0.8127.0 com Pyodide real, quatro testes aprovados em `tests/e2e/test_fuzzy_post_acceptance.py` e três regressões históricas no mesmo build. Suíte web com 193 testes, build com 42 ativos e governança com 137 pacotes aceitos. Os 11 schemas, as sete fixtures ouro e os quatro exemplos foram verificados.
- Base auditada `dfb2398b5f188fe25cf7bbf7508713712195fb7e`. SHA-256 do manifesto `d7b1d6521a0390af36f01902b9e33ad78339d505a62da261ba49e1b6c6d8e33d`. SHA-256 do diff F8 `2f6843329faf48e70f096da22d5be36fada39c2888508ee74b541f13b9b6511d`. SHA-256 da regressão Playwright `33d68bf20e3c874cf9050291f055aa4f4c800e9ace54e8c2f171d6ef2da307a2`.
- Parecer F9 da revisão `accepted`, em 2026-11-30T17:54:41Z.
