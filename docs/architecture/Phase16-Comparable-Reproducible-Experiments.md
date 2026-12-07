# Documento Diretor da Fase 16 — Ensaios Comparáveis e Reproduzíveis

**Identificador:** CL-ENS-DIR-001 · **Versão:** 1.0.0 · **Situação:** planejado. Este documento detalha a Fase 16 em subordinação ao [CL-DIR-001](../../ControlLab_Web_Documento_Diretor_v1.0.md), ao [Diretor de Design](./ControlLab_Web_Design_Diretor_v1.0.md) e aos ADRs vigentes. Não os substitui. Estado, dependências e comandos formais: [PROJECT_STATE.json](../../PROJECT_STATE.json). O primeiro pacote só se torna elegível após o aceite do fechamento da Fase 15.

## 1. Resultado de produto

Selecionar uma planta e dois controladores no Workspace, montar **um único ensaio** com cenários compartilhados, comparar rastreamento e esforço contra requisitos e reabrir o mesmo projeto para refazer o cálculo. O comparador LQR existente continua disponível; seus registros não são convertidos silenciosamente em ensaios. A nova capacidade é transversal: **sem oitava aba**, sem duplicar a Galeria ou o relatório e sem alterar a política de importação passiva.

A Fase 16 compara candidatos e preserva evidências; a [proposta de Fase 17](./Phase17-Closed-Loop-Inspection-Proposal.md) inspeciona a topologia exata de uma malha e oferece uma trajetória nominal rápida. Nesta fase, o ponto de injeção e a convenção de sinais devem estar claros, mas não se exige um visualizador genérico de topologias.

## 2. Perfil científico e convenções

- **LTI SISO discreto, de taxa única.** Planta estritamente própria, com Dₚ=0; controladores causais próprios. O MVP constrói PI discreto com parâmetros informados: vₖ=Kₚeₖ+Kᵢzₖ e zₖ₊₁=zₖ+Tₛeₖ, integral acumulada por Euler explícito. Para P, use Kᵢ=0 sem estado; um PID importado só entra com realização causal, convenção e período explícitos. Não se exige sintonia automática do PI digital. Um ganho estático tem realização de ordem zero no período do ensaio. Não discretizar por ZOH nem reamostrar automaticamente. Tempo contínuo, multirrate, anti-windup, atraso ideal, TS/PDC, MIMO e varredura estocástica estão fora do MVP. Rejeitar incompatibilidades com motivo e correção possível.
- **Realimentação negativa unitária.** Na amostra k, calcular yₖ=Cₚxₖ, eₖ=rₖ−yₖ, vₖ=C꜀zₖ+D꜀eₖ, uₖ=clip(vₖ,uₘᵢₙ,uₘₐₓ) (ou uₖ=vₖ sem limites), xₖ₊₁=Aₚxₖ+Bₚ(uₖ+dₖ) e zₖ₊₁=A꜀zₖ+B꜀eₖ. Distinguir **comando v**, **atuação aplicada u** e **carga d**. A carga entra depois do limitador, no mesmo canal e unidade de u. A saturação não realimenta a dinâmica interna do controlador: não há anti-windup implícito. Exibir isso ao habilitar o limitador. Rejeitar laço algébrico, períodos, dimensões e unidades incompatíveis.
- **Sinais e grade.** Referência de degrau explícito e carga zero ou degrau, aplicados a partir do índice configurado, sem interpolação. A/B usa a mesma grade tₖ=kTₛ, horizonte, referência, perturbação, limites e condição inicial da planta em cada cenário. Estado inicial de cada controlador é nulo no MVP. Nenhuma execução reaproveita estado da anterior.
- **Cenários.** Um nominal obrigatório e até dois adicionais. O roteiro usa degrau de carga e uma variação de ganho da planta. A variante aponta para outra revisão ou objeto compatível; não altera o nominal nem é inferida de um texto sem dados. Lote de dois candidatos × até três cenários. Preservar ordem e identidades; falhas isoladas não viram resultado de outro candidato. Execução determinística e cancelável; teto inicial de 10.001 amostras por trajetória, com cotas de pacote e de memória a congelar no contrato e validar no navegador.

## 3. Métricas e requisitos

Os gráficos e a tabela usam tempo em segundos e unidades por canal, com r, y e u, além de v e d quando aplicáveis. Métricas são calculadas sobre as amostras brutas; decimação só afeta a exibição.

