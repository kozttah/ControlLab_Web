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

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | ABI v1 aditiva e avaliação terminal injetável em malha e sem malha. |
| 2 | Preparação Riccati e verificação permanecem Python; nenhum motor novo anunciado pelo Worker. |
| 3 | Oráculo independente com 360 pontos em 3, 6 e 20 estados, comando físico e diferenças finitas. |
| 4 | F9 separada reproduziu fronteira, eixos ativos/fixos e estados de contato. |
| 5 | Fontes e testes F6, handoff permitido; estados anteriores preservados. |
| 6 | Cargo 10/10, builds native/WASM, gate Python 12/12 e três oráculos adicionais. |
| 7 | Python original continua disponível, sem saturação artificial ou alterações de normalização. |
| 8 | Bateria independente 9/9 para contato/chaveamento e simulação em malha e sem malha. |
| 9 | Sem alegar certificado global, integração ao navegador ou ganho. |
| 10 | Escopo exclusivo da avaliação terminal em execução; conexão ao Worker será validada posteriormente. |

## 5. Revisão independente

- Revisor independente: F9, separado da autoria F6.
- Commit SHA auditado: 32e541c8eaf5a495916429629242807845f934fe; árvore 1e6398e219ea04cc5cbdb6ed384674fc807835a7 idêntica à de 079146370ed7bf0a3b4e7a67ed12cebeb6036610.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para avaliação terminal LQR injetável, sem promoção em produção.
