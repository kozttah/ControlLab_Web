# ControlLab Web | Experimento Rust/WASM para VI sem malha

Experimento isolado sobre a revisão `1cdf914a7929cfbbc6dc3187bd19217601a0fa4f`. Sem integração, publicação ou alteração da fila de desenvolvimento. Os programas nesta pasta rodam em processos e Workers de teste. Não importe o adaptador na aplicação.

## Decisão inicial

Vale prosseguir com Rust para os trechos de maior custo do treino sem malha. O protótipo híbrido reduziu o tempo do térmico 6D de 357,29 s para 8,13 s e preservou os instantes de chegada. A pergunta seguinte é quanto desse ganho sobreviverá quando a planta for definida em tempo de execução pelo usuário. Neste piloto, compilamos antecipadamente uma biblioteca por modelo. Não houve medição em celular ou na máquina doméstica, nem ensaio com malha, SDP ou outras bancadas.

## Treino no Chromium

Mesmo motor Python da bancada, dois treinos sucessivos com passagem do crítico congelado, 40 atualizações de VI, Gauss–Newton ativo, 80 épocas de pré-treino e 100 de refinamento, horizonte 16. Custos de tempo mínimo com passo fixo. Os pesos dos termos de regressão, violação de Bellman e retorno de trajetória são 1, 0,5 e 0 no pré-treino e 1, 0,5 e 0,5 no refinamento. Ponto flutuante de 64 bits e uma thread de cálculo por Worker. O tempo inclui transferências entre módulos, extração final dos alvos e simulação de validação. Exclui compilação, criação do Worker, carregamento dos motores e exportação do JSON de medição. O protocolo chama diretamente o treinador e o diagnóstico da bancada, sem interface, orçamento RPC ou temporizador do produto.

| Modelo | Pyodide vetorizado | Híbrido SIMD | Ganho observado | Permanência no híbrido |
|---|---:|---:|---:|---:|
| Térmico 6D | 357,29 s | 8,13 s | 44,0× | 6/6 |
| VANT longitudinal 6D | 117,17 s | 2,26 s | 51,9× | 4/4 |
| Anel sintético 12D | sem treino longo pareado | 11,19 s | — | 6/6 |
| Anel sintético 20D | sem treino longo pareado | 16,35 s | — | 4/6 |

Semente de treino 0. Térmico e anéis com 3.072 pontos, 512 de validação, lote 128, duas camadas de 32, comando a cada 0,2 s, 3,6 s para chegar e mais 1 s de observação. VANT com 1.536 pontos, 96 de validação, lote 64, duas camadas de 14, passo de 0,18 s, prazo de 28 s e janela de 3 s. Usamos o alvo em caixa, ações em [-1,1], RK4 com um subpasso no treino e três (VANT) ou quatro (demais) na verificação. As partidas e equações dos problemas 6D estão nos dois JSON da galeria. A rotina cases.py amplia o anel com acoplamento cúbico entre vizinhos, dissipação local, dois atuadores opostos e repetição das coordenadas das seis partidas até completar a dimensão. São problemas sintéticos distintos, sem alegação de equivalência física.

No térmico e no VANT, as duas implementações obtiveram a mesma permanência e os mesmos contatos em cada partida. Para o térmico, os tempos foram 1,0 / 1,0 / 1,2 / 1,2 / 1,0 / 1,0 s. Para o VANT, 10,26 / 19,62 / 9,54 / 6,84 s. O maior desvio absoluto nos pesos finais do ator foi inferior a 4e-10 nesses pares. O térmico SIMD também fez 6/6 nas sementes de treino 1 e 2 com as mesmas partidas. No anel 20D, as partidas 1 e 5 perderam o prazo e as partidas 2 e 6 chegaram exatamente no limite. Permanência é uma métrica de janela finita. Não certifica invariância, estabilidade ou otimalidade.

Para medir o ganho em 12D e 20D sem extrapolar o tempo de um treino completo, também rodamos dois passos de VI, uma época inicial e duas de refinamento com todos os pontos. Em 12D, os tempos foram 74,372 s e 0,766 s, com 4/6 para os dois motores. Em 20D, foram 198,354 s e 1,043 s, com 1/6 para os dois motores. Os tempos de contato coincidiram. Essa comparação curta usa proporções de trabalho diferentes das do treino completo e não permite aplicar os fatores de aceleração ao orçamento longo.

## Atribuição do ganho