| Métrica | Definição |
| --- | --- |
| IAE discreta | Tₛ vezes a soma de \|rₖ−yₖ\| de k=0 a N−1. A amostra terminal k=N aparece nos gráficos, mas não na quadratura. |
| Pico de atuação | Máximo amostrado de \|uₖ\|, incluindo a amostra terminal. Se houver saturação, exibir também o pico de \|vₖ\|. |
| Sobressinal (%) | Excedente não negativo de y além da referência final na direção do degrau, desde sua aplicação, dividido pelo módulo da amplitude e multiplicado por 100. Referência constante: não aplicável. |
| Acomodação | Tempo decorrido desde o degrau até a primeira amostra da sequência final que permanece na faixa em torno da referência até o fim, com uma janela mínima configurada de pelo menos duas amostras. Padrão: ±2% do módulo da amplitude; para referência constante, exigir faixa absoluta. Se não houver evidência, mostrar “não acomodou no horizonte”. Se houver carga, o tempo de retorno à faixa, quando calculado, tem origem na aplicação da carga e não substitui a métrica do degrau de referência. |

Por cenário, cada requisito declara métrica, unidade, sentido, limite e tolerância. Comparar um limite superior com valor ≤ limite + tolerância e o inferior com valor ≥ limite − tolerância. Mostrar **atendeu**, **não atendeu**, **não aplicável** ou **sem resultado** com motivo. Se acomodação era obrigatória e não ocorreu, marcar não atendeu; se a execução falhou, mostrar sem resultado, nunca aprovação. Interromper série não finita e registrar causa. Uma trajetória finita, mesmo aprovada, **não é garantia robusta, domínio de atração nem certificado LMI**. Quando houver diagnóstico de instabilidade, não o esconder.

## 4. Objetos, replay e relatório

- Congelar contrato canônico e versionado para definição e resultado. Incluir ID/revisão; referências resolvíveis (tipo, ID, revisão) de planta nominal, variantes e controladores; período, sinais, condições iniciais, topologia, número de amostras, critérios e versão das métricas; versão do motor e proveniência do cálculo. Revisões imutáveis. O cálculo científico passa pelo Worker/RPC/Python; TypeScript organiza os dados, valida forma e desenha, sem segundo simulador.
- O .ctrlab inclui o fechamento das dependências necessárias e nunca troca referências fixadas pela revisão mais nova. Reabrir deve restaurar cenários e resultados arquivados (ou referências verificadas às séries arquivadas). **Reexecutar** preserva a evidência anterior, informa quando a versão do motor mudou e cria novo resultado. Importação valida integridade, cotas, finitude e referências antes de modificar a sessão; erro não a substitui. Projetos anteriores sem ensaios continuam abrindo. Dependência ausente é erro explícito; nenhum código importado é executado.
- Estender o relatório já existente com matriz candidato×cenário, requisitos, métricas, revisões e versões. CSV com unidades declaradas, cenário, identidade/revisão do controlador, tempo e r,y,u, mais v,d quando pertinentes. Relatório é apresentação; .ctrlab é replay. Exportar um script autocontido do ensaio fica como evolução, não requisito deste MVP.

## 5. Interface e roteiro

- **Workspace → Comparar controladores** e ação contextual **Comparar em ensaio** após registrar controlador compatível. Fluxo: planta/A/B → cenários/requisitos → executar → comparar/salvar. Exibir revisão, Tₛ e unidade. Se a planta mudar, mostrar que a comparação continua na revisão anterior e oferecer duplicação explícita, nunca migração automática.
- Preservar IDs e ordem das sete áreas, com rótulos visuais curtos: Identificação, SISO, Espaço de Estados, MIMO, Fuzzy/ANFIS, Modelos TS, LMIs. Manter nome completo no cabeçalho e nome acessível; operar por teclado e toque sem depender de rolagem horizontal para descobrir bancadas no telefone. Uma ação principal por contexto e organização secundária para opções avançadas, sem esconder diagnóstico ou proveniência.
- Usar Galeria e dados PRBS/holdout no percurso **dados → estimar ARX com nk ≥ 1 no caso do roteiro → validar → registrar → projetar dois PIs → comparar**. Manter treino e validação separados. A bancada SISO identifica a revisão do modelo realmente usada; não reestima no holdout nem converte Tₛ sem ação explícita. Registrar dois controladores confirmados, não estados temporários do arraste. A Galeria continua com confirmação quando substituir a sessão. Documentar o roteiro e incluir o ensaio no relatório existente.

## 6. Critérios de aceite

