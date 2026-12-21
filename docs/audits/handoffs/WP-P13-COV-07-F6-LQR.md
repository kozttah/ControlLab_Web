# WP-P13-COV-07-F6-LQR — candidato F6

Base `d967123054c5e7af84a9cd6306d0647d8b9bd079`. Preparação do trim,
linearização discreta, Riccati, escolha do raio, verificação numérica
amostrada e evidência continuam em Python sem alterações. A região
preparada não constitui certificado global.

## Kernel e contrato

A função opcional `cl_terminal_lqr_batch` preserva a ABI v1 já
publicada. Recebe estados físicos, centro, comando de equilíbrio,
índices ativos na ordem de P/K, P, K, rho, limites físicos de comando e
modo do contorno. Retorna por linha W, valor harmônico, pertinência,
validade do comando, comando físico **sem saturar** e gradiente físico
do contorno. A coordenada congelada é comparada exatamente; seu
gradiente é zero. A fronteira ambígua por arredondamento pede
reavaliação na referência Python. O host conserva a validação do
comando e da caixa física durante a integração.

`RuntimeTerminalLQR` recebe callback confiável, não payload externo. A
malha usa lotes para pertinência em até 8.192 estados (ordem original),
com contorno e lei local preservados. A bancada sem malha recebe o
mesmo objeto pelo resolvedor terminal, e o contato e a lei local são
usados pelo ator, pela enumeração e pelo adjunto do ramo terminal.
O seletor não substitui o alvo pelo retângulo envolvente. O caminho
compilado de uma retenção RK4 inteira ainda é específico de alvo
caixa; este pacote não remove essa restrição nem declara nova
capacidade no Worker.

## Verificação

Os testes ligam o Rust nativo à mesma interface injetável. O caso com P
cruzada, ordenação não canônica de estados ativos, coordenada congelada
e caixa de comando assimétrica usa referências analíticas. A comparação
na fronteira exercita o ponto exato e suas duas representações vizinhas;
o fallback reproduz inclusão bilateral e não satura. Verificação de
malha e de bancada sem malha mede primeiro contato 0,125 s e permanência,
mesmas trajetórias e mesma sequência de chaveamento. O teste falso de
adaptador impede importar ctypes e rejeita resposta com forma incorreta.
O navegador precisa da etapa de integração do Worker; não houve
benchmark do navegador nem promessa de aceleração global.
