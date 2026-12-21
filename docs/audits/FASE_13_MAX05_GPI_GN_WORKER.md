# Fase 13 MAX05 — Gauss–Newton do GPI convencional: propagação em lotes

## O que foi comparado

A é `cfc7bfd02b2c015460fe23d9feeb6c52e3ad08b2` (MAX03,
Gauss–Newton escalar na rota GPI) e B é `772d565a89b91e2937e9ac4e0a292b5c5bd5b9b3`
(MAX04). O aceite independente de MAX04 consta em
`59450541dff7e66c4e63488f2fb7e02e38479e83`. O harness confere a revisão
de cada checkout, a relação de ancestralidade e o `assessed_commit` do
WorkPackage, além do SHA-256 do manifesto e de cada ativo. Os dois builds
têm 48 assets; binário Rust/WASM idêntico
(`e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`),
rota de ativação Python distinta. Manifestos A
`04010fbf28ae8de6ca4cfaf132fe69e1c535d238d870008a4c132c289084c438`
e B `5925cfaaa7cd2b3bb981785777613c7cdaa9841c1f3d4138155cc0b6938c404d`.

A chamada pública `optimal_control.meshless_train` serve um Worker
real por contexto, sem callbacks injetados. Os dez DTOs e sementes são
os do MAX01: GPI convencional 6×2/12×4/20×4 caixa e alvo por ponto
LQR com terminal zero ou quadrático, cada qual com GN ligado/desligado.
Os dois perfis pontuais também diferem no custo; não isolam o efeito
do termo terminal entre si. O perfil curto verifica caminho e paridade
de política/treino; não mede qualidade de controle global.

Cada perfil teve aquecimento separado em cada braço, cinco blocos
alternados A-Rust/B-Rust/B-Python/A-Python e ordem inversa. O
cronômetro de treino começa antes do RPC público e termina ao voltar
o resultado, já com diagnóstico automático obrigatório. O diagnóstico
explícito posterior usa os mesmos pesos, é registrado separadamente e
não infla o tempo de treino. Frio mede uma única inicialização de
Chromium + app + Worker e as duas chamadas por braço, em processos
distintos; não entra nos fatores quentes. A sondagem de RSS/PSS em
`/proc` registra o maior pico **observado** da árvore do Chromium
incluindo inicialização já concluída, por braço, em outra execução;
não é memória só do kernel ou prova de viabilidade móvel. Warmup,
pares, cold, sondagem, negativos e controles módulo ausente/Auto
constam nos registros. IQR é Q3−Q1 com quartis inclusivos, das
**razões pareadas**, não razão dos tempos medianos.

## Escopo computacional e critérios

A trilha `gpi` conta `python_gn_rk4_rows` no A com GN. No B com
GN, `gn_batched_rk4_rows` e `gn_batched_rk4_batches` são
subconjuntos dos totais `rust_rk4_rows` e `rust_rk4_batches`,
não se somam a eles. Os pares registram stencils, candidatos, rechecagens,
contadores e bytes de ponte por etapa. A decisão GN, jacobiano,
amortecimento, solve, busca linear e aceite ainda pertencem ao host:
só as propagações RK4 das sondas/candidatos são agrupadas no Rust.
`bridge_measured_us` não é cronômetro isolado do RK4 nem da cópia.
Nos casos por ponto, GPI usa domínio e terminal nativos, mas o
diagnóstico automático continua Python; a chamada explícita confirma
o caminho próprio de diagnóstico híbrido. Os testes usam as tolerâncias
MAX01/COV15 (atol 1e−8, rtol 1e−7) em história, redes e trajetórias,
status e ramos sem tolerância. Nenhum número é generalizado para
outro motor/navegador/dispositivo. A fase não promove Auto.