- O gerador build.py lê a fita de expressões já validada pelo projeto e emite Rust para a dinâmica e o produto vetor-jacobiano. Cada modelo é recompilado por rustc. Os operadores disponíveis cobrem só as quatro plantas de teste. Nenhum texto livre de usuário é compilado.
- kernel.rs calcula RK4, adjuntos, inferência das MLPs, busca gulosa, perda de um passo e gradiente do retorno por retropropagação temporal. A rotina de busca conserva o nominal, os extremos, a ordem dos empates e os três comprimentos de passo projetado. O ator nunca fornece a ação do alvo de VI.
- Para custo unitário e passo fixo, a primeira linha do jacobiano dos dois resíduos do Gauss–Newton é zero. Se a outra linha é j e seu resíduo é r, a direção amortecida é −jᵀr/(‖j‖²+μ). O código preserva diferenças finitas, amortecimento, saturação e verificação pelo custo repropagado. Essa redução em geral deixa de valer com custo quadrático. Na retropropagação, a derivada dos i passos anteriores é 1/(1+i Δt (1−q))² pela composição harmônica.
- O adaptador mantém no Python a amostragem, ordem e agrupamento dos pontos, geração dos pesos, regressão, Adam, combinação das perdas e a avaliação independente das trajetórias. Os cálculos são transferidos por lote, sem chamada JS por estado. A ponte refaz cópias e ainda transfere os pesos. No térmico instrumentado, circularam 242.381.208 bytes somados nas duas direções. A memória linear do módulo SIMD foi 3.211.264 bytes. Nenhum desses valores é o pico de memória do navegador.
- Com semente 0, três execuções do térmico por variante deram medianas de 9,36 s sem SIMD, 8,13 s com SIMD e 8,11 s com SIMD e alocação dinâmica de espaços temporários. Não detectamos vantagem clara da pré-alocação nesse recorte. A variante dinâmica conserva os buffers de entrada e saída e altera as fitas e os estados temporários. A tabela usa a mediana das três execuções SIMD da semente 0 e a única medição de referência. O campo speedup no JSON compara a primeira execução de cada par. A diferença entre habilitar e desabilitar SIMD é bem menor que o ganho total. Não atribuímos o ganho total exclusivamente à linguagem.
- Remover os símbolos reduziu o binário do térmico SIMD de 1.645.994 para 53.208 bytes. A execução compacta levou 8,29 s. A instalação adicional medida separadamente foi de aproximadamente 2 s, incluindo importação do adaptador e dependências Python no Worker. Não é um tempo de download pela internet.

## Ensaios congelados

Medianas em ms, com um aquecimento e três repetições. VI calcula os alvos de 256 pontos com GN. A coluna de trajetória mede o retorno e todos os gradientes do ator em 64 origens por até 16 passos. As magnitudes são indicativas, sobretudo para chamadas submilissegundo.

| Planta | VI CPython / Rust nativo | VI Pyodide / Rust SIMD | Trajetória Pyodide / Rust SIMD |
|---|---:|---:|---:|
| Térmico | 144,14 / 1,75 | 254,2 / 3,2 | 102,7 / 1,4 |
| VANT | 44,64 / 0,49 | 90,2 / 1,7 | 64,1 / 0,3 |
| 12D | 401,77 / 2,37 | 681,6 / 4,5 | 343,9 / 2,0 |
| 20D | 1.181,69 / 2,94 | 1.922,1 / 5,2 | 853,5 / 3,4 |

Em cada ambiente, a referência e Rust receberam os mesmos estados e pesos. Houve concordância nas máscaras de admissibilidade, contagens de avaliação e invalidações. No VANT, 127/256 origens admitiram sucessor e 50/64 trajetórias iniciais foram inválidas. O descarte precoce afeta o tempo. O maior erro absoluto de ação foi inferior a 1e-9 nos pares avaliados. results.json guarda as amostras, os desvios, as contagens e os contatos, inclusive quando uma execução é curta. Os arquivos completos são regenerados em out/.

## Reprodução

Linux x86-64, CPU AMD EPYC 9V45, rustc 1.100.1, Python 3.12, NumPy 2.3.5 e SciPy 1.17.0 no nativo. Chromium headless 158.0.8127.0 via Playwright 1.62, Pyodide 0.27.5, NumPy 2.0.2 e SciPy 1.14.1 no navegador. As medições são exploratórias, com uma execução por configuração salvo indicação. Houve sobreposição de processos de teste no mesmo host. A variação entre máquinas e execuções requer nova medição antes de fixar um orçamento.

A partir desta pasta em um checkout da branch, com Python, rustup e npm disponíveis, execute em Bash

~~~bash
export PYTHONPATH="$(cd ../.. && pwd)"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m pip install numpy scipy playwright
python -m playwright install chromium
rustup target add wasm32-unknown-unknown
npm install --no-save --package-lock=false pyodide@0.27.5
python dependencies.py
python build.py
python probe.py
python browser.py {thermal,vant,ring12,ring20}:{ref,scalar,simd}:probe
python browser.py thermal:{ref,scalar,simd,heap,compact}:full vant:{ref,simd}:full
python browser.py thermal:simd:full:1 thermal:simd:full:2
python browser.py thermal:{scalar,heap,simd}:full:0:r2 thermal:{simd,heap,scalar}:full:0:r3
python browser.py {ring12,ring20}:simd:full {ring12,ring20}:{ref,simd}:short
python browser.py thermal:simd:short
python report.py
~~~

O servidor local escuta apenas em 127.0.0.1. PYODIDE pode apontar para uma instalação preparada e CHROMIUM para um executável já instalado. Cada caso roda em um Worker novo. A variante short usa duas atualizações do crítico, uma época inicial e duas de refinamento do ator. A escolha full usa o mesmo orçamento longo nos quatro casos. O adaptador troca funções só no processo de teste e exige um binário correspondente ao modelo, dimensões, custo e horizonte. Não há suporte a chamadas concorrentes na mesma instância. Para trabalhar em outro modelo, altere explicitamente os casos admitidos e revalide o gerador e o adaptador.

## Próxima decisão

Implementar e medir a mesma fita de expressões interpretada por Rust em tempo de execução, sem rustc na máquina do usuário. Comparar essa versão com a especializada, inclusive com custo quadrático, alvo LQR e rejeições de domínio. Repetir em um celular físico e no computador doméstico com tempos de partida, pico de memória e cancelamento. Uma experiência separada pode avaliar o método com malha. Nenhum resultado aqui justifica migrar as outras bancadas.
