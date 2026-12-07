# Fase 17 — Inspeção da malha fechada e simulação rápida

**Estado:** proposta para decisão. Não abre WorkPackages nem altera critérios das Fases 15 e 16. Subordinada ao [CL-DIR-001](../../ControlLab_Web_Documento_Diretor_v1.0.md), ao [Workspace-First (ADR-014)](./ADR-014-workspace-centralized-system-definition.md) e à [ADR-013](./ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md).

## O que a fase resolve

**Qual malha estou formando e o que acontece se eu a executar uma vez?** A [Fase 16](./Phase16-Comparable-Reproducible-Experiments.md) compara controladores em cenários fixados; a Fase 17 deixa inspecionar uma configuração e simular uma trajetória nominal. Não cria nova aba, nova certificação nem outro editor de blocos.

A [Aba SISO](../../web/features/views/siso_view.ts) já exibe o resumo `r → Σ → C → G → y`, sinal e margens. O Workspace já oferece `core.validate_interconnection` e `core.interconnect`; há simulações por bancada e exportação para PathView/PathSim. A lacuna é uma vista comum que represente **a mesma interconexão que será executada**, inclusive quando ela não cabe no esquema simples de compensador em série com a planta.

## Entregas propostas

1. **“Ver malha fechada”.** Ação do Workspace e de resultados compatíveis. Diagrama somente leitura e lista acessível das conexões, com planta/controlador identificados por revisão, sinal da realimentação, domínio, período de amostragem, referência e dimensão/papel das portas. Mostra o caminho de retorno e, quando realmente presentes, pré-filtro, feedforward, estados medidos/estimados, ponto de injeção de perturbação e saturação; distingue atuação comandada da aplicada. No telefone, a lista deve funcionar sem arraste ou zoom.
2. **Uma malha para visualizar, executar e exportar.** O motor resolve e valida um descritor tipado, versionado e passivo de blocos, portas, ligações e revisões. A UI apenas desenha esse descritor. Execução e exportação reutilizam a mesma configuração ou uma conversão com equivalência verificada. Não se deduz a arquitetura interna de uma realização de entrada e saída equivalente: se a proveniência estrutural não existir, mostrar “modelo equivalente; conexões internas não registradas”.
3. **“Simular esta malha”.** Uma trajetória nominal sem alterar planta/controlador: degrau quando existe porta de referência, ou regulação a partir de condição inicial. Ajustes mínimos de amplitude ou condição inicial e horizonte; no discreto de taxa única, respeitar o período do modelo. Mostrar referência, saída e atuação quando definidos, com unidades e hipóteses. Reusar o executor da Fase 16 onde compatível; para guardar, repetir em lote ou comparar, encaminhar para um ensaio. Um traço nominal não certifica estabilidade, robustez ou desempenho fora do cenário.
4. **Diagnóstico e passagem ao PathView.** Distinguir “inspecionável”, “simulável aqui” e “exportável”. Incompatibilidades de portas, dimensões, amostragem ou mal-postura algébrica apontam a ligação problemática. Quando o perfil externo for compatível, exportar a mesma malha com equivalência testada e execução externa explícita. Para montagens livres e simulação geral, encaminhar ao PathView. Nunca executar código vindo de `.pvm` ou de outro arquivo importado.

## Ordem e limites

- Começar pelo **SISO discreto de taxa única**, usando o perfil já validado pela Fase 16. Abrir o SISO contínuo nominal depois de validar o caminho de simulação já existente. Onde a arquitetura estiver registrada em contrato, estender para realimentação de estados.
- Para observadores, LQG e PDC + observador, acrescentar representação conforme os contratos aprovados e só liberar simulação após validação independente da variante. Não confundir realimentação de saída, acesso a estado medido e uso de estado estimado, nem pressupor a origem das premissas TS.
- Fora do escopo inicial: desenho livre de topologias, multirate, eventos gerais, código arbitrário e campanhas paramétricas. Exibir perturbação, feedforward e saturação somente onde o perfil os suporta, com localização inequívoca.

## Evidência mínima para eventual aceite

- No discreto, usar o caso analítico aprovado na Fase 16 e verificar amostra por amostra a correspondência entre o descritor e os sinais. No contínuo, ao habilitar esse perfil, usar `G(s)=1/(s+1)`, `C(s)=2`, realimentação negativa, degrau unitário e repouso inicial: o diagrama mostra `e=r−y`, o motor reproduz `y(t)=2/3·(1−exp(−3t))` e `u(t)=2·(1−y(t))`. Trocar o sinal deve mudar a conexão e a trajetória, sem manter diagnóstico obsoleto.
- Cobrir ausência de referência em regulação, revisões desatualizadas, portas/dimensões incompatíveis, períodos divergentes e malha algébrica singular. Se o perfil permite simular uma malha sabidamente instável, avisar sem inferir estabilidade da janela finita.
- Para variantes com saturação ou observador, verificar a fiação e a correspondência entre sinais. Para variantes exportáveis, abrir o arquivo no PathView oficial e comparar resultados sob a mesma configuração. A F9 verifica paridade no navegador e acessibilidade por teclado antes do aceite.
