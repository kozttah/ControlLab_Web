# MAX06A — reutilização de metadados LQR no GPI convencional com GN

**Disposição de autoria: blocked_by_gate** (proposta para revisão independente, não é mutação de estado).

**Escopo:** dois contornos por ponto LQR (zero e quadrático), GPI convencional + GN, Rust/WASM explicitamente solicitado, contra o Rust MAX04 anterior. O candidato não implementa a proposta GN completa: jacobiano, damping/solve, busca e decisão permanecem host. Caixa, GN desligado, VI, GPI direta e regras de Automático não fazem parte desta aceleração. O piloto privado MAX06/07 não entra no presente quociente.

| Build | Fonte medida | Árvore | SHA-256 manifesto |
|---|---|---|---|
| A | `772d565a89b91e2937e9ac4e0a292b5c5bd5b9b3` | `a2a29ff9735496f6ed8fd72f5071d2f35a5d19c8` | `5925cfaaa7cd2b3bb981785777613c7cdaa9841c1f3d4138155cc0b6938c404d` |
| B | `789146374db94830cd57de99a5cf042f1ee41960` | `30c1191b653904941227f930ff76d24b22c299c4` | `86f9165a3f41cbc7383527a8aef6dadc3b1e04179fa052c8a195eda019d254e3` |

A base de governança `a879a911eb9d2f705c8f6fed6a12aacb1e9ad4d4` está quatro commits à frente de A, sem divergência. Os oito caminhos diferentes entre esses SHAs foram governança/documentos e dois testes de evidência MAX05, sem produto nem scripts de build. O build A mantém SHA de produto original e manifesto próprio; B é fonte minimal F6, sem incorporação do protótipo/Worker privado. Build B validou 48 ativos e o wheel público, com os mesmos Wasm e bundles principais de A.

## Método

Mesmos DTOs pontuais GN-on e sementes do MAX01, custos/contornos analisados **dentro** de cada perfil. O app de cada origem real chamou `optimal_control.meshless_train` e depois `optimal_control.meshless_diagnose` com os pesos obtidos. Cada processo quente contém dois Workers independentes, um por build, nunca dois modelos na mesma RPC. Cinco pares quentes AB/BA/AB/BA/AB após aquecimento, sem outras cargas de teste concorrentes coordenadas. A razão é **A Rust/B Rust** no tempo da RPC, delimitado com relógio monotônico JS antes da auditoria de bits e já incluindo diagnóstico obrigatório. Replay explícito é registrado à parte e sua combinação consta nos brutos. Python e Auto são testemunhas não temporizadas para decisão, não braços da razão incremental.

Frio abre processo Chromium novo para cada braço, separa inicialização, RPCs e total observado (este último inclui coleta de evidência). RSS/PSS registra a árvore de um Chromium diferente por braço em sondagem separada, sem entrar no cronômetro. Uma amostra fria e uma sondagem de memória por braço são descritivas, não promessa de desempenho em outros ambientes. As identidades pseudonimizadas de processo mostram que nenhuma delas reutilizou o Chromium quente.

Paridade A/B: comparar projeção IEEE-754 binary64 de pesos, histórico, validação, alvo LQR, diagnóstico e falhas de transição **dentro do navegador, antes da serialização Playwright**, com estado/status/ações no diagnóstico. Sentinelas `+0` e `−0` provam que o codificador e o teste distinguem sinais; sua presença não implica ocorrência de zeros negativos nos campos observados dos DTOs. A prova da chave de cache e do valor harmônico com sinais diferentes é adicional, no oráculo CPython F6; o Worker não certifica zeros perdidos em uma eventual etapa anterior à sua resposta. Python é referência separada nas tolerâncias já fixadas (`atol=1e−8`, `rtol=1e−7`), não igualdade bitwise entre motores.

A mesma etapa `gpi` precisa provar avanço físico, MLP forward/VJP e trabalho LQR com contadores positivos, além de batching de stencils/candidatos GN **em ambos** os builds. O reúso reduz linhas e lotes terminais, sem modificar avaliações não terminais selecionadas; os contadores `gn_terminal_metadata_*` são bookkeeping neutro. Diagnóstico automático inline permanece host e replay explícito observa sua própria propagação. Byte de ponte não exposto = ND; não converter hits em tempo CPU de RK4 ou em trabalho Rust adicional.

A validação deste pacote distingue regressão funcional, condição de paridade e ganho A/B: exigir cinco razões A/B acima de 1 e mediana−1 > IQR, em ambos os contornos, e inspecionar frio/RSS; não é o piso de futura qualificação Auto, nem a meta COV15.

