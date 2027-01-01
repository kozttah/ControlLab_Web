# ControlLab Web 2.0 · Fases e WorkPackages

**Abertura:** 10/12/2026 · **Linha de trabalho:** `main` · **Registro executável:** [PROJECT_STATE.json](../../PROJECT_STATE.json). Esta abertura cadastra e ordena a fila. Não dá aceite, não consome rodada de execução e não muda a 1.x.

## Fase 1 · Refatoração e limpeza

Refatorar por responsabilidade antes de ampliar o produto. Os 13 pacotes pendentes da [fila de manutenção pós-Fase 17](../audits/MAINTENANCE-QUEUE-POST-PHASE17.md) foram incorporados à Fase 1, **com os mesmos IDs**, sem duplicação. O inventário inicia a fase; os cinco novos itens cobrem baseline, limpeza no núcleo e na interface, revisão de testes e fechamento. Preservar o comportamento das jornadas suportadas, esquemas `.ctrlab`, formatos, exportações, tolerâncias e oráculos independentes. Dividir por coesão e dependências, não por quantidade de linhas. Só retirar código ou teste com evidência de desuso ou substituição equivalente. Se aparecer mudança de comportamento necessária, abrir pacote corretivo próprio.

| WorkPackage | Resultado | Dependências |
| --- | --- | --- |
| `WP-V2-P01-01-F9-BASELINE` | Inventariar dívida e fixar a referência de regressão | `WP-PH17-09-F9-GATE` |
| `WP-MNT17-01-F9-QUALITY` | Consolidar barreiras de tipagem, formatação e lint web | `WP-PH17-09-F9-GATE`, `WP-V2-P01-01-F9-BASELINE` |
| `WP-MNT17-02-F8-DOM` | Reduzir HTML dinâmico nas telas do navegador | `WP-MNT17-01-F9-QUALITY` |
| `WP-MNT17-03-F9-ERRORS` | Auditar capturas amplas e retornos silenciosos no Python | `WP-PH17-09-F9-GATE`, `WP-V2-P01-01-F9-BASELINE` |
| `WP-MNT17-04-F1-RPC-MODELS` | Modularizar dispatcher e modelos canônicos por família | `WP-PH17-09-F9-GATE`, `WP-V2-P01-01-F9-BASELINE` |
| `WP-MNT17-05-F1-PVM` | Separar conversão, inspeção e empacotamento de PVM | `WP-MNT17-04-F1-RPC-MODELS` |
| `WP-MNT17-06-F5-OBSERVER` | Separar responsabilidades em observadores TS | `WP-MNT17-03-F9-ERRORS` |
| `WP-MNT17-07-F7-PROTOCOL` | Separar tipos e validadores do protocolo do Worker | `WP-MNT17-04-F1-RPC-MODELS` |
| `WP-MNT17-08-F8-VIEWS` | Separar preparação e apresentação nas bancadas LMI, TS e estados | `WP-MNT17-02-F8-DOM`, `WP-MNT17-07-F7-PROTOCOL` |
| `WP-MNT17-09-F8-WORKSPACE` | Separar no Workspace seleção, ações e apresentação | `WP-MNT17-08-F8-VIEWS` |
| `WP-MNT17-10-F8-CHARTS` | Separar interação dos gráficos e estilos das bancadas | `WP-MNT17-09-F8-WORKSPACE` |
| `WP-MNT17-11-F6-SDP` | Modularizar o solver SDP nativo sem alterar o método | `WP-MNT17-03-F9-ERRORS`, `WP-MNT17-10-F8-CHARTS` |
| `WP-MNT17-12-F9-GOV` | Avaliar a cota de manutenção e registrar decisão de governança | `WP-PH17-09-F9-GATE`, `WP-V2-P01-01-F9-BASELINE` |
| `WP-MNT17-13-F9-CLOSE` | Auditar a fila de manutenção herdada da Fase 17 | `WP-MNT17-05-F1-PVM`, `WP-MNT17-06-F5-OBSERVER`, `WP-MNT17-10-F8-CHARTS`, `WP-MNT17-11-F6-SDP`, `WP-MNT17-12-F9-GOV` |
| `WP-V2-P01-02-F1-CLEAN` | Consolidar duplicações e retirar código sem uso no núcleo | `WP-MNT17-05-F1-PVM` |
| `WP-V2-P01-03-F8-CLEAN` | Eliminar duplicações e caminhos mortos na interface | `WP-MNT17-10-F8-CHARTS` |
| `WP-V2-P01-04-F9-SUITES` | Consolidar suítes redundantes e auditar o que pode ser retirado | `WP-MNT17-13-F9-CLOSE`, `WP-V2-P01-02-F1-CLEAN`, `WP-V2-P01-03-F8-CLEAN` |
| `WP-V2-P01-05-F9-CLOSE` | Fechar a refatoração 2.0 e liberar a fase de controle ótimo | `WP-V2-P01-04-F9-SUITES` |

