# Fase 13 — adendo privado: perdas do ator B e C

## Decisão e reconciliação

Após os aceites RVA07 (R80), RVA09 (fusão curta) e RVA11 (abertura), o coordenador aprovou avançar para as outras perdas do ator da VI harmônica com refinamento. Base main `3cba90f7851c71af7c1c6e6357e35e46fc5e0165`, tree `fb3394780efc2ea440c422efb0d56c9d9b0b55ea`, state blob `f164b1c2ae7449adde80614a1076f29b9151fe89`. Todos os 466 registros anteriores (424 aceites) e arquivos históricos permanecem exatamente preservados. A fusão R80 fica experimental por decisão de engenharia; não há qualificação de desempenho ou Automático. Não reabrir R80 nem PH04, não tocar stable, EPI/MEPI, GPI (perdas generalizadas nesse método foram excluídas), nenhuma mudança pública. Cota dispensada pelo coordenador para a frente; cada aceite segue registro normal e revisão F9 independente.

## Matemática preservada

Seguir as perdas stock da VI harmônica, sem confluir algoritmos:

- **Regressão (R):** perda MSE de ação normalizada do teacher, dividida pelo total de elementos do minibatch.
- **Erro de Bellman (B):** média por linha de `max(q_actor - q_teacher,0)`; crítico congelado, ação da própria rede, avaliação harmônica da ação e VJP físico exatos. A derivada é a do score somente quando o gap é estritamente positivo; q inválido=1, du=0 e continua no denominador. Origem terminal q=0 válida, endpoint terminal com custo unitário q=dt/(1+dt), ambos du=0. Não alargar o evaluator teacher-only por implicação. Transformação da ação normalizada para física usa semiamplitude, sem escala duplicada.
- **Gradiente determinístico (C):** não é B sem hinge nas origens. Na VI stock gera-se uma distribuição de estados visitados por rollout do ator corrente até H16, descartando o gradiente do processo de amostragem. Origens de cada hold são registradas na ordem estável original; inclui a origem anterior à falha de hold, exclui o alvo e para no alvo/invalid/horizonte. Depois avalia-se a média de q e VJP do ator no conjunto visitado, pelo número real de visitados, no mesmo snapshot. Não é retropropagação na trajetória D. Denominador variável até 1024 por minibatch, com orçamento explícito.
- Pesos absolutos, não normalizados. Uma única Adam por minibatch sobre soma ponderada em ordem original R/B/C, freeze do p durante todos os termos, skip apenas gradiente combinado exatamente zero. Não atualizar isoladamente por termo. D (retropropagação na trajetória) e E (REINFORCE) futuras extensões independentes; não incluí-las neste primeiro gate.

## Roteiro e critérios

Primeiro B-only e R+B com pesos habilitados igual a 1, derivados explícitos do perfil genérico Q01 seed0/9, crítico u40 original, N1536/V96/B64, 1534/1535 ativos e caudas62/63, pretrain2 com os pesos definidos, refinement0, H16 inerte para B, 24 tentativas por epoch, 48 por célula. Não treinar full nem adaptar hiperparâmetros após ver resultado. Nova capability distinta; não ampliar rota R2/R80.

1. F6 oráculo analítico/FD fora de kinks, stock FP64, FP64 representado e FP32 ordenado same-snapshot, tolerâncias herdadas; máscara, gap, flags e clock exatos ou recusa/guard explícito prospectivo. 
2. F1 contrato privado imutável, mesma identidade e device/lease próprios da fonte u40; nenhuma troca/reupload de teacher intermediário. Reserva, limites, mutex/token generation, atomicidade, staging audit bounded, progresso/cancel/disposal. 
3. F7 componente pequeno de score/du da ação arbitrária do ator, acesso somente leitura a modelo/física congelados do device; não duplicar a dinâmica nem usar ação gulosa como substituta. Validação F9 nativa separada, com casos terminais/inválidos/borda, duas ações, raw64/represented64/ordered32 e FD em ramos suaves. Não é treino. 
4. F7 compositor modular de R/B e Adam residente, pequenos kernels, sem per-batch readback/CPU optimizer, witness e ordem no boundary. Só após aceite do componente. F9 independente 8 células frescas (seed0/9 × B-only/R+B × lean/audit), cada qual com própria u40 e 2 epochs, 384 tentativas/192 auditadas, sem omissão de casos. Incerteza numérica ou referência não elegível = ND, erro contra referência elegível = changes_requested; não selecionar casos ou substituir output pela resposta CPU. 
5. C começa após gate RB aceito, oráculo F6 primeiro, em seguida novo contrato/reserva F1, componentes pequenos rollout/score/VJP F7 e seus gates F9, composição C-only e R+B+C curta (mesmas condições de independência; prismas de visitação variável/ordem/denominador/máscaras). Preregistro do roster e limites de C antes de qualquer execução nativa; não diminuir H16 para caber. Fila do C será completada prospectivamente depois de aceitar seu oráculo.

F9 revisa o checklist de 10 itens de cada produtor, congela os SHA/tree/manifest e deltas reversos exatos até fontes históricas, toolchain, fixture, observer e limites antes de native. No score, edge cases/invalid/terminal/hinge e controles adversários; no trecho composto, cada braço com own verified final teacher real GPU, compare mesmo snapshot às referências independentes, flags/counters/IDs exatos, per-term loss/gradients/combined Adam, keep source immutable, no silent CPU correction. O teto privado combinado permanece 96 MiB; confirmar envelope completo de precise ABI incluindo buffers, staging, mirrors e audit, cap−1: recusar antes da alocação se não couber. Não reduzir papéis científicos, precisão ou workload para obter velocidade. Sem resultados de desempenho/hardware/publicação.

Após os gates curtos B e C, planejar qualidade longa separadamente, perfis próprios e referência stock independente com cada respectivo teacher, seeds 0/9/17 pilotos e 7/23/41 heldouts, somente se pilotos elegíveis; ação MLP explicitamente, 4/8 starts disjuntos, mesmas condições R80 (chega/permanece/admissível, custo mediana e máximo ≤1,05× referência+dt), sem retune nos heldouts. Seleção de perfil, limites e treino longo 80+100 serão congelados antes de observar. Outras configurações, perdas D/E, hardware, FP64 refinement, PH04, produto, Auto e demais bancadas permanecem fora de aceites desta trilha.

## WorkPackages iniciais

| WP | Frente | Dependência principal | Escopo |
|---|---|---|---|
| RVB01-F6-RB-ORACLE | F6 | RVA07 etc. | oráculo B/R+B |
| RVB02-F1-TERMS-SESSION | F1 | RVB01 | capability RB |
| RVB03-F7-SCORE | F7 | RVB01/02 | componente estrutural |
| RVB04-F9-SCORE-NATIVE | F9 | RVB03 | gate nativo isolado |
| RVB05-F7-RB-RESIDENT | F7 | RVB04 | composição estrutural |
| RVB06-F9-RB-SHORT | F9 | RVB05 | gate nativo 2 epochs |
| RVC01-F6-C-ORACLE | F6 | RVB06 | oráculo C/R+B+C |

Os sete novos registros nascem PENDING. Seus allowed_paths, dependências, comandos literais e critérios estão em PROJECT_STATE.json. Não há alteração da matemática de produção nem aceite novo neste adendo. As etapas ainda não formalizadas de C/qualidade longa terão novos WPs e dependências antes da implementação. Nenhum manifesto de gate histórico é reescrito; evidência antiga é reproduzível no próprio commit.
