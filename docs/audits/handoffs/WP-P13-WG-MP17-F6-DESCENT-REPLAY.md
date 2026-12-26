# Handoff produtor F6 — WP-P13-WG-MP17-F6-DESCENT-REPLAY

**Estado:** candidato local, sem aceite F9; não houve commit/push/publicação. Base
`2b329d4a891de2b48c441c0966cabe53c1bab28c`, tree
`e1dcde335823cf8ca93f3d4b31190567f286d9a2`. CL-DIR-001, Apêndice E,
adendo MP17–MP21; dependências MP08/MP13/MP14. Orçamento check retornou 2/1
(STOP diário); autorização explícita do coordenador para continuar apenas
esta frente WebGPU registrada no adendo; **sem record-task pelo produtor**.

## Alterações e hipótese

Novo `webgpu_mp_descent_replay.py`: avaliador explícito, local, opt-in privado
`harmonic_vi_mp_training(..., descent_replay_scratch_bytes=0)`. Não é um
campo DTO, seletor ou ABI. F1/Worker/UI não alterados; nenhuma promoção de
MP04/05/06/16 ou Auto. Se reserva de cache inicial também solicitada, MP17
desabilita a nova opção; composição posterior é MP19. Os perfis EPI/MEPI,
Rust MAX e stable permanecem inalterados.

A avaliação original escalar continua sendo o oráculo. Apenas descida VI
privada 6D VANT, duas ações, GN-off, crítico 14×14, modelo, grafo/tape,
caixas, normalização, dt=0,18, custo unitário e substep=1 pinados. O
frozen critic é checado pelo digest original (formas, ordem e bytes),
storage f64 nativo little endian somente leitura e testemunho weakref
do objetivo criado pela fábrica local autorizada. Assinatura de tape
8acf40eb...; nenhuma mutação global. Identidade, tipos, dimensões,
bytes dos buffers e referências de objetos são conferidos antes de
usar um valor. Entrada não elegível, informação obsoleta ou falha
opcional segue escalar; cancelamento e erro de limite de recurso propagam.

O lote executa RK4 e tape reversa em paralelo por lanes, mas usa ufuncs
sin/cos NumPy 0-D em ordem escalar, critic GEMV de uma linha e composição
de floats Python na ordem original. Não alterar strict <, ordem
row/slot, incumbente, _recheck, GAP/BOUNDARY, escolhas/contadores/fallback
do MP original. Interpretamos "guarda ambígua" como preservar o
**gatilho e o caminho lógico original**: um replay FP64 por near_tie
pode usar o mesmo valor exato quando a lane é fisicamente interior
e comprovadamente elegível, não uma aproximação. Lane inválida,
malformada, terminal, próxima de fronteira física/target (1e-4) ou não
finita fica no escalar. Quando o grupo original decide replay integral,
a memória do avaliador já foi liberada no finally anterior à chamada
Group.replay. O F9 deve concordar independentemente com esta
interpretação, sem flexibilizar limiares.

## Scratch e contadores

No DTO congelado: 191 caracteres-fonte, 70 ops reais, n=6/m=2/s=1.
B=64.000 B/linha, largura131, parcela tape=8.384.000 B dentro da
referência 12.520.576 B; transporte 54.588.288 B permanece inalterado.
Não se usa a reserva MP11/12 nem há alocação numérica quando OFF ou
cap incompatível. K=min(64,floor((cap - 128.000 - B)/(2B))); cap do
piloto não pode ultrapassar a parcela de tape admitida. Reserva
K*B tape + K*B resultados/transientes/containers + B eventual escalar +
128.000 fixos =8.384.000 B no caso K=64. Fixos: 64k cobrem duas
identidades de arrays planos (393*(8*8+2*8) por cópia), 32k
índices/máscaras/roster, 32k identidade e bookkeeping. Reserva adicional
K*B cobre gathers, fitas temporárias extras, arrays de saída e
objetos/cópias por lane. É modelo conservador de bytes, não RSS/PSS ou
prova de heap WASM; auditoria composta F1 ainda necessária. Sem reduzir
transporte.