As remoções passam por inventário de chamadores e mapa de cobertura. Não remover testes científicos, negativos, de segurança, persistência ou navegador apenas por duplicação nominal. Cada frente só altera seus caminhos; a F9 valida sem alterar o código científico para obter aceite. Permissões para branches, arquivos históricos ou remoções irreversíveis não são concedidas por esta abertura.

## Fase 2 · Bancada de controle ótimo harmônico

**Estado da bancada beta:** implementação verificada no [aceite de interface F9](../audits/handoffs/WP-V2-P02-09-F8-BENCH.md). O [suplemento de uso](../manual/Suplemento_Controle_Otimo_2.0.md) mostra uma primeira jornada. Para o veredito dos gates de fechamento, consulte o estado executável; o aceite de interface não confirma publicação.

A [proposta técnica v0.3](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md) é a referência desta bancada. Usar os exemplos e a implementação Python do projeto de pesquisa como orientação, junto ao artigo e a oráculos independentes. Não incorporar código, dados, tabelas ou artefatos do repositório privado ao projeto público sem autorização e licença compatível.

Escopo: HJB estática de horizonte infinito, alvo absorvente, um único objetivo, estágio positivo e tempo mínimo quando o custo não for informado. Síntese trapezoidal no estado e no custo, busca discreta de ações, malhas uniforme e adaptativa inspirada em Grüne, visualização e simulação da política já calculada. **Python no Pyodide atual**, sem troca de runtime, módulo Wasm adicional ou lei por gradiente como substituta da busca.

| WorkPackage | Resultado | Dependências |
| --- | --- | --- |
| `WP-V2-P02-01-F9-ORACLES` | Fixar oráculos independentes, limites e perfis de aceite | `WP-V2-P01-05-F9-CLOSE` |
| `WP-V2-P02-02-F1-CONTRACT` | Definir modelo declarativo, custo e persistência | `WP-V2-P01-05-F9-CLOSE` |
| `WP-V2-P02-03-F6-TRANSPORT` | Implementar malha uniforme, passo trapezoidal e transporte | `WP-V2-P02-01-F9-ORACLES`, `WP-V2-P02-02-F1-CONTRACT` |
| `WP-V2-P02-04-F6-POLICY` | Resolver HJB estática monoobjetivo por iteração de política | `WP-V2-P02-03-F6-TRANSPORT` |
| `WP-V2-P02-05-F6-ADAPTIVE` | Implementar malha adaptativa inspirada em Grüne | `WP-V2-P02-04-F6-POLICY` |
| `WP-V2-P02-06-F6-ROLLOUT` | Simular a política estacionária com horizonte de observação | `WP-V2-P02-04-F6-POLICY` |
| `WP-V2-P02-07-F1-RPC` | Registrar contratos e operações de preparação, síntese e simulação | `WP-V2-P02-05-F6-ADAPTIVE`, `WP-V2-P02-06-F6-ROLLOUT` |
| `WP-V2-P02-08-F7-WORKER` | Executar no Worker Pyodide com limites, progresso e cancelamento | `WP-V2-P02-07-F1-RPC` |
| `WP-V2-P02-09-F8-BENCH` | Montar bancada, gráficos, simulação e exemplos de Galeria | `WP-V2-P02-08-F7-WORKER` |
| `WP-V2-P02-10-F9-CLOSE` | Auditar a bancada e fechar a documentação da fase | `WP-V2-P02-09-F8-BENCH` |