Para sugerir futura qualificação pelo ensaio quente, só considerar
mediana contra Python **estritamente >1,5×**, todos os cinco pares acima
de 1,5× e margem sobre 1,5× maior que o IQR; verificar também frio,
memória e evidência operacional do perfil. 3× é meta de engenharia,
10× excelência, não condição de autorização. Controle GN desligado
mede o ruído/diferença residual entre builds sem a rota nova, não o ganho
da mudança. O histórico MAX01 não entra no quociente MAX05.

## Resultado observado

Navegador Chromium 158.0.8127.0, Linux-6.18.64-x86_64-with-glibc2.41, AMD EPYC 9V74 80-Core Processor,
9 CPUs lógicas, viewport 1100×800.

50/50 blocos pareados válidos, 40/40 perfis frios por braço, 40/40 sondagens de memória independentes, 20/20 controles Auto.

| Perfil | A Rust/B Rust [IQR] | B Python/B Rust [IQR] | A Python/B Python [IQR] | Mín. Py/B |
|---|---:|---:|---:|---:|
| `box-6d-gn-0` | 0.9002 [0.1304] | 1.6417 [0.1633] | 0.9303 [0.1068] | 1.3177 |
| `box-6d-gn-1` | 1.4099 [0.2078] | 1.7937 [0.2612] | 1.0088 [0.0475] | 1.2572 |
| `box-12d-gn-0` | 1.0190 [0.1366] | 3.6998 [0.4953] | 1.0181 [0.0554] | 2.9967 |
| `box-12d-gn-1` | 3.6099 [0.3770] | 4.5080 [0.2857] | 1.0053 [0.0235] | 4.2523 |
| `box-20d-gn-0` | 0.9847 [0.0509] | 3.8113 [0.2630] | 0.9916 [0.0384] | 3.5725 |
| `box-20d-gn-1` | 4.3185 [0.6256] | 5.2005 [0.3963] | 1.0025 [0.0172] | 4.8074 |
| `point-zero-gn-0` | 1.0174 [0.0842] | 0.9578 [0.0875] | 0.9388 [0.1239] | 0.8384 |
| `point-zero-gn-1` | 1.3839 [0.0750] | 0.7506 [0.0901] | 1.0951 [0.2632] | 0.6988 |
| `point-quadratic-gn-0` | 1.0785 [0.0244] | 0.9222 [0.1345] | 0.9790 [0.0435] | 0.8811 |
| `point-quadratic-gn-1` | 1.3400 [0.0777] | 0.8533 [0.0560] | 0.9975 [0.0371] | 0.7837 |

Tempo em segundos, picos observados em MiB. Frio inclui as duas chamadas; medianas de treino e do replay abaixo são separadas. Cada célula lista A Rust / B Rust / B Python. O controle A Python também consta no corpus.

| Perfil | Treino quente | Replay explícito | Total frio | RSS | PSS |
|---|---:|---:|---:|---:|---:|
| `box-6d-gn-0` | 0.226/0.231/0.398 | 0.047/0.058/0.051 | 6.708/6.649/6.601 | 826.4/819.3/822.9 | 616.8/609.6/612.7 |
| `box-6d-gn-1` | 0.535/0.385/0.693 | 0.050/0.051/0.054 | 7.162/7.141/7.174 | 821.3/823.4/825.2 | 607.1/612.1/613.2 |
| `box-12d-gn-0` | 0.251/0.247/0.882 | 0.066/0.086/0.093 | 6.663/6.622/7.736 | 819.4/829.9/822.2 | 608.9/620.1/610.6 |
| `box-12d-gn-1` | 2.141/0.593/2.641 | 0.071/0.076/0.108 | 8.711/7.157/9.126 | 828.2/820.5/821.5 | 615.9/608.2/609.6 |
| `box-20d-gn-0` | 0.317/0.330/1.235 | 0.079/0.080/0.125 | 6.992/6.912/7.956 | 825.0/818.1/826.8 | 614.0/608.9/615.9 |
| `box-20d-gn-1` | 3.169/0.759/3.864 | 0.097/0.083/0.125 | 9.934/7.560/10.718 | 827.2/825.6/818.4 | 615.4/612.9/607.5 |
| `point-zero-gn-0` | 0.511/0.487/0.462 | 0.154/0.157/0.151 | 7.546/7.337/7.062 | 850.6/869.2/846.6 | 641.9/658.0/637.3 |
| `point-zero-gn-1` | 1.722/1.207/0.965 | 0.168/0.170/0.162 | 8.461/8.076/7.593 | 870.5/849.1/853.5 | 658.8/640.0/643.1 |
| `point-quadratic-gn-0` | 0.560/0.530/0.503 | 0.164/0.157/0.157 | 7.551/7.271/7.478 | 853.6/857.3/849.5 | 644.4/645.4/640.3 |
| `point-quadratic-gn-1` | 1.520/1.163/0.971 | 0.161/0.173/0.155 | 8.550/7.916/7.751 | 875.6/854.4/851.2 | 663.4/643.8/640.8 |