Grupos de linhas contíguas (até 3 slots) têm até 21 linhas/63 lanes;
criação preguiçosa no primeiro replay solicitado, um bloco retido.
Cópias por score são independentes, nunca views das fitas. Limpeza antes
do próximo bloco, retorno/erro/cancel/grupo integral. Retenção ativa
modelada chega a zero. Contadores privados separados: tentativas brutas,
lanes admitidas à fita (não afirma término em caso de interrupção),
válidas pré-computadas, consumos e consumos únicos, descartadas,
inválidas, lanes recusadas por falha e requisições escalares. O custo
especulativo não é interpretado como economia do contador MP original.
Os contadores históricos de replay e motivos não mudaram.

## Evidência de produtor

Testes em checkout isolado; Python 3.12, NumPy 2.3.5, SciPy 1.17.0,
Ruff 0.11.13; CPU com OpenBLAS_NUM_THREADS=1. Sem fixtures ouro ou
tolerâncias alteradas. Os 18 testes produtores cobrem OFF/ON
end-to-end, comparação escalar bitwise de valores inclusive entradas
descartadas de bloco, guardas adversárias, limite zero/pequeno,
12D/20D e modelo diferente recusados, identidade obsoleta, callback
impostor anterior à construção, cancelamento antes/durante bloco,
mutação na segunda consulta de cancelamento imediatamente antes da
reutilização de uma linha em cache,
MemoryError opcional, ResourceLimitError propagado, conflito reserva
cache e ausência de tape coexistente com replay integral. F9 MP18
deve repetir comparação independente CPython/Node e ampliar a prova
científica e a matriz prospectiva; este documento não é seu parecer.

Smoke produtor Node/Pyodide (V1 anterior à correção F9 abaixo): MP15 wheel e NumPy/SciPy congelados,
somente quatro módulos produtores substituídos em FS virtual
efêmera, API privada direta (simulate_fp32 **CPU**, não GPU/Worker).
OFF15,620 s / ON6,345 s, observação local única (~2,46×),
resultado determinístico, trace e contadores lógicos iguais.
Trace c2ce715e5d5c09f4a34b70bcbd9ee2ea0863fc7809f37d4f207ff5c746d4ccda.
103 blocos, 5.472 tentativas/lanes fita, 3.435 válidas pré-computadas,
2.541 consumos únicos, 894 descartadas, 2.037 inválidas, 0 recusadas,
1.275 escalares, máximo63, pico modelado8.384.000, ativo0.
Nenhum ganho físico ou desempenho qualificado. F9 deve cumprir o limiar
prospectivo >1,5× com 5 pares alternados após paridade antes de MP19.

## Evidência dos dez itens do Apêndice E (produtor; não é aceite F9)

1. Seam local testado; contratos F1/F7/F8 não alterados, integração
   dependente MP18/19/20.
2. Telemetria nova privada e erro/fallback/cancelamento preservados.
3. Testes escalares/boundary/ordem/memória e negativos escritos e executados.
4. Produtor compara referência OFF e oráculo escalar existente; F9
   independente obrigatório no MP18.
5. Somente caminhos permitidos, nenhum fixture ouro/tolerância alterada.
6. CPython e Node/Pyodide smoke do domínio anunciado; gate independente
   e release wheel construído do candidato ainda pendentes.
7. Sem schema/DTO/ABI público alterado.
8. Evidência de testes, pins e smoke abaixo; sem recibo bruto de usuário.
9. Opção experimental privada e OFF; sem mudança visual, de release ou Auto.
10. Limitações explícitas: somente 6D pinado, cache composto não admitido,
    memória modelada, nenhuma prova de GPU/Worker físico; MP18/19/20/21 pendentes.

**Gate literal final (fonte congelada):** `python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_mp_descent_replay.py tests/unit/f6/test_webgpu_mp_science.py tests/unit/f6/test_webgpu_mp_initial_hold_cache.py tests/unit/f1/test_webgpu_mp_contract.py tests/unit/f1/test_webgpu_mp_initial_hold_reservation.py`

- Governança: 384 aceites, 421 pacotes, 33 corretivos.
- Format: 1982 blocos legados em 141 arquivos; 402 arquivos passam
  Ruff format estrito; Ruff check dos cinco arquivos novos/alterados: passa.
- Testes: **110 passed in 58.42s** (nenhum skip declarado).
- `git diff --check`: passa, sem alterações fora do escopo permitido.

SHA-256 dos arquivos científicos e testes entregues:

