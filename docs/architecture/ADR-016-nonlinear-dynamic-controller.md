# ADR-016 — Lei dinâmica não linear PDC + observador TS

**Estado:** candidato, em beta para a receita setorial explícita.

## Decisão

A saída do comando **Compor PDC + Observador TS (não linear)** é um
`NonlinearDynamicController`. A realização linear aprovada na Fase 15
permanece acessível separadamente como **prévia nominal**, sem ser confundida
com uma simulação da lei agendada. Projetos que já guardam um
`DynamicController` não são reclassificados ao serem abertos.

O objeto 1.0.0 contém três snapshots canônicos passivos (planta TS, PDC e
observador), a identidade/revisão do composto e a receita allowlisted
`ts_pdc_sector_observer_explicit_v1`. Nenhum código executável é recebido
ou armazenado como implementação. A lei fica determinada pelas revisões
salvas, sem depender de uma planta com o mesmo nome selecionada no Workspace.

## Semântica da receita

- Estado interno: estimativa `x_hat`; entrada: medida `y`; saída: atuação `u`.
- Reconstruir `x_tilde` a partir de `x_hat`, substituindo apenas as coordenadas
  necessárias às premissas medidas quando existe um sensor isolado e invariante.
- Calcular os pesos completos `h` em `x_tilde` com os produtos dos setores.
  Os bits e os limites da receita são normativos, não o texto de exibição
  de cada função de pertinência. Obter os pesos medidos `h_m` exclusivamente dos eixos medidos da receita
  fatorada, na ordem da base de ganhos do observador.
- Calcular primeiro `u = −K(h) x_hat` ou `u = +K(h) x_hat`, conforme
  `feedback_sign`. Este mesmo vetor é usado para atualizar o observador.
- Para as matrizes completas `A_f, B_f, C_f` e medidas `A_m, B_m, C_m`:
  ```text
  y_hat = C_m x_hat + (C_f - C_m) x_tilde
  d/dt x_hat ou x_hat[k+1] =
      A_m x_hat + B_m u
      + (A_f - A_m) x_tilde + (B_f - B_m) u
      + L(h_m) (y - y_hat)
  ```
- A API aditiva `core.compose_nonlinear_pdc_observer` valida e cria o objeto.
  `core.evaluate_nonlinear_controller` calcula o ponto `u, y_hat, state_update`.
  Em tempo contínuo devolve a derivada; em tempo discreto, o próximo estado.
  Não avança nem integra a planta.

## Limites explícitos

Primeira receita: regulação, modelo setorial com hipercubo completo, `D=0`,
sem dados externos de agendamento e sem dependência instantânea de `u` nos
pesos. As premissas medidas precisam ser reconstruíveis pelos próprios
canais de `y`. Uma seleção incompatível ou avaliação fora dos setores
é recusada em vez de usar médias, supor sensores, ou simular a aproximação
linear. Observadores legados sem os vértices medidos de atuação podem ser
recalculados na Aba 7. Outros perfis são extensões futuras: entradas de
referência ou externas, pesos não setoriais ou um laço algébrico explícito.

A avaliação não certifica estabilidade nem adota o princípio da separação
como garantia para a dinâmica não linear. Não foi adicionada dependência
de MATLAB ou um novo workflow de CI.