### Trabalho do Gauss–Newton e bytes de ponte no treino

Contadores da primeira repetição quente. As linhas GN desligado não têm trabalho GN em nenhuma rota. ND indica contador de bytes não exposto na rota pontual, não custo zero.

| Perfil GN ligado | GN escalar A | Stencil/candidatos B | RK4 B linhas/lotes | Rechecagens B | Bytes A/B |
|---|---:|---:|---:|---:|---:|
| `box-6d-gn-1` | 704 | 568/136 | 704/73 | 25 | 270600/374728 |
| `box-12d-gn-1` | 2428 | 2112/316 | 2428/141 | 78 | 557928/1194792 |
| `box-20d-gn-1` | 2485 | 2136/349 | 2485/144 | 98 | 827240/1833880 |
| `point-zero-gn-1` | 923 | 688/235 | 923/68 | 104 | ND/ND |
| `point-quadratic-gn-1` | 860 | 688/172 | 860/35 | 60 | ND/ND |

Passam apenas o critério **numérico quente** estrito (incluindo controles GN desligado): `box-12d-gn-0`, `box-12d-gn-1`, `box-20d-gn-0`, `box-20d-gn-1`.
O controle GN-off não é evidência de ganho incremental e a triagem não autoriza Auto. Startup, memória e demais navegadores/dispositivos devem ser avaliados separadamente antes de qualquer mudança de seleção.

## Pares individuais e primeiro quartil

A/B é Rust escalar A dividido por Rust em lotes B. Py/B é Python B dividido por Rust B.
Colunas 1 a 5 seguem **AB / BA / AB / BA / AB** para o contraste A/B Rust; em relação ao contraste Py/B, seguem **Rust primeiro / Python primeiro / Rust primeiro / Python primeiro / Rust primeiro** no mesmo B.
Q1 vem dos cinco pares registrados, não de arredondamento da tabela anterior.