- actor_loss_train.py: 6417c32e8e35553b46c53ff66289d83acf2575502b22c34a0ea103ad002a437a
- reverse_gpi_tape.py: ed526a96d45a1db4b7e377d470c621d5ffbbaf47e26b2827ae3d531acfbb266f
- webgpu_mp_stage.py: 31c299f03eeca8101b74bcdf60823957a7bb1667d98dad0b68aaea03ea99c51e
- webgpu_mp_descent_replay.py: 14c5d62824c7e4d4ee40ceea7b66f04c44e4f54ff6ad2e501b9066221c48c605
- test_webgpu_mp_descent_replay.py: 380e7e0a70ea1604b066ac7ff94c67030ba20194d2aa0efc3859894bd3d7c46b

**Revisão V2:** F9 reproduziu mutação de uma linha na última consulta
de cancelamento sem solicitar cancelamento. Corrigido o ordenamento da
última consulta para verificar a identidade depois dela, imediatamente
antes de devolver a cópia do resultado. A regressão nova reproduz esse
caso; a execução literal acima corresponde a V2. Nenhuma outra mudança
científica ou de escopo.


## Parecer F9 independente — V2, MP17 (26/12/2026)

**Veredito F9: accepted**, exclusivamente para o avaliador privado CPython MP17 com opt-in explícito e padrão OFF. Não equivale ao gate MP18, à qualificação científica MP04 com chegada, Worker/GPU, velocidade física, MP05, seleção pública ou Automático. Não habilita nenhuma opção por padrão e não altera os registros históricos, EPI/MEPI, Rust MAX ou stable.

Commit SHA auditado: `8fa6a1db6a5868b695b6490382b61032fb3f6e41`, tree `28913eab9ebb4b9cdecdff0afcdff764b1104635`, parent informado `63d966bf66da908d675faf00a2c18fb22206bd45`. Em leitura independente da API GitHub, o diff remoto contém exatamente os seis caminhos e os seis Git blobs confirmados correspondem aos pins do V2 (handoff produtor a4b8a603861e3cff4a011336f3ba4085e966635e). Revisor independente: F9. Data (UTC): 2026-12-26. Base original verificada: 2b329d4a891de2b48c441c0966cabe53c1bab28c/tree e1dcde335823cf8ca93f3d4b31190567f286d9a2. A F9 auditou os seis caminhos do produtor e os hashes de cinco arquivos de código/testes seguintes, sem alterar seu conteúdo:

- actor_loss_train.py — Git blob a8d5c7a12eda36300dc1d94e79426a2eafcba07d; SHA-256 6417c32e8e35553b46c53ff66289d83acf2575502b22c34a0ea103ad002a437a.
- reverse_gpi_tape.py — Git blob 683b12039b49b66de37806f744a584557b192633; SHA-256 ed526a96d45a1db4b7e377d470c621d5ffbbaf47e26b2827ae3d531acfbb266f.
- webgpu_mp_stage.py — Git blob d52b3b5f48e9c164299b422a4a69f7d58301b595; SHA-256 31c299f03eeca8101b74bcdf60823957a7bb1667d98dad0b68aaea03ea99c51e.
- webgpu_mp_descent_replay.py — Git blob e7bc48ca0e1fcd05ea866dc4bd769f8ad9d502b0; SHA-256 14c5d62824c7e4d4ee40ceea7b66f04c44e4f54ff6ad2e501b9066221c48c605.
- test_webgpu_mp_descent_replay.py — Git blob af4b762c36093e8ca1f682d293f069910f81e664; SHA-256 380e7e0a70ea1604b066ac7ff94c67030ba20194d2aa0efc3859894bd3d7c46b.

Literal executado independentemente sobre V2, Python 3.12/NumPy 2.3.5/SciPy 1.17.0/pytest 9.2.0/Ruff 0.11.13, OpenBLAS_NUM_THREADS=1, caches e bytecode desativados apenas para execução de leitura isolada: `python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_mp_descent_replay.py tests/unit/f6/test_webgpu_mp_science.py tests/unit/f6/test_webgpu_mp_initial_hold_cache.py tests/unit/f1/test_webgpu_mp_contract.py tests/unit/f1/test_webgpu_mp_initial_hold_reservation.py`. **110 passed in 58.75s**, sem skips/falhas; governança 384/421 (pré-aceite), 33 corretivos; formato 402 arquivos estritos, 1.982 blocos legados em 141 arquivos. Preservadas as versões originais dos quatro conjuntos históricos de testes. `git diff --check` aprovado.

