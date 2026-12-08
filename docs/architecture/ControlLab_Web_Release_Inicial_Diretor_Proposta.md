# ControlLab Web · Documento Diretor para o primeiro release

**Proposta para discussão · v0.1 · 08/12/2026**  
**Referência:** beta pós-Fase 17, revisão [`526c5b3`](https://github.com/kozttah/ControlLab_Web/commit/526c5b32c2633324e44fd0cf6f68fcf9a982bb51).  
**Status:** não normativo. Não substitui [CL-DIR-001](../../ControlLab_Web_Documento_Diretor_v1.0.md), não altera o estado beta e não abre uma fase de implementação.

## 1. Decisão proposta

Eu lançaria um primeiro release **Web 1.0 voltado para ensino e experimentação nominal**, com um núcleo pequeno de jornadas claramente suportadas. Antes dele, publicaria um **1.0.0-rc.1** somente se o candidato passar na bateria abaixo. O ganho mais importante agora é permitir que alguém abra o laboratório, escolha o exemplo certo, feche a malha, entenda o resultado e reproduza o ensaio sem ajuda de quem desenvolveu a ferramenta. O release não precisa esperar a refatoração de todos os módulos, nem ampliar o leque de métodos.

As sete bancadas podem permanecer disponíveis, sem receber indistintamente o selo de suporte do núcleo. Use apenas três rótulos: **suportado** (jornada e envelope testados), **experimental** (disponível, mas fora da garantia do release) e **fora do escopo**. A classificação é por perfil ou jornada, não por aba. A primeira versão não é certificação de estabilidade, robustez ou adequação à operação industrial.

## 2. O que fechar antes do RC

| Prioridade | Entrega | Evidência para aceite |
| --- | --- | --- |
| P0 · Jornada linear | Galeria → planta LTI SISO → PI/PID → inspeção → simulação → comparação A/B → exportação e reabertura. Ter um exemplo contínuo e um discreto de taxa única. | Em sessão limpa, exemplos aparecem como compatíveis; os resultados e unidades são inteligíveis; métricas usam o mesmo horizonte, cenário e critério; reabrir reproduz revisão e resultados. Para o discreto, tempo de amostragem explícito. |
| P0 · Jornada TS | Um exemplo público didático, novo ou adaptado, de planta TS por setor → PDC + observador → controlador composto → simulação nominal. Preservar uma condição inicial não nula e uma trajetória interpretável. | O gráfico distingue estado da planta, estimativa e ação de controle; um caso fora do setor gera diagnóstico legível. Premissas, limites da aproximação e condições iniciais ficam visíveis. Caso com premissas não medidas só recebe selo suportado após exercício independente de ponta a ponta no perfil aprovado. |
| P0 · Arquivos e execução | Exportar, restaurar e repetir `.ctrlab`; testar a transição do beta anterior e a atualização do Service Worker. | Reabrir projeto da versão publicada sem perdas; testar interrupção do Worker e atualização de versão sem misturar assets. Declarar quando o offline está realmente pronto e que limpar dados apaga cópias locais. PVM fica passivo; PathView e PathSim são perfis separados, com versões verificadas. |
| P0 · Falhas úteis | Quando não há planta ou controlador elegível, dizer qual requisito não foi atendido e oferecer o próximo passo. Tornar o estado do motor e falhas do solver explícitos. | Reproduzir incompatibilidade de domínio, amostragem, dimensões ou classe e verificar mensagem acionável. Conferir especialmente campos pt-BR, listas e matrizes: `0,05` na UI sem mudar a sintaxe dos arquivos. |
| P0 · Publicação e suporte | Matriz pública de capacidade, notas de release, roteiro rápido e uma forma clara de abrir relatos reproduzíveis. | Quem chega pela primeira vez se localiza sem conhecer as sete abas. A documentação diferencia o que foi demonstrado, as opções experimentais e as limitações. |
| P1 · Ampliação útil se couber | Validar um roteiro de Identificação → holdout → registro no Workspace; um de Espaço de Estados → análise/projeto → verificação; e um exemplo pequeno de LMI/SDP. | Só promover esses perfis a suportados quando houver ensaio no navegador, resultado independente e diagnóstico na falha. Se não couber, rotular os perfis com precisão; não ampliar o RC. |
| Depois do 1.0 | Novas famílias de controladores, envelopes mais amplos de TPMT/FEMT/DMVT e de exportação, novas classes de ensaio e integrações externas. | Cada ampliação tem contrato, oráculos e percurso real próprios. Novos métodos de sintonia competem com os demais itens do backlog, não com a correção dos fluxos existentes. |

### Decisões de interface que eu priorizaria

1. **Manter as abas e organizar o início por tarefa.** Três entradas claras: *Identificar uma planta*, *Projetar um controlador* e *Verificar em malha fechada*. Workspace é o lugar de escolher, inspecionar e guardar objetos; as abas continuam sendo bancadas especializadas.
2. **Trocar seletores vazios por diagnóstico e ação.** Mostrar, por exemplo, que a planta já está no Workspace, mas é discreta e o candidato é contínuo. Permitir criar ou selecionar um candidato compatível no mesmo fluxo; nunca converter silenciosamente.
3. **Expor hipóteses onde o usuário decide.** Na sintonia, mostrar forma PI/PID, regra, domínio, modelo reduzido quando houver e parâmetros relevantes. Em otimização, explicitar índice, horizonte e controlador inicial. Em síntese direta, deixar visíveis a estabilidade da planta, a estabilidade BIBO do controlador, a verificação de estabilidade interna e os limites para lidar com zeros não mínimos; não induzir cancelamento oculto. Para ensaio nominal, não confundir um traço com certificado.

## 3. Gate de lançamento proposto

A F9 deve produzir uma ficha única com **revisão candidata, manifesto, matriz de suporte, resultados, perfil de ambiente, limitações e decisão**. Dois marcos distintos: aceite do candidato e confirmação do que foi efetivamente servido.

1. **Integridade e portabilidade.** Todos os gates normativos G-0A a G-0D e a governança vigente devem permanecer aceitos. Exigir A–G no SHA candidato e testes integrais das jornadas P0 em Chromium e Firefox; conferir também teclado e viewport móvel, incluindo ao menos um toque em aparelho real no roteiro principal. Não anunciar Safari ou outras combinações sem evidência. Uma suíte do motor verde não substitui o percurso real na interface.
2. **Validade científica.** Conferir referências analíticas ou oráculos independentes, resultados e tolerâncias já estabelecidos, com um caso positivo e um caso inválido por jornada. No TS/PDC, registrar as condições e sinais comparados; no linear, manter separado o ensaio nominal de qualquer conclusão geral de estabilidade. Se MATLAB/YALMIP não tiver sido executado na revisão, dizer exatamente o que foi ou não verificado, sem convertê-lo em requisito implícito para usar o Web.
3. **Experiência e evidência de uso.** Proposta: três pessoas que não implementaram a interface, incluindo pelo menos um estudante e um docente, tentam os dois roteiros principais em projeto novo e reaberto, sem instrução oral. Registrar onde travam e se conseguem explicar o gráfico. Bloqueia: fluxo suportado impossível, resultado aparentemente válido mas errado, perda de sessão/arquivo recuperável esperada e erro relevante sem diagnóstico. Problemas cosméticos ficam registrados para depois. Esta proposta não autoriza contato com participantes.
4. **Publicação controlada.** Fixar a revisão, gerar manifesto e artefato reproduzível e conferir a etapa H publicando o mesmo artefato verificado. Antes de trocar o endereço principal, publicar o RC em rota ou ambiente identificável e ensaiar retornar ao último build conhecido, sem depender de apagar os dados dos usuários. Após publicar, verificar a versão e executar pelo menos as jornadas P0 no endereço público. Mudança de `release_status`, tag estável e anúncio dependem do aceite F9 e da decisão explícita do mantenedor.
5. **Fechamento documental.** Atualizar README, índice, Wiki e manual Markdown/PDF apenas com capacidades verificadas; apontar para exemplos, política de arquivos, navegadores, modo offline e canal de relatos. Registrar links, SHA ou revisões; se uma superfície não puder ser verificada, registrar o bloqueio em vez de dar o fechamento como concluído.

## 4. Manutenção em paralelo

A [fila da auditoria](../audits/MAINTENANCE-QUEUE-POST-PHASE17.md) é independente. Antes do RC, eu anteciparia apenas o que reduz risco concreto para o escopo publicado: falhas científicas silenciosas, manipulação de dados em HTML, regressões de compatibilidade, falhas de runtime ou resultados incorretos nas jornadas P0. Modularização ampla, formatação legada e revisão da cota não precisam segurar o lançamento por si só. Evitar refatorar o solver entre o RC aceito e a promoção estável; se uma correção crítica for indispensável, gerar outro RC e repetir os gates aplicáveis.

## 5. O que vale decidir em conjunto

- Aprovar o recorte inicial: **LTI SISO contínuo/discreto + TS/PDC com observador em um caso didático auditado**, com as outras capacidades classificadas por evidência.
- Decidir se Identificação, Espaço de Estados e LMI entram na matriz de suporte 1.0 ou permanecem como perfis adicionais do RC. Minha preferência é incluir só os perfis já demonstrados de ponta a ponta.
- Escolher onde publicar o RC e quais dados registrar no teste com docentes e alunos. Não marcar data para o estável antes de o candidato passar.
