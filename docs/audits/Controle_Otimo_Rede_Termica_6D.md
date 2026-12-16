# Exemplo acoplado para a bancada sem malha

O exemplo principal representa seis temperaturas normalizadas, com dois
atuadores reversíveis nos nós 1 e 4. Cada aresta transporta calor na
forma k·Δ + 0,16·Δ³. O fluxo entra com sinais opostos nas duas zonas, e
cada zona também perde calor para o ambiente. Os atuadores não entram
nas equações dos nós 2, 3, 5 e 6. O jacobiano da dinâmica na origem tem
posto 6 na matriz de controlabilidade linear. Este cálculo local não
certifica a controlabilidade com os limites do exemplo.

O custo de estágio é 1 e o alvo exige as seis temperaturas em [−0,18;
0,18]. Na bateria, há 3,6 s para avaliar a primeira entrada e 1 s para
observar o mesmo ator após a entrada. O prazo não entra no treino. Com
comando nulo e uma observação estendida até 12 s, os tempos amostrados
nas mesmas partidas foram [4,4; 4,4; 1,2; 1,2; 4,4; 4,4] s.

## Checagem científica antes de publicar

CPython, 3.072 colocações, 512 sondas, 64 atualizações; Gauss–Newton
desligado, passo 0,2 s. O ator não foi treinado com ações fornecidas nem
com rótulos de uma solução em malha. Os ensaios abaixo reutilizam seis
partidas por semente; não são 18 condições iniciais independentes.

| Semente | Chegadas / partidas | Permanências / partidas | Entradas em segundos |
| --- | --- | --- | --- |
| 0 | 6/6 | 6/6 | 3,2 / 2,8 / 1,2 / 1,2 / 3,0 / 2,8 |
| 17 | 6/6 | 6/6 | 3,2 / 3,4 / 1,2 / 1,2 / 3,2 / 3,4 |
| 23 | 5/6 | 5/6 | 3,6 / 3,4 / 1,2 / 1,0 / sem entrada / 3,4 |
| Comando nulo | 2/6 | 2/6 | – / – / 1,2 / 1,2 / – / – |

Uma lei local simples, u = −tanh(4·[x₁, x₄]), também entrou e permaneceu
nas seis partidas, com entradas entre 1,0 e 1,4 s. Essa lei não é usada
no treino ou na execução do exemplo. A rede melhorou em relação ao
comando nulo, não em relação a esse comparador. O exemplo mede o
comportamento em um problema verdadeiramente acoplado, sem afirmar
que o treinamento achou o tempo mínimo. O exemplo anterior segue
disponível como teste rápido desacoplado.

No navegador Chromium real com Pyodide e viewport de 390 px, a galeria
carregou o exemplo sem preparo externo. Com a configuração padrão, 6/6
entraram e permaneceram; os tempos coincidiram com a semente 0 acima.
A execução completa levou 141 s nessa máquina de teste Linux, incluindo
a preparação e a bateria. Não é uma medição em celular físico. A
configuração .ctrlab é passiva e não contém pesos, resultados ou código.