O V1 havia passado 109/109 em 58,22s no gate F9, porém a F9 reproduziu a falha adicional de identidade: cache quente, callback sintético modifica a linha na segunda consulta de cancelamento e retorna falso, resultando em valor obsoleto deliberado entregue antes de fechar. V1 reprovado nesse aspecto; não se apaga o resultado. V2 apenas reordena a checagem final antes da última verificação da identidade e inclui um teste de regressão. A repetição independente da mesma mutação resultou em duas chamadas, mutação efetiva, **nenhum valor de cache retornado, encerramento confirmado, bytes ativos modelados=0**. A operação escalar original continua responsável pela recusa, sem alteração da checagem original fora do helper.

## Checklist Apêndice E — 10/10, escopo MP17

| Item | Evidência |
| --- | --- |
| 1 | Seam privado declarado, parâmetro local explícito OFF e recusa da composição simultânea com cache inicial; F1/F7/F8/DTO não alterados. |
| 2 | Identidade exata restrita a VANT 6D/2u, grafo/tape/box/critic e função escalar confiável testemunhada por weakref, somente descida. Nenhuma mutação global. Falha de elegibilidade não autoriza valor aproximado. |
| 3 | Testes de igualdade, guarda adversária, caixa/terminal, stale/malformed/dtype, perfil diferente, cap/refusa, cancelamento e recursos foram executados; correção V2 confere identidade depois de callback. |
| 4 | Oráculo escalar existente e OFF são preservados. Comparadores de novos resultados bit a bit no produtor são independentes da fórmula batelada, inclusive resultados válidos descartados no bloco focado; gate científico integral F9 MP18 permanece obrigatório. |
| 5 | Preservadas todas as fixtures/tolerâncias históricas; apenas seis caminhos do produtor autorizados. DTO sintético do novo teste, normalizado, é byte-idêntico ao DTO VANT móvel congelado: SHA typed d95ac2678e5359bb781858d936e68306c59a43f0da030c634adf311171769b5d. |
| 6 | Literal do produtor rerodado pela F9 em dependências fixadas; o smoke Node relatado pelo produtor e os resultados temporários anteriores não são o gate MP18 nem prova do Worker. Não inferir velocidade física ou extrapolar a 12D/20D. |
| 7 | Não há alteração de contrato/ABI pública. Ordem de slots e linhas, strict <, incumbente, recheck, motivos e replay integral continuam originais. A condição near_tie continua gatilho de replay FP64, cujo valor pode vir de lote exato elegível; não é relaxamento do limiar. Guardas físicas conservadoras recusam fronteiras e casos não elegíveis. |
| 8 | Modelo de trabalho e memória explícito: para o DTO, tape 8.384.000 B, K<=64, 21 linhas/até63 lanes, reserva conservadora K*64.000 B tape + K*64.000 B resultados/transientes +64.000 B escalar +128.000 B fixos; coexistência não autorizada com replay integral, um bloco retido, cópias destacadas, limpeza em retorno/erro/cancel. Não altera transporte 54.588.288 B, não força cache/reserva. Contadores de trabalho efetivo novos separam tentativas, pré-computadas, consumidas, descarte, escalar e recusa; contadores lógicos preservados. Modelo de bytes não é RSS/PSS/WASM físico, futura prova de composição F1 MP19 obrigatória. |
| 9 | Interface, exportação pública, seleção automática, EPI/MEPI/Rust MAX e stable intocados. Nenhum dado ou recibo privado de usuário foi incluído. |
| 10 | Limites e handoff explícitos: somente 6D pinado e modo privado; MP18 PENDING com corpus independente, Node/Pyodide real, adversários, memória/cancelamento e comparação integral/pares prospectivos. MP19–MP21 permanecem pendentes; não inferir qualificação científica, desempenho físico, universalidade ou Auto. Sem autorização a novo teste de usuário neste aceite. |

A autorização de orçamento se aplica somente à frente WebGPU; o Maestro registra exatamente uma tarefa aceita no momento da integração e confere a revisão/caminhos/pins e CAS. Este parecer não é um commit nem uma promoção de release.