| ID | Evidência obrigatória |
| --- | --- |
| T-PH16-01 | Schemas e revisões validados; pacote legado abre; ida e volta preserva referências. Rejeitar ativo ausente, dados não finitos, períodos/dimensões incompatíveis ou pacote não passivo, sem alterar a sessão carregada. |
| T-PH16-02 | Oráculo manual independente: xₖ₊₁=0,5xₖ+uₖ+dₖ, yₖ=xₖ, degrau unitário em k=0 e x₀=0. Sem carga/limites: ganhos 0,25 e 0,5 geram, respectivamente, y=(0; 0,25; 0,3125; 0,328125) e y=(0; 0,5; 0,5; 0,5). Com ganho 0,5 e limite superior 0,25: y=(0; 0,25; 0,375; 0,4375). Incluir PI com estado, carga e variante, simultaneidade de critérios e casos de não acomodação. Comparar séries e métricas com referência independente. Para os casos escalares normalizados, erro absoluto máximo de 10⁻¹⁰; outros casos exigem tolerância justificada antes da auditoria. |
| T-PH16-03 | CPython e navegador Wasm produzem as mesmas séries/métricas dentro da tolerância do caso. Exercitar lote, cancelamento, falha parcial, associação correta dos resultados e execução sem rede externa após provisionamento. |
| T-PH16-04 | Navegação/teclado/toque, seleção de revisões, gráfico/tabela/CSV com grade comum, critérios visíveis e replay em nova sessão. Editar a planta após salvar não muda o ensaio; reexecutar não sobrescreve evidência anterior. |
| T-PH16-05 | Roteiro da Galeria executado em Chromium e Firefox: ARX treino/holdout separado → modelo → dois controladores → ensaio → relatório. F9 verifica oráculo, replay, passividade e regressões antes de encerrar a fase. |

## 7. WorkPackages e frentes

| ID | Entrega e dependências |
| --- | --- |
| WP-PH16-01-F9-ENSAIO-CONTRACT-ORACLE | F9 congela contratos, cenários, tolerâncias e oráculos independentes. Depende do fechamento da Fase 15. |
| WP-PH16-03-F2-SISO-ENSAIO-ENGINE | F2 implementa a execução discreta, a construção explícita do PI e as métricas. Depende de 01. |
| WP-PH16-02-F1-ENSAIO-PERSISTENCE | F1 implementa objetos/referências, ida e volta .ctrlab e handlers Python sobre o motor. Depende de 01 e 03. |
| WP-PH16-04-F7-ENSAIO-RPC-BRIDGE | F7 conecta bridge, Worker e persistência web, com cancelamento e erros tipados. Depende de 02 e 03. |
| WP-PH16-05-F8-WORKSPACE-COMPARISON | F8 implementa fluxo A/B, resultado, visualização, rótulos e integração com relatório/CSV. Depende de 04. |
| WP-PH16-06-F8-GUIDED-ARX-FLOW | F8 conecta o percurso de Identificação à comparação e à Galeria; reutiliza dados e exemplos sob contratos. Depende de 05. |
| WP-PH16-07-F9-ENSAIO-GATE | F9 audita roteiro, exemplos, oráculos e E2E; revisa README, Wiki e manuais como última etapa e publica o parecer de fechamento. Depende de 06 e exige os cinco critérios. |

Permissões por caminho e comandos no registro prevalecem. Fixtures ouro e exemplos em contracts são da F9. As frentes produtoras não alteram valores esperados; a F9 não conserta algoritmos de produção para passar o gate. F3/F4/F5/F6 não têm pacotes obrigatórios: esta fase reutiliza o que já foi entregue. Nenhum aceite desta fase ativa automaticamente a Fase 17.

### Checklist documental do fechamento

Executar no **WP-PH16-07**, com base na versão que passar pelos cinco critérios de aceite. É a primeira aplicação da [regra geral de fechamento](../../AGENTS.md#5-fechamento-documental-de-fase), não um pacote extra nem uma tarefa de início de fase.

- No README principal e no índice da documentação, registrar o recurso de comparação e apontar para o roteiro.
- Na Wiki, ajustar a navegação e as páginas afetadas para encaminhar à documentação canônica.
- Nos manuais, registrar o roteiro ARX → dois controladores → ensaio → relatório e os limites efetivamente demonstrados; alinhar o Markdown e o PDF publicado quando afetado.

A F9 confere os links e o conteúdo contra a versão validada e registra as evidências ou a justificativa de ausência de mudança no parecer da fase.

## 8. Referências de produto

[Simulation Data Inspector](https://www.mathworks.com/help/simulink/slref/simulationdatainspector.html) informa a comparação com referência e tolerâncias; [Python-control](https://python-control.readthedocs.io/en/0.10.2/response.html) informa a reprodução programática de respostas e métricas. O [PathView](https://view.pathsim.org/) continua sendo o destino para diagramas e simulação externa mais geral.