As raízes da Fase 2 dependem do aceite de `WP-V2-P01-05-F9-CLOSE`. Consulte o [PROJECT_STATE.json](../../PROJECT_STATE.json) para saber quais pacotes estão elegíveis na revisão que você está usando. A [nota de compatibilidade da Fase 1](../audits/ControlLab_Web_2.0_Fase1_Compatibilidade.md) reúne o escopo documental e os limites observados; não é parecer de aceite. O limite de 5 estados não dispensa tetos de nós e ações; a F9 valida a memória medida, a adequação em celular e as jornadas reais antes de anunciar capacidades. Cada fase fecha com evidências, README, Wiki e manuais revisados, ou com bloqueios documentados.

Fechamentos: [Fase 1](../audits/handoffs/WP-V2-P01-05-F9-CLOSE.md) e [Fase 2](../audits/handoffs/WP-V2-P02-10-F9-CLOSE.md). A bancada de controle ótimo está na [prévia 2.0](https://kozttah.github.io/ControlLab_Web/preview/); a linha estável 1.x não foi promovida.

## Fase 3 · Robustez com incerteza explícita na bancada MIMO

A [proposta técnica](ControlLab_Web_2.0_Robustez_MIMO.md) define as três topologias, os blocos cheio e diagonal, e os gates. O perfil inicial é contínuo. A fase candidata não altera a linha estável.

| WorkPackage | Resultado | Dependência |
| --- | --- | --- |
| `WP-V2-P03-01-F3-LFT` | Construir os mapas de retorno e analisar bloco cheio | `WP-V2-P02-10-F9-CLOSE` |
| `WP-V2-P03-02-F3-SYNTH` | Sintetizar para bloco cheio com teste conjunto | `WP-V2-P03-01-F3-LFT` |
| `WP-V2-P03-03-F3-DK` | Analisar incerteza diagonal e sintetizar por D–K constante | `WP-V2-P03-02-F3-SYNTH` |
| `WP-V2-P03-04-F1-RPC` | Expor análise, síntese e controlador canônico no RPC | `WP-V2-P03-03-F3-DK` |
| `WP-V2-P03-05-F7-WORKER` | Resolver revisões de planta e controlador no Worker | `WP-V2-P03-04-F1-RPC` |
| `WP-V2-P03-06-F8-DIAGRAM` | Montar os diagramas e separar as jornadas nominal e robusta | `WP-V2-P03-05-F7-WORKER` |
| `WP-V2-P03-07-F9-CLOSE` | Auditar ciência, navegador, documentação e a prévia | `WP-V2-P03-06-F8-DIAGRAM` |

## Fase 4 · Projeto por LMI, escalas dinâmicas e Nyquist MIMO

A [proposta técnica](ControlLab_Web_2.0_MIMO_LMI_Nyquist.md) amplia a fase anterior sem alterar a linha estável. Os pacotes WP-V2-P04 e o aceite independente são rastreados no [PROJECT_STATE](../../PROJECT_STATE.json).

## Fase 5 · Controle ótimo aproximado sem malha de 6 a 20 estados

A [seção 6 da proposta](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md) define o método e o aceite. Pacotes abertos na main após a Fase 4. Estado, escopos e comandos no [PROJECT_STATE](../../PROJECT_STATE.json). A abertura não publica a funcionalidade.

| Pacote | Entrega | Depende de |
|---|---|---|
| `WP-V2-P05-01-F9-ORACLES` | Fixar oráculos pareados com e sem GN e falhas em malha fechada em 6D, 12D e 20D | `WP-V2-P04-06-F9-CLOSE` |
| `WP-V2-P05-02-F1-CONTRACT` | Versionar contrato, limites 5/6/20/21, pesos, escolha de GN e bateria obrigatória | `WP-V2-P05-01-F9-ORACLES` |
| `WP-V2-P05-03-F6-MODEL` | Amostrar domínio, integrar RK4, quadratura e transporte harmônico | `WP-V2-P05-02-F1-CONTRACT` |
| `WP-V2-P05-04-F6-GREEDY` | Implementar seleção de candidatos com GN opcional, recuo e admissibilidade | `WP-V2-P05-03-F6-MODEL` |
| `WP-V2-P05-05-F6-GPI` | Treinar por blocos e executar bateria obrigatória com o ator antes e após contato | `WP-V2-P05-04-F6-GREEDY` |
| `WP-V2-P05-06-F1-RPC` | Expor orçamento, opção de GN, síntese e diagnósticos obrigatórios via RPC | `WP-V2-P05-05-F6-GPI` |
| `WP-V2-P05-07-F7-WORKER` | Integrar progresso, cancelamento, limites de memória e persistência de opção e diagnósticos | `WP-V2-P05-06-F1-RPC` |
| `WP-V2-P05-08-F8-UI` | Oferecer modo 6–20D com GN opcional desligado por padrão e painel obrigatório de malha fechada | `WP-V2-P05-07-F7-WORKER` |
| `WP-V2-P05-09-F9-CLOSE` | Auditar ambos os modos, diagnósticos obrigatórios, regressões, recursos e jornadas no navegador. Revisar README, índice, Wiki, manuais e PDF com evidências no handoff | `WP-V2-P05-08-F8-UI` |

## Fase 6 · Arquiteturas configuráveis no controle ótimo sem malha

A [seção 7](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md#7-fase-6--arquiteturas-editáveis-no-modo-sem-malha) define o painel, a compatibilidade e os gates. A abertura não altera a versão estável nem dá aceite.

| Pacote | Entrega | Depende de |
|---|---|---|
| `WP-V2-P06-01-F1-CONTRACT` | Validar topologias e preservar compatibilidade de RPC e arquivos | `WP-V2-P05-09-F9-CLOSE` |
| `WP-V2-P06-02-F6-ENGINE` | Treinar as topologias solicitadas e limitar alocação e amostras efetivas | `WP-V2-P06-01-F1-CONTRACT` |
| `WP-V2-P06-03-F7-WORKER` | Transportar e persistir topologias com invalidação e cancelamento | `WP-V2-P06-01-F1-CONTRACT`, `WP-V2-P06-02-F6-ENGINE` |
| `WP-V2-P06-04-F8-PANEL` | Desenhar ator e crítico e editar larguras só no modo sem malha | `WP-V2-P06-03-F7-WORKER` |
| `WP-V2-P06-05-F9-CLOSE` | Auditar dimensões, compatibilidade, jornada real, orçamento e fechar os guias | `WP-V2-P06-04-F8-PANEL` |

## Fase 7 · Seleção da ação no modo sem malha

A [seção 8](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md#8-fase-7--seleção-da-ação-no-modo-sem-malha) descreve as duas regras em malha fechada, a reutilização dos pesos e o limite de comandos conjuntos.

| Pacote | Entrega | Depende de |
|---|---|---|
| `WP-V2-P07-01-F1-CONTRACT` | Persistir a regra de ação e contabilizar a busca na bateria | `WP-V2-P06-05-F9-CLOSE` |
| `WP-V2-P07-02-F6-ENUM` | Enumerar ações com o crítico, sem trocar a política após a chegada | `WP-V2-P07-01-F1-CONTRACT` |
| `WP-V2-P07-03-F7-WORKER` | Validar e transportar regra e tamanho do catálogo no Worker | `WP-V2-P07-01-F1-CONTRACT`, `WP-V2-P07-02-F6-ENUM` |
| `WP-V2-P07-04-F8-SELECTOR` | Oferecer a escolha apenas no modo sem malha | `WP-V2-P07-03-F7-WORKER` |
| `WP-V2-P07-05-F9-CLOSE` | Verificar oráculos, jornada real, publicação e documentação | `WP-V2-P07-04-F8-SELECTOR` |

## Fase 8 · Região terminal automática por ponto e LQR local

[Especificação na seção 9](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md). Pacotes pendentes na main.

| Pacote | Entrega | Dependência |
|---|---|---|
| `WP-V2-P08-01-F9-ORACLES` | Fixar oráculos de Riccati, invariância e primeiro contato | `WP-V2-P07-05-F9-CLOSE` |
| `WP-V2-P08-02-F1-CONTRACT` | Versionar ponto, referências, diagnósticos e compatibilidade | `WP-V2-P08-01-F9-ORACLES` |
| `WP-V2-P08-03-F6-TRIM` | Resolver equilíbrio restrito e linearização discreta | `WP-V2-P08-02-F1-CONTRACT` |
| `WP-V2-P08-04-F6-LQR` | Calcular Riccati, região admissível e verificar planta não linear | `WP-V2-P08-03-F6-TRIM` |
| `WP-V2-P08-05-F6-TERMINAL` | Integrar contorno e troca nas duas sínteses e simulações | `WP-V2-P08-04-F6-LQR` |
| `WP-V2-P08-06-F1-RPC` | Expor cálculo, recusas, resultados e invalidação | `WP-V2-P08-05-F6-TERMINAL` |
| `WP-V2-P08-07-F7-WORKER` | Transportar região, evidências, progresso e cancelamento | `WP-V2-P08-06-F1-RPC` |
| `WP-V2-P08-08-F8-PANEL` | Oferecer ponto como única entrada do alvo e separar métricas | `WP-V2-P08-07-F7-WORKER` |
| `WP-V2-P08-09-F9-CLOSE` | Auditar dois motores, navegador, README, índice, manuais, PDF e Wiki | `WP-V2-P08-08-F8-PANEL` |

## Fase 9 · GPI sem malha com diferenciação reversa própria

[Especificação na seção 10](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md). Pacotes pendentes na main.

| Pacote | Entrega | Dependência |
|---|---|---|
| `WP-V2-P09-01-F9-ORACLES` | Fixar referências de derivadas, desempenho e política | `WP-V2-P08-09-F9-CLOSE` |
| `WP-V2-P09-02-F1-CONTRACT` | Versionar modo direto, orçamento e histórico | `WP-V2-P09-01-F9-ORACLES` |
| `WP-V2-P09-03-F6-TAPE` | Implementar fita reversa da gramática validada | `WP-V2-P09-02-F1-CONTRACT` |
| `WP-V2-P09-04-F6-RK4` | Retropropagar retenção, RK4, custo e contorno | `WP-V2-P09-03-F6-TAPE` |
| `WP-V2-P09-05-F6-GPI` | Alternar Bellman congelado e gradiente harmônico do ator | `WP-V2-P09-04-F6-RK4` |
| `WP-V2-P09-06-F1-RPC` | Integrar orçamento, API e diagnósticos | `WP-V2-P09-05-F6-GPI` |
| `WP-V2-P09-07-F7-WORKER` | Validar paridade, memória, cancelamento e persistência | `WP-V2-P09-06-F1-RPC` |
| `WP-V2-P09-08-F8-PANEL` | Expor GPI direta e compatibilizar opções de execução | `WP-V2-P09-07-F7-WORKER` |
| `WP-V2-P09-09-F9-CLOSE` | Auditar ciência, navegador, recursos, README, índice, manuais, PDF e Wiki | `WP-V2-P09-08-F8-PANEL` |

## Fase 10 · VI harmônica e perda configurável do ator

[Seção 11 da diretiva](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md). Após a Fase 9, reutilizar a fita reversa e preservar a GPI opcional. D16 passa a padrão de novos treinos MLP após aceite da F9. Todos os pacotes abrem pendentes.

| Pacote | Entrega | Dependência |
|---|---|---|
| `WP-V2-P10-01-F9-ORACLES` | Fixar oráculos de VI, gradientes, sementes e critérios de malha fechada | `WP-V2-P09-09-F9-CLOSE` |
| `WP-V2-P10-02-F1-CONTRACT` | Versionar etapas, termos, pesos, sugestões e validação | `WP-V2-P10-01-F9-ORACLES` |
| `WP-V2-P10-03-F6-VI` | Implementar VI independente do ator, busca e congelamento do crítico | `WP-V2-P10-02-F1-CONTRACT` |
| `WP-V2-P10-04-F6-LOSS` | Compor regressão, lacuna de Bellman e gradiente determinístico | `WP-V2-P10-03-F6-VI` |
| `WP-V2-P10-05-F6-BPTT` | Propagar adjuntos harmônicos com parada e horizonte configurável | `WP-V2-P10-04-F6-LOSS` |
| `WP-V2-P10-06-F6-SCORE` | Implementar REINFORCE com baseline, sementes e combinação F | `WP-V2-P10-05-F6-BPTT` |
| `WP-V2-P10-07-F6-TRAIN` | Integrar pré-treino, refinamento D16, perfis e métricas por termo | `WP-V2-P10-06-F6-SCORE` |
| `WP-V2-P10-08-F1-RPC` | Validar orçamento, identidade do crítico, diagnósticos e RPC | `WP-V2-P10-07-F6-TRAIN` |
| `WP-V2-P10-09-F7-WORKER` | Persistir configurações, migrar projetos e testar cancelamento | `WP-V2-P10-08-F1-RPC` |
| `WP-V2-P10-10-F8-PANEL` | Oferecer D16, editor por etapa, sugestões e comparação em malha fechada | `WP-V2-P10-09-F7-WORKER` |
| `WP-V2-P10-11-F9-CLOSE` | Auditar ciência, recursos, navegador, compatibilidade, README, índice, manuais, PDF e Wiki | `WP-V2-P10-10-F8-PANEL` |

## Fase 11 · Manutenção da prévia 2.0

[Seção 12 da diretiva](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md). A abertura não concede aceite, não inicia publicação e não muda a linha estável. A F9 fixa a referência antes de qualquer alteração e pode concluir que determinado componente deve permanecer como está.

| Pacote | Entrega | Dependência |
|---|---|---|
| `WP-V2-P11-01-F9-BASELINE` | Inventariar duplicações, fixar versão de referência e medir regressão antes de refatorar | `WP-V2-P10-11-F9-CLOSE` |
| `WP-V2-P11-02-F1-CONTRACT` | Simplificar contratos, RPC e arquivos sem mudar as identidades ou o formato | `WP-V2-P11-01-F9-BASELINE` |
| `WP-V2-P11-03-F6-SCIENCE` | Simplificar apenas mecanismos científicos equivalentes, preservando fórmulas e resultados | `WP-V2-P11-01-F9-BASELINE` |
| `WP-V2-P11-04-F7-WORKER` | Consolidar transporte e persistência sem alterar execução, cancelamento ou protocolo | `WP-V2-P11-02-F1-CONTRACT`, `WP-V2-P11-03-F6-SCIENCE` |
| `WP-V2-P11-05-F8-UI` | Simplificar componentes duplicados sem redesenhar nem alterar as jornadas | `WP-V2-P11-04-F7-WORKER` |
| `WP-V2-P11-06-F9-CLOSE` | Auditar equivalência, CI, publicação da prévia e impacto documental | `WP-V2-P11-02-F1-CONTRACT`, `WP-V2-P11-03-F6-SCIENCE`, `WP-V2-P11-04-F7-WORKER`, `WP-V2-P11-05-F8-UI` |

## Fase 12 · VI harmônica + refinamento do ator

[Seção 13 da diretiva](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md). Cadeia aditiva dependente do fechamento da Fase 10, não da manutenção da Fase 11. A manutenção e seus gates não são encerrados, substituídos ou dispensados.

| Pacote | Entrega | Dependência |
|---|---|---|
| `WP-V2-P12-01-F9-ORACLES` | Fixar provas de equivalência de etapas, artefatos e ausência de atuação no resultado só-crítico | `WP-V2-P10-11-F9-CLOSE` |
| `WP-V2-P12-02-F1-CONTRACT` | Distinguir configuração, artefatos, RPCs e identidades de cada etapa preservando projetos antigos | `WP-V2-P12-01-F9-ORACLES` |
| `WP-V2-P12-03-F6-STAGES` | Executar VI sozinha e ajustar só o ator com o crítico congelado; resolver comparação pareada | `WP-V2-P12-02-F1-CONTRACT` |
| `WP-V2-P12-04-F7-WORKER` | Roteamento, orçamento, persistência e cancelamento por etapa | `WP-V2-P12-03-F6-STAGES` |
| `WP-V2-P12-05-F8-UI` | Separar comandos de treino e mostrar atalhos A–F com fórmulas e IDs preservados | `WP-V2-P12-04-F7-WORKER` |
| `WP-V2-P12-06-F9-CLOSE` | Auditar etapas, compatibilidade, navegadores, recursos e prévia publicada | `WP-V2-P12-05-F8-UI` |

## Fase 13 · Migração do motor de controle ótimo para Rust/WASM

**Fase 13 reaberta em 20/12/2026.** [Auditoria de 20/12/2026](../audits/AUDITORIA_FASE_13_RUST_WASM_2026-12-20.md). Os onze aceites originais permanecem no histórico. Nove pacotes corretivos integram esta mesma fase. A saída passa a ser `WP-AUDIT3-FIX-P13-20-F9-CLOSE`. Python permanece padrão até decisão independente por perfil.

[Plano técnico, protótipos e critérios de aceite](ControlLab_Web_2.0_Migracao_Rust_WASM.md). Uma fase com cinco etapas. A abertura preserva as filas de manutenção e de treino separado. Todos os pacotes começam pendentes.

| Etapa | Pacote | Entrega | Dependência |
|---|---|---|---|
| 1 | `WP-V2-P13-01-F9-ORACLES` | Fixar oráculos e protocolo de comparação Python, Rust nativo e WASM | `WP-V2-P11-06-F9-CLOSE` e `WP-V2-P12-06-F9-CLOSE` |
| 1 | `WP-V2-P13-02-F1-CONTRACT` | Definir contrato versionado do modelo e das capacidades do motor | `WP-V2-P13-01-F9-ORACLES` |
| 1 | `WP-V2-P13-03-F6-TAPE` | Implementar interpretador genérico e diferenciação reversa | `WP-V2-P13-02-F1-CONTRACT` |
| 2 | `WP-V2-P13-04-F6-VI` | Portar VI harmônica em lote e busca gulosa do crítico | `WP-V2-P13-03-F6-TAPE` |
| 2 | `WP-V2-P13-05-F6-ACTOR` | Portar refinamento do ator e gradientes de trajetória | `WP-V2-P13-04-F6-VI` |
| 3 | `WP-V2-P13-06-F6-HOWARD` | Resolver a política em Rust a partir do transporte Python | `WP-V2-P13-05-F6-ACTOR` |
| 3 | `WP-V2-P13-07-F6-TRANSPORT` | Construir transporte uniforme e adaptativo com terminal local | `WP-V2-P13-06-F6-HOWARD` |
| 4 | `WP-V2-P13-08-F7-WORKER` | Integrar WASM ao Worker com cancelamento e recuperação | `WP-V2-P13-07-F6-TRANSPORT` |
| 4 | `WP-V2-P13-09-F8-UI` | Exibir motor efetivo, andamento e motivo de recuperação | `WP-V2-P13-08-F7-WORKER` |
| 5 | `WP-V2-P13-10-F9-PARITY` | Auditar paridade, recursos e desempenho em dispositivos reais | `WP-V2-P13-09-F8-UI` |
| 5 | `WP-V2-P13-11-F9-CLOSE` | Fechar a migração com evidências, documentação e reversão | `WP-V2-P13-10-F9-PARITY` |

### Reabertura · Fase 13 · Correções obrigatórias

A ordem de implementação antecipa o contrato de seleção necessário ao Worker. A numeração P13-1 a P13-7 identifica os objetivos da auditoria.

| Objetivo | Pacote | Entrega | Dependência |
|---|---|---|---|
| P13-1 | `WP-AUDIT3-FIX-P13-12-F6-HOWARD` | Corrigir avaliação e parada de Howard | `WP-V2-P13-11-F9-CLOSE` |
| P13-5 | `WP-AUDIT3-FIX-P13-13-F1-CONTRACT` | Definir seleção e proveniência por etapa no contrato e nos projetos | `WP-AUDIT3-FIX-P13-12-F6-HOWARD` |
| P13-2 | `WP-AUDIT3-FIX-P13-14-F7-ABI` | Ligar as exportações WASM ao Worker e corrigir recarga | `WP-AUDIT3-FIX-P13-13-F1-CONTRACT` |
| P13-3 | `WP-AUDIT3-FIX-P13-15-F6-TRAIN` | Executar VI do crítico e refinamento do ator em lotes acelerados | `WP-AUDIT3-FIX-P13-14-F7-ABI` |
| P13-4 | `WP-AUDIT3-FIX-P13-16-F6-GRID` | Encadear transporte Rust, Howard e refinamento adaptativo | `WP-AUDIT3-FIX-P13-15-F6-TRAIN` |
| P13-2 | `WP-AUDIT3-FIX-P13-17-F7-ROUTE` | Executar os dois métodos pelo Worker de produção | `WP-AUDIT3-FIX-P13-16-F6-GRID` |
| P13-5 | `WP-AUDIT3-FIX-P13-18-F8-UI` | Oferecer seleção do motor e diagnóstico por etapa | `WP-AUDIT3-FIX-P13-17-F7-ROUTE` |
| P13-6 | `WP-AUDIT3-FIX-P13-19-F9-BENCH` | Medir paridade e desempenho de ponta a ponta | `WP-AUDIT3-FIX-P13-18-F8-UI` |
| P13-7 | `WP-AUDIT3-FIX-P13-20-F9-CLOSE` | Reauditar independentemente e decidir ativação por perfil | `WP-AUDIT3-FIX-P13-19-F9-BENCH` |

### Extensão vigente da Fase 13 · Cobertura Rust/WASM

A fila [Cobertura numérica](FASE_13_COBERTURA_RUST.md) sucede os sete pacotes PERF aceitos. Início em `WP-P13-COV-01-F9-BASE` e saída em `WP-P13-COV-15-F9-CLOSE`. Os fechamentos anteriores são históricos. A prévia já prioriza Rust na VI compatível.

### Extensão máxima Rust/WASM — Fase 13

A [proposta de extensão máxima](FASE_13_RUST_MAX.md) preserva os aceites anteriores e prioriza a Gauss–Newton específica do GPI, a execução residente e a nova auditoria por perfil. A fila pendente está em `PROJECT_STATE.json`. A abertura não muda o Automático, não publica release e não declara ganho antes das medições.

### Trilha aditiva MAX híbrida — decisão de 23/12/2026

A [trilha híbrida e métrica agregada](FASE_13_RUST_MAX_HIBRIDA.md) abre MAX17A–20A para disposição factual, decisão Auto por célula e transparência. Os pacotes originais, exit MAX20 e gate COV15 permanecem intactos; MAX20A depende de COV15 e não desbloqueia MOB. Sem promoção nesta abertura.

### Trilha experimental aditiva WebGPU — VI FP32 residente (26/12/2026)

A [trilha RVI00–06](FASE_13_WEBGPU_VI_RESIDENTE.md) separa a prova funcional isolada em adaptador software, o contrato privado, os kernels, o treino residente e os gates de qualidade e desempenho físico. Todos os sete registros são abertos PENDING; sem alterar os aceites anteriores, MP17–21, EPI/MEPI, critérios gerais ou Automático.

### Trilha experimental aditiva — VI FP32 modular residente (26/12/2026)

A [arquitetura RVS00](FASE_13_WEBGPU_VI_RESIDENTE_MODULAR.md) testa kernels separados residentes, conforme decisão do coordenador após o bloqueio RVI00. Novo gate funcional independente, quatro fixtures congeladas, testes de residência, ordem e ciclo de vida. Preservar MP18/RVI00 bloqueados e RVI01–06 pendentes; não promover o Automático nem publicar o motor.

### Extensão aditiva — inspeção pós-síntese e WebGPU de produto (01/01/2027)

[Trilha POST01–05 e PROD01–06](FASE_13_INSPECAO_WEBGPU_PRODUTO.md): simulação avulsa, seleção de eixos, seções/projeções em qualquer solução; generalização do motor WebGPU experimental a partir da trilha residente privada, respeitando a admissão pública. Os aceites e pendências históricos continuam intactos; não promover o Automático ou declarar cobertura geral nesta abertura.
