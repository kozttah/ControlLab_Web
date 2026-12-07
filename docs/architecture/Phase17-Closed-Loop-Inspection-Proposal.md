# Fase 17 — Inspeção da malha fechada e simulação rápida

**Estado:** proposta para decisão. Não abre WorkPackages nem altera critérios das Fases 15 e 16. Subordinada ao [CL-DIR-001](../../ControlLab_Web_Documento_Diretor_v1.0.md), ao [Workspace-First (ADR-014)](./ADR-014-workspace-centralized-system-definition.md) e à [ADR-013](./ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md).

## O que a fase resolve

**Qual malha estou formando e o que acontece se eu a executar uma vez?** A [Fase 16](./Phase16-Comparable-Reproducible-Experiments.md) compara controladores em cenários fixados; a Fase 17 deixa inspecionar uma configuração e simular uma trajetória nominal. Não cria nova aba, nova certificação nem outro editor de blocos.

## O que já se consegue fazer na interface

| Onde | O que faz hoje | O que não substitui |
| --- | --- | --- |
| [SISO Freq](../../web/features/views/siso_view.ts) → **Avaliar Degrau SISO** | Simula o degrau na malha SISO configurada na aba e mostra a saída e o esforço de controle. A aba também mostra a topologia SISO, o sinal e as margens. | Não é um simulador para qualquer controlador do Workspace. |
| [Workspace](../../web/app/workspace_dock.ts) → **Interconexão → Realimentação (Malha Fechada)** | Valida e registra um modelo equivalente para combinações lineares compatíveis. | Montar o modelo não é executar um ensaio temporal nem exibir a arquitetura interna do controlador. |
| [Aba 7](../../web/features/views/lmi_view.ts) → **Simular Convergência do Observador** | Mostra o comportamento da estimação para o observador TS nas condições da própria bancada. | Não fecha a malha com a atuação do PDC composto. |
| Workspace → **Compor PDC + Observador TS (não linear)** | Registra a composição como um único `NonlinearDynamicController`, separado da prévia linear nominal; ver [ADR-016](./ADR-016-nonlinear-dynamic-controller.md). O teste automatizado no navegador usa o Worker para avaliar a lei em pontos isolados. | O usuário ainda não consegue simular pela interface a evolução conjunta da planta e do controlador. |

A lacuna da Fase 17 é sair de um controlador registrado para a inspeção e a execução da **mesma malha escolhida**, sem deduzir a fiação a partir de um modelo equivalente. As simulações por bancada e o encaminhamento a PathView/PathSim continuam disponíveis nos perfis já suportados.

## Entregas propostas

1. **“Ver malha fechada”.** Ação do Workspace e de resultados compatíveis. Diagrama somente leitura e lista acessível das conexões, com planta/controlador identificados por revisão, sinal da realimentação, domínio, período de amostragem, referência e dimensão/papel das portas. Mostra o caminho de retorno e, quando realmente presentes, pré-filtro, feedforward, estados medidos/estimados, ponto de injeção de perturbação e saturação; distingue atuação comandada da aplicada. No telefone, a lista deve funcionar sem arraste ou zoom.
2. **Uma malha para visualizar, executar e exportar.** O motor resolve e valida um descritor tipado, versionado e passivo de blocos, portas, ligações e revisões. A UI apenas desenha esse descritor. Execução e exportação reutilizam a mesma configuração ou uma conversão com equivalência verificada. Não se deduz a arquitetura interna de uma realização de entrada e saída equivalente: se a proveniência estrutural não existir, mostrar “modelo equivalente; conexões internas não registradas”.
3. **“Simular esta malha”.** Uma trajetória nominal sem alterar planta/controlador: degrau quando existe porta de referência, ou regulação a partir de condição inicial. Ajustes mínimos de amplitude ou condição inicial e horizonte; no discreto de taxa única, respeitar o período do modelo. Mostrar referência, saída e atuação quando definidos, com unidades e hipóteses. Reusar o executor da Fase 16 onde compatível; para guardar, repetir em lote ou comparar, encaminhar para um ensaio. Um traço nominal não certifica estabilidade, robustez ou desempenho fora do cenário.
4. **Diagnóstico e passagem ao PathView.** Distinguir “inspecionável”, “simulável aqui” e “exportável”. Incompatibilidades de portas, dimensões, amostragem ou mal-postura algébrica apontam a ligação problemática. Quando o perfil externo for compatível, exportar a mesma malha com equivalência testada e execução externa explícita. Para montagens livres e simulação geral, encaminhar ao PathView. Nunca executar código vindo de `.pvm` ou de outro arquivo importado.

