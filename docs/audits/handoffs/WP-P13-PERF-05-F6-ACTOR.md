# Handoff F6 — WP-P13-PERF-05-F6-ACTOR

Base `0013a2b4d1cfc78bb38d21aa7096c2b3770fcdc3`; candidato de produção para revisão F9, sem publicação.

## Comportamento

- O ator do ajuste da VI harmônica usa uma rede densa ReLU/tanh genérica em lotes: saídas, pré-ativação da última camada, VJP de parâmetros e VJP de estado. A topologia e os parâmetros são os da requisição, sem especializar o modelo. A ativação adicional só existe quando estão presentes os dois kernels MLP. Se indisponíveis, usa a referência existente. A rede do crítico, Adam, amostragem, assinatura dos snapshots, condições de parada e avaliação final permanecem em Python.
- R/B/C conservam os testes de atividade em Python, inclusive a dobradiça positiva de B. E preserva a amostragem RNG, trajetória escalar e sua seleção de casos, com VJP MLP em relação à pré-ativação quando disponível. D conserva a máscara da primeira chegada, o custo 1 e VJP zero em trajetórias inválidas, e a soma de contribuições em ordem temporal. Cada fatia de D usa a reversa física de RK4 já existente e pode executar em Rust a combinação `dx_modelo + dx_ator_normalizado / escala` e o fator harmônico para a acumulação de parâmetros. O crítico terminal e a orquestração temporal seguem no host.
- Cada kernel aceita até 512 linhas; o host divide lotes maiores sem mudar a permutação. Os buffers temporários do VJP vivem por bloco, e no forward multibloco só um buffer total empacotado fica vivo. São preservados os limites operacionais já aplicados pelo produto; o kernel também rejeita mais de 10 larguras, largura fora de [1,256], mais de 262.144 parâmetros e dimensão de estado do adjunto fora de [1,20]. O vetor de parâmetros empacotado é invalidado antes de cada Adam. Cancelamento é verificado entre lotes; não é engolido pelo retorno escalar. Valores IEEE são comparados com as tolerâncias de teste, sem exigir identidade binária de BLAS e libm.

## ABI para WP06

ABI v1 preservada e sem imports Wasm novos. Parâmetros e ativações são f64 contíguos row-major; as larguras são i32 incluindo entrada/saída. `num_params` é a soma por camada de `(ins+1)*outs`. Para cada camada entram `ins*outs` pesos seguidos de `outs` vieses. `saved_width` é a soma dos tamanhos, e cada linha de `saved` contém entrada, saídas ReLU intermediárias e saída tanh.

- `cl_actor_mlp_forward_batch(rows, layers, widths*, num_params, saved_width, params*, input*, saved_out*, raw_out*)`. Última pré-ativação separada, forma `[rows, widths[-1]]`.
- `cl_actor_mlp_vjp_batch(rows, layers, widths*, num_params, saved_width, flags, params*, saved*, cot*, grad_params_out*, grad_inputs_out*)`. Bits 0=cotangente em pré-ativação (se zero, cotangente em tanh), 1=gradiente de parâmetros somado nas linhas, 2=cotangente de entrada por linha. Pelo menos um dos bits 1/2 deve estar ativo. Saída inativa pode ser nula.
- `cl_actor_trajectory_adjoint_batch(rows, d, stage*, tail*, model_dx*, actor_dx*, scale*, dx_out*, factor_out*)`. Cada custo/valor/fator: `[rows]`; três matrizes de cotangentes: `[rows,d]`; escala: `[d]`. A máscara de validade pertence ao chamador.
- Os kernels retornam 0 para sucesso, 1 para geometria/buffer/modo inválido, 2 para resultado não finito ou escala inválida. Em falha, não consumir as saídas. O Worker deve atualizar vistas depois de crescimento da memória. O bridge injetado recebe `network_forward(widths,params,inputs) -> (saved,raw)`, `network_vjp(widths,params,saved,delta,flags) -> (grad_params,grad_inputs)` e, opcionalmente, `trajectory_adjoint(stage,tail,model_dx,actor_dx,scale) -> (dx,factor)`. Agregar `rust_actor_mlp_forward_batches/rows`, `rust_actor_mlp_vjp_batches/rows` e `rust_actor_trajectory_batches/rows` só depois de chamadas com resultado válido. Primitivas Python e contingências têm contagem separada. Não se mede a velocidade pelo número de chamadas.

## Evidência

- Testes focados: topologias distintas com três saídas, dois passos Adam, lote 530 dividido, cotangente tangente/pré-ativação, R/B/C/D e ramos alvo/saída do domínio, reajuste a partir do mesmo snapshot e histórico com todos os termos R/B/C/D/E ativos conforme fase, falha e cancelamento com proveniência sem Rust falsa.
- Pacote de aceitação: 10 testes Rust, build wasm32 release, 18 testes Python. A prova Node instanciou o módulo real sem imports e verificou forward e duas modalidades de VJP pelo oráculo analítico, adjunto D e rejeição de limites de lote e layout.
- Format gate, Ruff e mypy passaram. O Node prova a ABI isolada, não o Worker real; nenhuma conclusão de velocidade, ativação de dispositivo ou aceite da fase é feita aqui.
