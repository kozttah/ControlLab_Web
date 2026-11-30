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