## Interação proposta no Workspace

1. **Ver malha fechada:** no cartão do controlador, abrir a malha com a planta e a revisão identificadas. Se o controlador estiver associado a uma planta específica, mostrar essa associação em vez de escolher outra pelo nome. Na tela do celular, oferecer uma lista das conexões junto ao diagrama, sem exigir zoom nem arraste.
2. **Simular esta malha:** se o perfil for suportado, executar a configuração mostrada sem alterar os objetos. Oferecer degrau somente quando existir entrada de referência e regulação por condição inicial nos perfis que a suportem. Nos demais casos, informar por que a malha só pode ser inspecionada ou para onde encaminhar; não substituir silenciosamente por outro perfil.
3. **Ler a trajetória:** apresentar os sinais disponíveis, as condições iniciais, o horizonte e, em tempo discreto, o período. Se a execução parar por uma incompatibilidade ou saída do domínio, indicar a causa e onde ocorreu. A trajetória não é um certificado de estabilidade.

### Primeiro ensaio do PDC + observador TS não linear

Para o perfil de regulação do [ADR-016](./ADR-016-nonlinear-dynamic-controller.md), usar o modelo de planta guardado no controlador. A pessoa informa separadamente a condição inicial da planta `x(0)`, a estimativa inicial `x̂(0)` e o horizonte. Não exibir entrada de degrau: a receita inicial não tem porta de referência. A planta entrega a medida `y` ao controlador; o mesmo `u` da lei PDC atua na planta e entra na atualização do observador. Em tempo contínuo a planta e a estimativa avançam como estados acoplados; no discreto, ambas usam os sinais do mesmo instante para avançar um passo no período do modelo, quando esse perfil estiver validado. Mostrar `y`, `u` e o erro de estimação `x − x̂`; quando útil, também mostrar `x` e `x̂` por componente. O estado interno da planta simulada serve para o gráfico e para calcular o erro, não como medida adicional do controlador. A execução usa a lei não linear, sem recorrer à prévia nominal.

## Ordem e limites

- Começar pelo **SISO discreto de taxa única**, usando o perfil já validado pela Fase 16. Abrir o SISO contínuo nominal depois de validar o caminho de simulação já existente. Onde a arquitetura estiver registrada em contrato, estender para realimentação de estados.
- Para observadores, LQG e PDC + observador, acrescentar representação conforme os contratos aprovados e só liberar simulação após validação independente da variante. Não confundir realimentação de saída, acesso a estado medido e uso de estado estimado, nem pressupor a origem das premissas TS.
- Fora do escopo inicial: desenho livre de topologias, multirate, eventos gerais, código arbitrário e campanhas paramétricas. Exibir perturbação, feedforward e saturação somente onde o perfil os suporta, com localização inequívoca.

## Evidência mínima para eventual aceite

- No discreto, usar o caso analítico aprovado na Fase 16 e verificar amostra por amostra a correspondência entre o descritor e os sinais. No contínuo, ao habilitar esse perfil, usar `G(s)=1/(s+1)`, `C(s)=2`, realimentação negativa, degrau unitário e repouso inicial: o diagrama mostra `e=r−y`, o motor reproduz `y(t)=2/3·(1−exp(−3t))` e `u(t)=2·(1−y(t))`. Trocar o sinal deve mudar a conexão e a trajetória, sem manter diagnóstico obsoleto.
- Cobrir ausência de referência em regulação, revisões desatualizadas, portas/dimensões incompatíveis, períodos divergentes e malha algébrica singular. Se o perfil permite simular uma malha sabidamente instável, avisar sem inferir estabilidade da janela finita.
- No primeiro perfil PDC + observador não linear, testar no Workspace móvel a partir de estados iniciais distintos. Confrontar a trajetória da planta e da estimativa com um oráculo independente em que os pesos variem, verificando `y`, `u` e `x − x̂` dentro da tolerância acordada. Verificar que não se pede referência, não se entrega o estado verdadeiro da planta ao controlador como entrada extra além de `y` e que uma saída do domínio é diagnosticada sem trocar para a prévia nominal.
- Para variantes com saturação ou observador, verificar a fiação e a correspondência entre sinais. Para variantes exportáveis, abrir o arquivo no PathView oficial e comparar resultados sob a mesma configuração. A F9 verifica paridade no navegador e acessibilidade por teclado antes do aceite.
