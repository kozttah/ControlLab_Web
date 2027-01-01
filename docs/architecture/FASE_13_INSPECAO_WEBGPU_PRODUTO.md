# Fase 13 — inspeção pós-síntese e disponibilização experimental WebGPU

Decisão do coordenador, 01/01/2027. Continuação aditiva na `main`; `stable`, EPI/MEPI, aceites científicos anteriores e critério do Automático permanecem inalterados. A validação deve ser funcional, representativa e curta, preservando as barreiras normativas existentes do CI. Não exigir identidade bit a bit entre uma política FP32/mista e FP64. Não registrar dados de dispositivos pessoais do coordenador.

## Frente A — inspeção da solução existente

Qualquer solução com malha (1–5D) ou sem malha (6–20D) pode ser observada sem refazer síntese/treino. O gráfico nativo 2D e a sobreposição da malha adaptativa são preservados.

- **Simulação avulsa:** escolher a condição inicial física; usar a política e configurações do último ensaio, incluindo regra MLP/enumeração, referência congelada e LQR terminal, quando aplicável. Não substituir ou modificar a bateria obrigatória. Mostrar traços temporais e motivo de parada.
- **Seção:** para eixos distintos i,j, fixar todas as demais coordenadas em valores editáveis dentro do domínio e avaliar a função valor harmônica no plano. A seção da caixa alvo só é exibida quando as coordenadas fixas pertencem à caixa.
- **Projeção dos subníveis:** o valor projetado é o ínfimo de W(x) sobre estados ocultos admissíveis, mantendo x_i,x_j fixos. Em alta dimensão a implementação é uma aproximação pelo menor valor entre amostras determinísticas: não certifica volume, domínio de atração ou desempenho; indicação explícita na interface. Para 2D não há estados ocultos, logo seção e projeção coincidem. Uma trajetória sobreposta é a trajetória projetada, não necessariamente contida na seção.
- **Recursos:** grade de seção até 65×65; projeção multidimensional até 33×33 com amostras ocultas limitadas e cancelamento entre lotes. A avaliação é somente leitura, com validação de identidade do token ou dos pesos, sem retreino.

| Pacote | Frente | Resultado |
| --- | --- | --- |
| POST01 | F6 | Avaliação numérica por interpolação/crítico, projeção amostrada, simulação avulsa |
| POST02 | F1 | Contratos e RPCs de observação, guardas de identidade e recursos |
| POST03 | F7 | DTOs e Worker com cancelamento e lease |
| POST04 | F8 | Seleção de eixos, seção/projeção, gráfico e simulação |
| POST05 | F9 | Revisão independente, schemas e smoke real em 2D e 6D |

## Frente B — WebGPU convencional em produto

A prova C80/RBC80 funcional e o benchmark separado demonstram viabilidade da trilha residente, mas o backend atual é privado e vinculado a fixtures, arquitetura, sementes e lease determinados. Não é uma rota geral do produto. Não utilizar o benchmark privado para ampliar limites de recursos públicos ou declarar cobertura de problemas arbitrários.

| Pacote | Frente | Resultado e dependência |
| --- | --- | --- |
| PROD01 | F7 | Reutilizar sonda comum `probeOptimalWebGpu`, já utilizada pela EPI; classificar conservadoramente adaptador físico candidato no mesmo dispositivo, executar shader e validar o resultado. Sem alterar EPI ou expor identificadores. |
| PROD02 | F1/F6 | Admissão pública dimensionada por problema, respeitando limites existentes e formas/normalização reais. Primeiro perfil generalizável: VI harmônica, caixa alvo, custo unitário, 6×2 com arquitetura suportada, sem GN, perdas C ou R+B+C; validar múltiplos problemas configuráveis. |
| PROD03 | F7 | Generalizar buffers/constantes WGSL, handoff e residência para o perfil admitido; produzir snapshot/política serializável e proveniência real, com cancelamento. |
| PROD04 | F8 | Seleção explícita WebGPU experimental apenas quando suportado; motivo de recusa e escolha manual segura de Python/Rust. Automático e EPI intactos. |
| PROD05 | F9 | Smoke real da configuração até simulação; qualidade da política por chegada/permanência/admissibilidade/custo, caso adverso de GPU indisponível e execução efetiva. Medição física só se necessária, sem publicar dados privados. |
| PROD06+ | Maestro/F1/F6/F7/F8/F9 | Ampliar incrementalmente a matriz: arquitetura/dimensões/custos/alvo terminal, R/B/C/D/E, GPI com/sem GN e direto, malhas uniforme/adaptativa e simulação. Somente declarar suporte quando executado e aceito; usar poucos casos representativos, evitando campanha de paridade interna FP64. |

Nenhuma disponibilização geral, preferência no Automático ou conclusão de cobertura é inferida desta abertura. 

### Disposição para ensaio na prévia — 01/01/2027

O coordenador escolheu testar diretamente na prévia, em vez de publicar uma página de teste separada. PROD01–05 receberam aceite **estrutural**, e PROD06 permanece PENDING. A opção WebGPU é explícita e mostra aviso de pré-validação; não há execução em GPU física comprovada para a configuração genérica, garantia de qualidade, desempenho ou promoção no Automático. A sonda recusa adaptadores software ou indeterminados. O controle de recursos verifica o orçamento público; um perfil pode ser recusado antes de treinar. O produto inicial é C-only (somente gradiente determinístico); não admite RBC, GPI, malha, custo não unitário ou alvo pontual nesta rota. Em caso de recusa, o usuário escolhe Rust/Python explicitamente. O diagnóstico e a simulação usam a referência Python a partir dos pesos obtidos. A variante térmica compacta da galeria (6D acoplado, 2 ações, tempo mínimo, 4 atualizações do crítico e 8 épocas C) é exemplo de entrada, não garantia de controle ótimo. Os dados de dispositivos pessoais não entram no repositório.
