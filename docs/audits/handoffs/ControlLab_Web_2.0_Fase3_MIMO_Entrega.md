# Fase 3 da 2.0: entrega candidata para revisão F9

**Destino:** `main` (prévia), nunca `stable`. [PR #5](https://github.com/kozttah/ControlLab_Web/pull/5). Este registro é da entrega para revisão, **não é parecer de aceite**. O SHA da revisão deve constar do parecer independente; alteração da árvore científica após revisão exige nova conferência.

## Primeira revisão: não integrar

A F9 emitiu `rejected_with_evidence` para `c583fd5c33b49931467e6c96314b900285ed4ab4`, apesar do [CI A–G verde](https://github.com/kozttah/ControlLab_Web/actions/runs/49070383476). Com \\(r=5\\), \\(z=2^{-20}\\) e \\(K(s)=4zr/(s^2+2zs+r^2)\\), a incerteza aditiva \\(\\Delta(s)=0{,}5(5-s)/(5+s)\\) fecha o laço com polo em \\(j5\\), embora \\(\\lVert\\Delta\\rVert_\\infty=0{,}5\\). Realizações similares binárias do mesmo K levaram a cotas falsamente inferiores a 1 em CPython e Pyodide e também na opção diagonal. A segunda auditoria detectou outros dois falsos certificados com a BRL aplicada apenas à realização arredondada: um laço direto perto de singularidade e um cancelamento de quase 16 ordens de grandeza ocultando um polo já instável sem incerteza. A revisão nova verifica BRL estrito por armazenamento e margem explícita, incluindo o erro na montagem da malha e no solve algébrico. A ausência de autovalores imaginários não é usada para aceite. O testemunho, independente da implementação, está congelado nos testes de CPython e navegador, com várias similaridades.

## Handoffs por WorkPackage

| WP | Frente / requisitos | Contrato, entradas e hipóteses | Aceite, fixture ou risco |
| --- | --- | --- | --- |
| WP-V2-P03-01-F3-LFT | F3 · R-08 | Planta e controlador contínuos, até quatro canais, realimentação negativa, três portas LFT, peso escalar; estabilidade interna precede a norma. | Oráculos físico-algébricos dos mapas, dimensões não quadradas, modo instável oculto, ressonância e similaridade F9. Falha numérica não prova instabilidade. |
| WP-V2-P03-02-F3-SYNTH | F3 · R-08 | Planta generalizada para \\([d;w]\\to[q;z/g]\\); geração DGKF, BRL na malha reconstruída. | Oráculos de plantas perturbadas e regressão nominal DGKF. Não devolve controlador sem verificar a meta. Busca não prova inviabilidade. |
| WP-V2-P03-03-F3-DK | F3 · R-08 | Porta quadrada, 2–4 blocos independentes; D constante comuta com Δ, grade só seleciona escala. | Raio diagonal conhecido e falso certificado diagonal da F9. Cota superior invariante à amostragem final, não μ exato; D–K experimental, sem ótimo global. |
| WP-V2-P03-04-F1-RPC | F1 · envelope Result | [Operações MIMO v1](../../../contracts/operations/mimo.uncertainty.v1.md), RPC 1.0 sem quebra; fonte/versão não ambíguas, DTO canônico. | Teste JSON Schema do envelope, erro tipado da versão errada, resultado inconclusivo e motivos, proveniência e round-trip do K. |
| WP-V2-P03-05-F7-WORKER | F7 · R-16 | Identidades/revisões por projeto, progresso por fase, sem percentual falso; cancelamento com recuperação do Worker, sem reusar certificado. | Teste F7 de referências pinadas, revisões ausentes, projetos isolados e incompatibilidades. E2E sem memória compartilhada verifica cancelamento e próxima execução. |
| WP-V2-P03-06-F8-DIAGRAM | F8 · R-08/R-17 | Fluxo nominal preservado; SVG e explicação seguem a posição da incerteza; teclado, foco, tela estreita, diagnósticos e registro explícito. | Navegador a 390/1180 px: topologias, pesos, análise, síntese, teclado, exportação e reimportação do .ctrlab em armazenamento limpo e novo cálculo. |
| WP-V2-P03-07-F9-CLOSE | F9 · Apêndice E | Oráculos/contrato/gates, matriz de navegadores e lançamento só no canal 2.0. | Anexar parecer de cada pacote, CI do SHA aprovado, Wiki sincronizada, hash/commit do Pages e verificação pública. Fechamento depende da evidência real de deploy. |

A cadeia de dependências e os comandos de aceite são os declarados em [PROJECT_STATE.json](../../../PROJECT_STATE.json). As fontes da entrega são módulos F1/F3/F7/F8, contrato e testes F9; não houve relaxamento de tolerância ou substituição de valores ouro. Artefatos de navegador são gerados por CI e o ensaio independente de regressão deriva de uma expressão fechada, não da função testada.

## Apêndice E: evidências para a F9 conferir

| Item | Local de conferência |
| --- | --- |
| 1. | Contrato MIMO v1 e teste RPC; versão, status e fontes chegam ao Worker/UI; aceite de contrato cabe à F9. |
| 2. | Result e diagnósticos distinguem cota não suficiente, falha numérica e nominal não certificado. Nenhum dos três é um contraexemplo. |
| 3. | Oráculos de LFT fechados, exemplo 2×2 de raio conhecido e testemunho analítico F9; o testemunho antecede a correção. |
| 4. | Realização independente por equações físicas, incerteza estável explícita e ensaio em CPython/Pyodide. |
| 5. | Escopo declarado por pacote; workflow e contrato no pacote F9. Os testes novos não recalibram tolerâncias antigas. |
| 6. | Oráculos e jornada pelo Worker real, inclusive o testemunho de falso certificado em Wasm. |
| 7. | Sem migração do envelope RPC ou .ctrlab. Perfil 1 adicionado; outros perfis explícitos são recusados e certificado não é persistido. |
| 8. | Fixture autocontida nos testes; resultados de CI e do build ficam no PR. Oráculos contra números calculados são separados dos screenshots e do exemplo didático. |
| 9. | UI chama D–K constante de busca experimental e separa o certificado numérico da heurística. |
| 10. | Limites e instruções de recálculo no [manual](../../manual/Suplemento_Robustez_MIMO_2.0.md); ocorrência de falso certificado registrada neste handoff e no PR, com ensaio de regressão. Wiki e prévia são verificações de fechamento, não afirmações deste documento. |
