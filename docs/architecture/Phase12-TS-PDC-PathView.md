# Fase 12 — Exportação TS/PDC para PathView

A [revisão do ADR-013](ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md) autoriza um perfil de exportação opt-in para simular uma malha TS/PDC no PathView. O alvo inicial é o PathView 0.21.0 com PathSim 0.31.0, conforme o lock de interoperabilidade. A capacidade só entra no produto após o aceite F9 do fluxo completo.

## Escopo inicial

- Modelo TS contínuo com premissas medidas calculáveis a partir do estado da malha simulada, controlador PDC confirmado para a mesma revisão do modelo e cenário de regulação autônoma com condição inicial explícita. A primeira entrega cobre a receita de não linearidade de setor suportada. TPMT e FEMT entram no mesmo perfil após evidência de reprodução de cada receita armazenada, incluindo operadores e triangulação aplicáveis.
- O diagrama usa o bloco oficial ODE com um callback gerado e expõe as trajetórias no Scope. O modelo preserva a convenção de sinal do controlador. Com $u=\sigma\sum_j h_j(x)K_jx$ e $\sigma\in\{-1,+1\}$, a dinâmica fechada é $\dot{x}=\sum_i h_i(x)(A_i x+B_i u)$. Para o ensaio de saída, usar $y=\sum_i h_i(x)(C_i x+D_i u)$ conforme o modelo exportado.
- Para a primeira entrega, premissas externas, código de callback fornecido pelo usuário, tempo discreto, saturação, referência externa e observadores ficam fora do domínio do perfil TS/PDC. O exportador informa o motivo e oferece o script PathSim quando o cenário já for atendido por ele. O bloqueio científico da ADR-006 para politopo incerto com premissas indisponíveis segue aplicável.
- A importação e o processamento de arquivos no ControlLab tratam o conteúdo executável como dados, mesmo quando os metadados afirmam origem ControlLab. O exportador gera código a partir de um template fixo e dados tipados. Identificadores do projeto ficam em metadados ou são serializados como literais, sem interpolação de texto livre em posições executáveis. O mesmo vale para nomes de nós, parâmetros de blocos e cenário, que passam pelo gerador do PathView.

## Critérios de aceite

| ID | Evidência |
| --- | --- |
| T-PDC-PVM-01 | Prova com arquivo construído pelo teste, registro oficial do PathView, conversão oficial e execução em PathSim. Dois estados, duas regras ativas, sinal positivo e negativo e referência própria em SciPy. |
| T-PDC-PVM-02 | Exportador de produção e RPC com opt-in explícito, geração determinística para a mesma entrada e verificação da revisão modelo/controlador, dados finitos, domínio e suporte da receita. Regressões sobre o perfil linear, script PathSim e erros existentes. |
| T-PDC-PVM-03 | Importação e reabertura passivas no CPython/Pyodide. Cobrir arquivos com código embutido ou metadados falsificados e tamanhos de entrada fora do domínio. Testar nomes e rótulos semânticos com caracteres de escape. |
| T-PDC-PVM-04 | Download real a partir da Aba 7, abertura do arquivo baixado na interface oficial do PathView, execução iniciada explicitamente e comparação independente de estados, atuação e saída na mesma grade temporal. Usar tolerância fixada antes da auditoria, publicar erros por sinal, receita e condição inicial. |
| T-PDC-PVM-05 | Roteiro reproduzível com projeto de exemplo, premissas, convenção de sinal, versões, passos para inspecionar/abrir/simular e alternativas para casos fora do perfil. Conferir manual Markdown, PDF A4 e Wiki. |

## WorkPackages

| WorkPackage | Frente | Entrega |
| --- | --- | --- |
| WP-PDC12-01-F9-PATHVIEW-ODE-PROBE | F9 | Prova independente da fronteira ODE/Scope no conversor oficial com as versões fixadas. |
| WP-PDC12-02-F1-PVM-EXPORT-RPC | F1 com apoio F7 | Perfil TS/PDC no exportador e no contrato RPC. A ponte entrega o artefato tipado para a UI e o fluxo de importação mantém a passividade. |
| WP-PDC12-03-F8-PDC-EXPORT-UI | F8 | Ação explícita na Aba 7 para o modelo e controlador confirmados, prévia do código, indicação de execução externa e download. |
| WP-PDC12-04-F8-PDC-PATHVIEW-GUIDE | F8 | Roteiro didático, manual ilustrado Markdown/PDF e entrada de navegação no Wiki, com o estudo de caso da fase. |
| WP-PDC12-05-F9-PDC-EXPORT-AUDIT | F9 | Oráculos independentes e E2E de todo o fluxo, incluindo a interface oficial do PathView, regressões, auditoria da documentação e parecer de fechamento. |

## Encerramento F9

O fluxo da Aba 7 ao botão **Run** do PathView oficial foi aceito em 01/12/2026 para regulação TS/PDC contínua por setor, com premissas medidas calculáveis a partir do estado e controlador confirmado na revisão da planta. As trajetórias de estado, atuação e saída foram comparadas com referências independentes para os dois sinais de realimentação. O [parecer de encerramento](../audits/handoffs/WP-PDC12-05-F9-PDC-EXPORT-AUDIT.md) reúne versões, tolerância, erros e regressões.

A opção conserva a identificação experimental na bancada beta. As receitas TPMT e FEMT compatíveis seguem o fluxo de scripts PathSim. O [roteiro ilustrado](../manual/Manual_de_Uso_ControlLab_Web.md#9-regulação-tspdc-setorial-no-pathview) explica a fronteira de execução e a configuração do passo fixo no editor.

O [estado do projeto](../../PROJECT_STATE.json) registra dependências, comandos de aceite e pareceres.