A árvore de B também é verificável pelo objeto público
[`fca13645c9e0632eaa9c859f860761413eae9e50`](https://github.com/kozttah/ControlLab_Web/commit/fca13645c9e0632eaa9c859f860761413eae9e50).
É um alias de mesma árvore para reprodução, não uma alteração de main.
O corpus preserva o SHA original efetivamente medido (`7891463`).
O CLI aceita o alias para nova reprodução, mas não relabela os dados publicados.

## Resultados observados

Chromium 158.0.8127.0, Linux-6.18.64-x86_64-with-glibc2.41, AMD EPYC 9V74 80-Core Processor, 9 CPUs, viewport 1100×800. **10/10 pares quentes**, 4 frios e 4 sondagens separadas passaram o critério funcional. Os tempos abaixo são segundos, memória em MiB.

| Contorno | A/B em ordem AB / BA / AB / BA / AB | Mediana [IQR] | Q1 | Mínimo | Mediana com replay |
|---|---|---:|---:|---:|---:|
| zero | 1.463330 / 1.746486 / 1.951829 / 1.529217 / 1.650804 | 1.650804 [0.217269] | 1.529217 | 1.463330 | 1.531956 |
| quadratic | 1.662874 / 1.678138 / 1.705041 / 1.677439 / 1.676488 | 1.677439 [0.001650] | 1.676488 | 1.662874 | 1.558564 |

| Contorno | Treino A→B | Replay A→B | Frio total A→B | RSS A→B | PSS A→B |
|---|---:|---:|---:|---:|---:|
| zero | 1.060 → 0.641 | 0.146 → 0.145 | 8.923 → 7.523 | 873.06 → 851.75 | 660.96 → 640.92 |
| quadratic | 1.133 → 0.668 | 0.147 → 0.144 | 8.301 → 7.996 | 854.11 → 859.46 | 642.78 → 646.71 |

| Contorno | Terminal lotes A→B | Terminal linhas A→B | Rechecks A/B | RK4 GN linhas A/B | Hits B | Bytes A/B |
|---|---:|---:|---:|---:|---:|---:|
| zero | 2492 → 874 | 5359 → 3741 | 104/104 | 923/923 | 2130 | ND/ND |
| quadratic | 2450 → 848 | 5297 → 3695 | 60/60 | 860/860 | 2126 | ND/ND |

O terminal zero é mais disperso; seu menor par ficou abaixo de 1,5×,
mas ainda acima de 1× e com margem sobre esse piso maior que o IQR.
Ambos os perfis passam o critério incremental quente deste WP. Em frio,
o total observado foi menor em B; o trecho só de inicialização quadrática
foi maior em cerca de 0,24 s em uma amostra. RSS/PSS caíram no zero e,
no quadrático, B mostrou cerca de +5,35/+3,93 MiB (menos de 1%) numa
única sondagem. Não se pode concluir regressão sistemática nem ausência
de regressão de memória a partir desse recorte; o limite determinístico do
reúso e o desligamento sob orçamento apertado devem ser verificados na F6
separadamente. O estimador RPC publicado foi igual nos dois braços;
isso não substitui o pico de processo. Nenhum zero negativo foi observado
nos campos finais desses dois ensaios; a mutação deliberada do sinal no
corpus e o oráculo CPython são verificações complementares.

O resultado não é ganho emparelhado sobre Python, não estabelece ganho
móvel/Firefox ou qualidade global de controle, e não promove Auto ou
aprova o MAX06 completo.

## Sondagens adicionais pré-declaradas (frias e RSS/PSS)

Oito pares AB/BA equilibrados por contorno para frio e, em novos processos totalmente distintos, oito para memória à cadência de 25 ms. As primeiras observações permanecem íntegras. Nenhum ensaio quente foi refeito. Diferença B−A, sem arredondar na decisão; não aumento exige mediana ≤0 e sétimo menor ≤0 (limite unilateral não paramétrico individual de 96,484%); segundo menor >0 indica aumento demonstrado; senão inconclusivo. Não se declara confiança conjunta para as oito decisões.

| Contorno | Medida | Mediana B−A | Limite inf. (2º) | Limite sup. (7º) | Não positivos | Diagnóstico |
|---|---|---:|---:|---:|---:|---|
| zero | Inicialização fria (s) | +0.09288 | -0.03857 | +0.22687 | 3/8 | inconclusivo |
| zero | Total frio e auditoria (s) | -0.48763 | -0.63457 | -0.24184 | 7/8 | não aumento demonstrado |
| zero | Pico RSS (MiB) | +8.52539 | -11.26172 | +18.27344 | 3/8 | inconclusivo |
| zero | Pico PSS (MiB) | +8.84717 | -15.20312 | +17.57129 | 2/8 | inconclusivo |
| quadratic | Inicialização fria (s) | +0.06086 | -0.05887 | +0.18713 | 3/8 | inconclusivo |
| quadratic | Total frio e auditoria (s) | -0.39065 | -0.53614 | -0.25310 | 8/8 | não aumento demonstrado |
| quadratic | Pico RSS (MiB) | -3.99805 | -16.60156 | +15.76172 | 6/8 | inconclusivo |
| quadratic | Pico PSS (MiB) | -3.08252 | -16.91211 | +14.56250 | 6/8 | inconclusivo |

**Disposição da autoria:** o critério integral de recurso/frio não está estabelecido. O seletor dedicado reprova nas métricas acima; a paridade funcional e o ganho quente não são apagados, mas a evidência não autoriza integração.

O ZIP inclui 32 registros adicionais, a análise e outro índice SHA-256 no prefixo resource/. Para reprodução usar o mesmo CLI com --resource-supplement --primary-raw <brutos-quentes-originais> em pasta vazia. Não alterar pares, ordem ou regra após conhecer os resultados.

### Magnitudes absolutas no suplemento, por braço

Medianas marginais apenas para contexto; a decisão usa diferenças pareadas da tabela anterior.

| Contorno | Braço | Boot (s) | Total frio (s) | RSS pré/pico (MiB) | PSS pré/pico (MiB) |
|---|---|---:|---:|---:|---:|
| zero | A | 5.7124 | 7.9080 | 808.324/853.100 | 599.406/642.722 |
| zero | B | 5.7350 | 7.4142 | 807.645/862.795 | 599.326/652.176 |
| quadratic | A | 5.6056 | 7.7841 | 809.865/864.143 | 600.421/653.422 |
| quadratic | B | 5.6569 | 7.3555 | 808.322/859.809 | 598.684/649.764 |

A inicialização e o pico de árvore Chromium têm dispersão; cache do navegador, carregamento do wheel e alocação/GC são hipóteses para investigar, não causas identificadas. O experimento não isolou quanto cada uma contribui. A reserva de metadados é limitada no código, mas isso não prova igualdade de pico de processo.


### Publicabilidade da evidência

Somente este relatório e o ZIP sanitizado podem compor um arquivamento de evidência com o WP ainda PENDING, após autorização e parecer sobre o escopo documental. Não incluir o candidato F6, os testes que reprovam o gate, o produtor em desenvolvimento, a decisão de estado ou qualquer alteração de Auto no mesmo patch documental. A receita abaixo pressupõe o produtor candidato preparado separadamente; não promete que esse código já exista na main.

## Reprodução e integridade

[Corpus oficial](evidence/FASE_13_MAX06A.zip), SHA-256 `3b9077541ef52e23a2f0a6bf361f5d9bec6d45f28adfa07464abefea04301cdc` (1969399 bytes). Identificadores de RPC/tarefa/lease são aliases por registro. Hashes de payload e resultados científicos não foram alterados. Produtor medido `9d4f9e356facb339799f0844e0bc3c74590476ae27d44a15680d3aa681a14abe`; o código de entrega acrescenta alias Git (mesma árvore), validação offline mais estrita e um modo de coleta suplementar sem repetir o quente. O fluxo e o relógio do quente não mudaram.


No checkout de auditoria com o produtor, prepare os builds em árvores separadas no SHA A e em B (SHA original ou alias). Verifique os manifestos do quadro e todos os ativos. Depois do smoke funcional (`--functional-smoke` em diretório separado), execute em janela exclusiva:

```sh
PYTHONPATH=. CONTROLLAB_CHROMIUM=<chromium> \
  python tests/performance/rust_max_gpi_lqr_metadata.py \
  --baseline-root <checkout-a> \
  --candidate-root <checkout-b> --candidate <sha-b-ou-alias> \
  --candidate-manifest 86f9165a3f41cbc7383527a8aef6dadc3b1e04179fa052c8a195eda019d254e3 \
  --output <diretorio-vazio>
```

A revisão independente F9 executa o gate do pacote (incluindo recusas
Worker reais separadas), a validação do corpus com mutantes e a testemunha
de novo trim/cancelamento tardio. Este relatório de autoria não substitui
esse parecer.