| Perfil | 5 pares A/B | Q1 A/B | 5 pares Py/B | Q1 Py/B |
|---|---|---:|---|---:|
| `box-12d-gn-0` | 0.9766 / 0.8416 / 1.1133 / 1.1264 / 1.0190 | 0.9766 | 3.2622 / 2.9967 / 4.1883 / 3.7575 / 3.6998 | 3.2622 |
| `box-12d-gn-1` | 3.7727 / 3.3678 / 3.9425 / 3.3957 / 3.6099 | 3.3957 | 5.0067 / 4.2583 / 4.5080 / 4.2523 / 4.5440 | 4.2583 |
| `box-20d-gn-0` | 0.9255 / 0.9847 / 0.9967 / 1.0858 / 0.9457 | 0.9457 | 3.6037 / 3.8113 / 3.8667 / 3.5725 / 3.9128 | 3.6037 |
| `box-20d-gn-1` | 4.3185 / 3.7613 / 3.8184 / 4.4440 / 4.4928 | 3.8184 | 5.2141 / 4.8178 / 4.8074 / 5.3566 / 5.2005 | 4.8178 |
| `box-6d-gn-0` | 0.8510 / 1.1530 / 0.9814 / 0.9002 / 0.8284 | 0.8510 | 1.5231 / 1.7245 / 1.6417 / 1.6864 / 1.3177 | 1.5231 |
| `box-6d-gn-1` | 1.5256 / 1.5774 / 1.3178 / 0.9883 / 1.4099 | 1.3178 | 1.9875 / 2.3923 / 1.7263 / 1.2572 / 1.7937 | 1.7263 |
| `point-quadratic-gn-0` | 0.9667 / 1.0785 / 1.2987 / 1.0814 / 1.0570 | 1.0570 | 0.9222 / 1.1754 / 0.8823 / 1.0167 / 0.8811 | 0.8823 |
| `point-quadratic-gn-1` | 1.3570 / 1.3400 / 1.2793 / 1.4444 / 1.2764 | 1.2793 | 0.7837 / 0.8533 / 0.8184 / 0.8843 / 0.8744 | 0.8184 |
| `point-zero-gn-0` | 0.9884 / 1.1184 / 0.9868 / 1.0174 / 1.0726 | 0.9884 | 0.8384 / 0.9009 / 1.1959 / 0.9884 / 0.9578 | 0.9009 |
| `point-zero-gn-1` | 1.4564 / 1.2769 / 1.4098 / 1.3349 / 1.3839 | 1.3349 | 0.8036 / 0.7506 / 1.0481 / 0.6988 / 0.7135 | 0.7135 |

**Leitura por perfil.** Para caixa 6D/2 ações, o ganho de 1,7937×
GN ligado contra Python tem um par a 1,2572×, abaixo do corte; no frio
foram 7,141 s Rust e 7,174 s Python, diferença pequena numa única
observação por braço. Não sugerimos essa linha para Auto. Passam o filtro numérico quente as quatro linhas caixa 12D/4 e 20D/4 (GN
ligado e desligado). **As únicas duas candidatas incrementais do MAX05
são caixa 12D/4 e 20D/4 com GN ligado**, nos parâmetros ensaiados. GN
desligado é apenas controle, não candidato do MAX05.
Nos dois perfis pontuais com GN, B reduziu o tempo frente ao Rust A, mas
a mediana continua a favor de Python (0,7506× e 0,8533× para B).
Python fica preferencial nesses perfis pontuais; não se infere que todo
problema LQR terá o mesmo resultado.

### Evidência reproduzível

[Corpus pareado](evidence/FASE_13_MAX05.zip) SHA-256 `bdf2a913d66599edb6841d0ea92f92050accfa69172b6cf6ac1d185b2e020f41`, 5848824 bytes. Identificadores efêmeros de RPC, tarefa ou lease são substituídos por aliases determinísticos por registro; não se alteram DTOs, pesos, hashes científicos, resultados, tempos ou contadores. O índice SHA-256 interno identifica os arquivos do corpus publicado.

Crie dois checkouts limpos nos SHAs A/B acima, com o objeto do atestado
disponível no Git de B, e execute `npm --prefix web run build` em cada um
com as dependências fixadas do projeto. Confira os dois manifestos. A partir
do checkout desta auditoria (com os fixtures MAX01 e o harness MAX05),
execute sem jobs concorrentes:

```sh
PYTHONPATH=. CONTROLLAB_CHROMIUM=<chromium> \
  python tests/performance/rust_max_gpi_incremental.py \
  --baseline-root <checkout-a> --baseline-manifest <sha256-a> \
  --candidate-root <checkout-b> --candidate 772d565a89b91e2937e9ac4e0a292b5c5bd5b9b3 \
  --candidate-manifest <sha256-b> \
  --max04-acceptance-ref 59450541dff7e66c4e63488f2fb7e02e38479e83 \
  --output <diretorio-vazio>
```

A validação do corpus e do transporte do Worker fica em
`tests/wasm/test_rust_cov_worker.py -k rust_max_gpi_gn`. Esta evidência
não reclassifica COV15, MAX01 ou o escopo de MAX06.
