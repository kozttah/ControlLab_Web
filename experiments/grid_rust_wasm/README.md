# Controle ótimo com malha em Rust e WebAssembly

Experimento isolado sobre db6d1963f57ce182d42fd68ece401b8dc8040154. O solver publicado permanece intacto. A experiência [sem malha](../meshless_rust_wasm/) usou código especializado por planta. Aqui o mesmo módulo de 54.555 bytes atende às seis configurações. O usuário final não precisa de compilador. O alvo usado foi wasm32-unknown-unknown, sem Emscripten no módulo Rust.

## Decisão

Recomendo oferecer primeiro a iteração de política em Rust com transporte Python. No maior caso, essa troca sozinha economizou 3,27 s dos 3,66 s que conseguimos economizar. Depois, para os modelos compatíveis, vale construir as transições diretamente no módulo. Isso evita duplicar a tabela entre os motores e permite compartilhar o interpretador das expressões com o treino sem malha, se implementarmos e validarmos também a passagem reversa.

| Caso | Nós × ações | Pyodide (ms) | Transporte Python + Howard Rust (ms) | Transporte e Howard Rust (ms) | Ganho total |
|---|---:|---:|---:|---:|---:|
| Integrador | 17 × 3 | 2,8 | 1,6 | 0,2 | 14,0× |
| Oscilador | 81 × 3 | 26,6 | 7,8 | 0,8 | 33,3× |
| Oscilador refinado | 1.681 × 7 | 205,1 | 59,5 | 21,8 | 9,41× |
| Anel cúbico 3D | 4.913 × 5 | 516,6 | 182,9 | 111,5 | 4,63× |
| Anel cúbico 5D | 16.807 × 3 | 2.103,1 | 609,4 | 456,3 | 4,61× |
| Anel cúbico 5D refinado | 59.049 × 3 | 4.990,6 | 1.723,6 | 1.327,4 | 3,76× |

Chromium 158.0.8127.0 local, Worker novo por caso, Pyodide 0.27.5, f64, uma thread de cálculo, sem SIMD explícito. Um aquecimento no oscilador pequeno e três repetições em ordem fixa por caso. Medianas dos totais. A versão híbrida reutiliza o transporte da referência e contabiliza seu tempo uma vez por solução, mais empacotamento, importação, solução e cópia da resposta. A terceira coluna de tempos inclui conversão das expressões pelo Python e as cópias da interface. Excluímos validação inicial comum, criação do Worker, carga dos motores, comparação das tabelas e interface gráfica. A instalação adicional do WASM local levou de 2,3 a 3,3 ms. Os fatores dos casos pequenos são sensíveis à resolução do relógio e ao aquecimento. Não medimos celular nem computador doméstico.

No maior caso, montar a tabela levou 1.362,7 ms em Python. Empacotar e importar a tabela em Rust levou 7,4 ms para 18.895.704 bytes. A via direta recebeu apenas 2.136 bytes, gastou 980,2 ms com modelo e transporte e 343,8 ms na solução com devolução de 944.992 bytes. As medianas por etapa podem vir de repetições diferentes. A transferência pesou pouco no tempo. A memória ainda importa. O campo heap registra a memória linear final do módulo compartilhado pelos dois braços Rust, inclusive a extração para diagnóstico. Não mede pico do navegador nem consumo isolado de cada braço. O número de pares estado-ação continua crescendo exponencialmente.

## Reuso e equivalência

- O próprio OptimalControlProblem valida os dados. Usamos os eixos da bancada e a ReverseTape já existente para enviar índices, operações e constantes. Rust interpreta só a passagem direta. Não há geração de código a partir de texto de usuário. A versão híbrida usa diretamente build_transport. A referência chama solve_policy da bancada.
- O passo de 0,125 s usa comando constante, trapézio implícito na dinâmica e trapézio no custo. Há alvo absorvente em caixa, rejeição de saídas e interpolação linear em simplex com d+1 vértices. O integrador tem custo unitário. O oscilador usa 1+x²+0,1u². Nos anéis, o custo é 0,05 mais a soma dos quadrados dos estados e 0,1u². Equações e domínios em cases.py.
- Para valor harmônico interpolado z e custo de etapa g, aplicamos (z+g(1−z))/(1+g(1−z)). A iteração de política de Howard usa busca reversa no grafo de pesos positivos, avaliação inferior e superior, tolerância 1e−8, até 10.000 varreduras por avaliação e 100 etapas externas. Preservamos a ação vigente nos empates numéricos. A comparação cobre toda a política nodal, inclusive marcadores dos nós sem decisão.
- Nos seis casos, nas duas plataformas, as máscaras de alvo e admissibilidade coincidiram, sem divergências de índices com peso positivo, decisões ou contagens de iterações. No Chromium o erro máximo no valor foi 2,23e−16 ou menor, e no nativo ficou abaixo de 3,34e−16. O integrador confere também o valor analítico 1/3 em x=0,5. São verificações de equivalência discreta. Não medimos trajetórias fora dos nós ou erro contra a solução contínua geral.

## Limites de integração

Somente casos internos confiáveis. A interface binária ainda usa asserts e uma instância exclusiva por Worker. O transporte direto cobre uma entrada, malha uniforme de até cinco dimensões, no máximo 100 mil nós, 125 ações e um milhão de pares, até 512 operações da lista em bench.py. Antes de expor ao público, validar buffers, domínios e orçamento, tratar erros sem abortar, permitir cancelamento e progresso, conferir ciclos e empates em outros problemas e manter o caminho Python. Para passo rígido sem convergência de Picard em 48 tentativas, prepare retorna falso. edges.py demonstra separadamente a recuperação via Python com raiz numérica, além de testar estados inalcançáveis e os dois limites de iterações. A bancada ainda não faz essa seleção automática. Faltam malhas adaptativas, múltiplas entradas, terminal LQR e ensaios em aparelhos físicos. Não houve mudança dos limites do produto.

## Reprodução em Linux

Na raiz da branch experimental, com Rust, Python e npm disponíveis, execute em Bash

~~~bash
cd experiments/grid_rust_wasm
export PYTHONPATH="$(cd ../.. && pwd)"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m pip install numpy scipy playwright
python -m playwright install chromium
rustup target add wasm32-unknown-unknown
npm install --no-save --package-lock=false pyodide@0.27.5
python ../meshless_rust_wasm/dependencies.py
sh compile.sh
python edges.py
python bench.py
python browser.py
python verify.py --collect
~~~

Para conferir só os resultados salvos, rode python verify.py com o ambiente Python do projeto. native.json e browser.json contêm as três amostras, medianas, resíduos, erros e contagens. O servidor de testes usa apenas 127.0.0.1. As variáveis CHROMIUM e PYODIDE permitem apontar para instalações locais. Para medir somente o maior caso, use python browser.py large e consulte out/large.json.
