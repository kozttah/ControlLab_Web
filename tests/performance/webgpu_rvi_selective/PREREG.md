# RVSP04 preregistro F9 — teacher seletivo isolado em Worker software

Escopo exato: P01 A mask-only, P02 estrutura/reserva aceita, P03 fonte candidata, seis células originais RVI01 ring/VANT × seeds 0/9/17, snapshots CPU antes de update1/2 e final; 5 fronteiras, N1536/V96, 20 chunks C256, origens/ações/pesos f32 binários. Nenhuma função de treino/Adam/ator/GPU control quality neste gate. Não repetir A3, RVI04/04A negativos, não tocar produto/Auto/stable/EPI/MEPI. Q01 não autoriza u40 GPU. Fonte, manifest, commit/tree, locks e release fixados antes do único dispatch de cada tentativa. Máximo 3 novas campanhas, sem relaxar limiar/predicate/roster/timeout. Worker 285s, browser 300s, CPU 300s separado, setup 60min por job.

## Predicados e instrumentação

P04 segue integralmente prereg prospectivo P01–P04 em FASE_13_WEBGPU_VI_RESIDENTE_MODULAR.md. Do mesmo estado/ação/snapshot, FP32 legado, FP64 raw (física original) e FP64 representado secundário distinto. Limites score/endpoint/grad max abs e grad rel p95 <=1e-4, regret local sem incumbente e final teacher (vs FP32 legado e raw64 ambos) max<=1e-4/p95<=1e-5, sem exclusões de regret, máscaras/admissibilidade/terminal exatas, exclusões de suavidade só gradiente. Guard min|h,k|<=1e-4 do vencedor inicial candidato válido não terminal; status 0 no proposal,1 terminal inicial,2 unguarded,3 resolved,4 unresolved,5 invalid. Status4/5 inesperados no roster admissível falham, sem fallback. Verificar sinais h/k originais e corrigidos, DS hi+lo erro absoluto <=1e-9 para h/k guardados, |raw64 ref|>1e-9 sinal resolvido correto, <=1e-9 unresolved (salvo zero matemático analítico provado). Nenhum falso negativo no roster; sem certificado universal. VANT0 snapshot1 treino row1141 guard obrigatório; não se reconstrói snapshot GPU A2 apagado.

F9 observa método real por wrappers nativos auditados RVI03A extraídos source byte-for-byte (contadores/alloc/maps/dispatch order, zero proxy vivo); P02 sessão Pyodide real estado/identidade conferidos antes/depois, sem tokens/pesos em público. Exatamente 7 buffers seletivos, bind 6 entradas, 3 módulos/4 pipelines, modelo e low physics upload uma vez por snapshot, input 4+24*n, seis passes originais, duas cópias 112*n +400*n para staging, única map512*n terminal, nenhuma CPU intermediária ou fallback. Totais exatos por snapshot, cap modelado P02 não heap/RSS.

Para verificar estágio-local sem incumbente, **aprovado prospectivamente** F9 diagnostica cada grupo original com Resident all_vjp separado, depois de todas as consultas seletivas completas de cada snapshot. Nunca usar resultados diagnósticos para influenciar a consulta seletiva anterior/posterior; mesma física, estados e snapshot, reconstrução exata das 5 ações iniciais, direção/projeção original do du usado e até3 descendentes únicos. Reavaliar grupos exatos ordenados, incluindo máscara/score/endpoint/VJP e escolher estrito first minimum sem incumbente de cada grupo, comparar vencedor inicial e vencedor final (incl. retenção/incumbente) do teacher por ordinal estrito. Ações iniciais exatas, ação projetada final bitwise preferencial; se diferente por arredondamento cross-route, só aceitar match único em distância absoluta máxima <=2e-6 (limite original RVS00), preferindo candidato exato, sem mudar ordinal/vencedor/score ou tolerâncias de regret; ambiguidade falha. Contar nonbitwise/delta em recibo, e comparar regret no comando efetivamente selecionado; possível discrepância cross-pipeline entre specialized score e all_vjp é falha do gate, não automaticamente bug da redução; regret local e final separados, sem excluir kinks para regret. Toda chamada all_vjp diagnóstica separada, nunca contabilizar como aceleração ou candidato de treino; cap 150 chamadas (3*1536*8/256+2*96*8/256) por célula; contagem nativa, bytes e alocações separados. Nenhum relaxamento de prazo; se falhar, gate falha, sem cortar carga. Diagnóstico somente após mapa terminal, no CPU intermediário no caminho seletivo.

## Distribuição suplementar fixa

* ring0: quatro fixtures ouro RVS00 originais com comparadores e instrumentação anteriores, 26 dispatch/16 submit/16 map, 10 alloc/destroy;
* ring9: conformance CPU-independent arithmetic (abaixo), três chamadas distintas. 
* ring17: seis fixtures sintéticos direct private native, quatro controlled h/k ambos sinais, zero e unresolved canários (abaixo).
* vant0: cap0/insuficiente/software opt-in false, ordem/ticket foreign/stale/parallel recusados antes native; prova signed-zero e detach antes de await, primeiro parâmetro −0 diagnóstico, caller mutado após abrir async, hash independente e boolean de bits native 0x80000000 no upload, um chunk separado; conferir limites reais de dispositivo positivos. Limites insuficientes demonstrados estruturalmente por literal P02/Node, não inventar hardware abaixo do default do adapter.
* vant9: native timeout/cancel (timeout do braço de falha 1000 ms, mapa segundo retido), primeiro chunk completo observado e falha segundo sem finish parcial, cleanup e recuperação.
* vant17: native device loss/metadata inválido, primeiro chunk completo e falha segundo, cleanup e recuperação.
Todos seis natural teacher/diagnóstico rosters completos, todas as seis suplementares necessárias no conjunto; não fingir suplementares repetidas em todas células. Faults não alteram método científico, são negativas separadas com fonte e prazo fixos. Scope software real, não GPU física/performance.

## Corpus aritmético congelado

PCG64(20261227), x14 e w14 uniform[-1,1) para 10000 rows, cada cast f32, exact Fraction sum, bias np.nextafter(nearest f32 of negative exact sum,+inf even,-inf odd). Input [x14,w14,bias] SHA 593766922ba2da1ae749a5b9a276401e1f46482f7e1bc584afd0d2f40dc9e64a, truth f64 bc80db29a630bb461a1e2c7f2dd939d60493db023bb4d2088e424f03f97c3c47. 9923 resolvíveis e77 marginais, todos status0; marginal só ND de sinal. Sin 1025 pontos m/512 m=-512..512 e extras nextafter(0,-1),nextafter(0,+1),nextafter(-1,0),nextafter(+1,0) f32 SHA 931bd05d8a582ee9de28bc4e73d9f0a10ec9e1a8bff9de35161ddcbc9534a4bc; Decimal80 Taylor40 SHA 84f8a5b79bcaa9748c684b4a68e47276cfabbffbe50998a21ca115be45d234c6. Status0 nos1025 pontos e dois edge internos ±1, status1 explícito em dois raw subnormais (refusal FTZ guard, não claim erro). Edge operações 18 linhas fixas em fixtures.py: exato zero, ±cancel, add subnormal± (refusal), mul compensado, div2/3/6/.18 split, div0, extremos f32 acima4096/overflow, sin fora de [-1,1] refusal. Packed ABI row30 hashes: dot 577b507afb4a4699a4e26d63d817b5a852f7a969e8a83eccadb7dc185f6da928; sin fa63ecb5b100ea291b0c5de085a62b1873b41507ae61e6bfbc98f46a10b0095a; edge d826a852efc082f909e3f7cd96cb74c12b79cd7da377ca4cafd33cd4c2cc20e0, edge truth SHA 331856c1e3fa8427f46adaf38a581154fbd48cb1e15a33e64d13c95f0c6dd01a. Native shader op0 dot,op1 sin,op2 add,op3 mul,op4 div, 30 words f32 e resultados3 [hi,lo,status]. Faixas declaradas abs input<=4096, no subnormal, sin abs<=1, abs denominator_hi>=1e-6, resultado DS qualificado. Abs erro max<=1e-9 válido, sign exato nos |truth|>1e-9, exact zero analítico zero. Raw bit checks antes load FTZ, não supor FMA/FTZ. Native DS forward h/k mesmo limiar, sem matemática de bound universal.

## Testemunhos controlados congelados, eficácia não vácua

Quatro casos binários h+,h−,k+,k− com DTO ring0 alterando apenas dinâmica affine [0,0,0,u0+1,u1,0], x=[.5,.5,.5,0,0,0], target±.3, domínio±1, nominal0, dt .18 RK4. Parâmetros detalhados em fixtures.py: s=±1, h0=b=s+ordered s*[2^-23,-2,-2^-24,0,-1,0] x; sempre-ativo h1=1+2x3+.125x4. k: h0..2=x0..2,h3=.25+x4,h4=.25,h5=1+2x3+.125x4; k0=b=s+ordered s*[2^-23,-2,-2^-24,-1,1] h0..4. Saída pesos dyadic2^-8 nas duas vias; demais bias1/weights0 salvo recipe exato. Todos incumbente inicial único [-1,0], raw ±2^-25 vs f32 oposto, margem strict ~2.9e-4, du1 sinal muda +→− nos s+, magnitude muda nos s− e ação u1 ~−.5625→−.0625. CPU preflight escolhido antes de qualquer GPU output; unit output weight inicialmente explorado CPU apenas, usou 2^-8 para preservar regret previsto9.179115e-6, sem mexer natural roster. Provar actual native original all_vjp no mesmo x,u + original greedy separado, seleção A atual metadata orig/used mask e du, score inicial intacto e du/direção observável, raw independent oracle. Todos quatro testemunhos fixos, require used sign/VJP corretos nos quatro; se original native já correto num caso, máscara e du deverão permanecer exatamente iguais e reportar não divergência. Pelo menos um h/k± com divergência real e correção observável obrigatória; se nenhum, ND/falha eficácia, não escolher adversário retrospectivo. Zero h bias0 e incoming weights0 é zero provado; uncertain h bias2^-31 e incoming weights0 deve recusar numerically_uncertain; restantes mesmos parâmetros do h path. Nunca afirmar witness exato do checkpoint A2.

## Privacidade

Raw buffers e inputs só em temp dedicado, private JSON <=32 MiB modo0600, remoção pelo CPU finally e workflow trap em todo retorno. Não expor logs shader/arrays/tokens/paths privadas em artifact. Public apenas receipt/status <=48KiB, hashes e contadores agregados, erros limitados e predicados. Manifest exato, Node24.22.1, Python3.12.14, Chromium151.0.7922.34, locked wheels/assets, SwiftShader/llvmpipe/software explicit. Literal fixo em PROJECT_STATE e workflow assert. P04 não confere autorização para RVI04 retentar, treino integrado/qualidade/ator/u40; disposição posterior do coordenador mesmo se Q01/P04 positivos. 

## RVI selective P04 tentativa A1 — histórico não aceito, preservado

Data UTC 2026-12-27. Run GitHub Actions 52039204870, manual único 6 células, assessed commit 9e38dbdc6cad952a3471ad7bf58f72e21f32532b, tree b076b50aeda4c576c0d9db4aeca6a1fa9e5f0f49, SOURCE_SHA256 ec8ec8ff76b5ee9c57baadd6a4442a4b70665f8aacfd56f2a77b3d7b2a82b27a, 35/35 pins, F7 source kernel5fb89ed9e3f14eb365bb30873fe6bb9bd57727bd619aa66ce0b2dbfb535abfcb/session044a68e2bec5f5631f3351377547c74a819c50ea18c18165dd44a6664b0fb201/testf6e71515122835ffd19531927f34402887054c99d9d86b5ba288cbc2027149a1. Literal completo, seis jobs, 3 sucessos e 3 falhas; P04/P03 **não aceitos**, PENDING. Não confundir com retry A3 da RVI04, que permanece não utilizada.

| Célula | Job | Artifact | Resultado | ZIP SHA256 | Receipt SHA256 |
|---|---:|---:|---|---|---|
| ring0 |160903736583|17947754039|science/functional true|ea2333d012f793a98301d3a00e1c9f6ca75625a0918d8ffb63b21b7d025b5534|5f2c2d045486c377d485de857c207d7973ed3afb057f117ad78cd2890ebbc7a5|
| ring9 |160903737034|17947841729|science/functional true|52f22483a68a885d55e52e1708447f034d9b7fbd4d9ab684bd2ebf8731f8de7a|333b1113e3a06a4326f7e38fc3c382cec1c3c47405440afa87b7291632f9ebe8|
| ring17 |160903736990|17947632596|science/functional true|867f0a7e5c4f1179a06709a234ca235043b2c34fe9b99bacd86bbacf57e7c937|196eebd0a2f6df8c9242d19f78c21c5771f7a9ac27f7b4dad67fa37b3d6ee64d|
| VANT0 |160903736723|17947428977|rc1 fault_refusals / typed rejection|6baca576e23a405e18171d1f602c2fa8624993702c2e3f36181faf7e6d77353e|94c16dca301fc894efcad180f97bef89d02c27d950e87e678aa92ad6d32f6b6c|
| VANT9 |160903736598|17947813795|rc124 browser_timeout|49994e942b052dc0df8b0b2fdbde91985530e6f2b60f5b958be0ea9972c4a208|e170d9da490de89a2be7dd19c4a4f68c4d5a3ea7d175eda95e7f913c0c357283|
| VANT17 |160903736394|17948085756|rc124 browser_timeout|46be9301bd9835a6bb4ff9d958036cfc8158262eae033398d1f2e2debeb6723a|4a4f1095af0cf4ccd4f11d029aaaee2976d6b7a35303abc118b9a7912fb877ad|

F9 independente conferiu seis ZIP CRC sem erro, apenas receipt/status. Positivos exatos commit/tree/manifest/scope, zero proxy/sessões/native_errors. VANT0 alcançou `fault_refusals` mas A1 não contém resultados numéricos completos dessa célula; não converter isso em aceite. VANT9/17 `browser_timeout` sem indicação da última etapa; não atribuir gargalo a kernel/compilação/diagnóstico ou fault sem evidência, e não alegar resultados VANT.

### Resultados positivos parciais independentes

| Seed ring | Origens | Candidatos | Guardados/resolvidos | Teacher calls | Diagnostic calls | Max DS error h/k | Final regret raw64 max/p95 |
|---:|---:|---:|---:|---:|---:|---:|---|
|0|4800|33600|36/36|20|132|4.218847493575595e-15|4.8366549099121414e-8/2.2021520162951447e-9|
|9|4800|33645|25/25|20|135|4.6629367034256575e-15|6.280283082471527e-8/2.3651086644704833e-9|
|17|4800|33654|24/24|20|135|6.439293542825908e-15|7.75193816915376e-8/1.155782525241733e-9|
| Total |14400|100899|85/85|60|402|6.439293542825908e-15|7.75193816915376e-8/2.3651086644704833e-9|

Natural: 4.767 initial terminal, 9.548 unguarded safe, 85 resolved, 0 no proposal/unresolved/sign disagreement/false negative. Zero projected nonbitwise e delta zero. Modo inicial natural sem discrepância de sinal, portanto eficácia corretiva comprovada pelos adversários controlados abaixo, não pelo mero contador natural. 9 model uploads seletivos, 360 dispatch/60 submit/120 copies/60 terminal maps, upload370.860 B/download7.372.800 B; diagnóstico separado 9 model uploads,402 dispatch/submit/copy/map, upload3.246.396 B/download9.686.304 B. Não contam suplementares nem implicam ganho de tempo.

| Máximos dos 15 boundaries, sem pool de percentis | Score | Endpoint | Gradient | Rel95 | Regret max | Regret p95 |
|---|---:|---:|---:|---:|---:|---:|
| Local stage FP32 |2.9802322e-7|4.7683716e-7|4.2468309e-7|1.5362646e-6|1.1920929e-7|0|
| Local stage raw64 |2.8110789e-7|4.4556112e-7|4.0797960e-7|1.5521990e-6|7.7532006e-8|0|
| Local stage represented |2.7976299e-7|4.4177802e-7|4.0731437e-7|1.5501014e-6|7.7531999e-8|0|
| Final FP32 |2.9802322e-7|4.1723251e-7|2.9802322e-7|1.4521162e-6|1.1920929e-7|0|
| Final raw64 |2.2503173e-7|4.3685581e-7|2.9792412e-7|1.4380153e-6|7.7519382e-8|2.3651087e-9|
| Final represented |2.2492804e-7|4.3425091e-7|2.9900531e-7|1.4427767e-6|7.7519366e-8|2.3668975e-9|

RVS00 original ring0: quatro fixtures, 26 dispatch/16 submit/16 maps, 10 alloc/destroy/pipelines10; upload100.008 B/download287.168 B. Gate histórico preservado.

Ring9 conformance native software real:
| Corpus | Linhas | Recusadas | Sinais resolvíveis | Marginais | Erro max |
|---|---:|---:|---:|---:|---:|
| dot |10000|0|9923|77|2.708944180085382e-14|
| sin |1029|2|1026|1|2.55351295663786e-15|
| edge |18|8|8|2|4.440892098500626e-16|
Todos os hashes de corpus/truth batem; limiar 1e-9, condicionamento e recusas prospectivos preservados. Resultados aritméticos reais em software, não prova de precisão universal/driver físico.

Ring17 quatro testemunhos controlados, **todos os quatro** divergência real nativa FP32 vs raw64 observada, uma máscara corrigida por caso, não mera injeção CPU. 
| Caso | Actual disagreement | Corrected | Max du delta | Regret |
|---|---|---:|---:|---:|
|h+|true|1|0.0001480897335568443|0|
|h−|true|1|0.00014808976266067475|9.179115295410156e-6|
|k+|true|1|0.00014804478269070387|0|
|k−|true|1|0.00014804476813878864|9.179115295410156e-6|
|zero|false|0|0|0|
|uncertain|refused|0|n/a|n/a|
Zero exato resolvido e inativo, sem alteração de score/du; uncertain realmente teve guarded1/resolved0/unresolved1, typed numerically_uncertain. Ambas camadas e lados do zero, score inicial legado, direção/derivada observável, regret dentro 1e−5, sem ajuste pós-resultado.

### Falha de engenharia reproduzida e escopo A2

VANT0 `fault_refusals` / `typed rejection`: revisão F7 encontrou chamada de teste com `allowSoftwareDiagnostic:false` e deadline herdado de 75000ms próprio do software opt-in, mas contrato normal autoriza no máximo 30000ms. Reproduziu em Node/Pyodide real bloqueado, adapter lifecycle double (sem prova GPU): cap0 → resource_limit, cap insuficiente → RESOURCE_LIMIT, arm normal 75000 → timeout antes do adapter, arm normal 30000 → software_refused com adapter alcançado; todas proxies/sessões/buffers zero, device insuficiente destruído. Correção A2 **só harness** usa o deadline normal já existente 30000, mesmo tipo esperado, sem aumentar prazo ou alterar algoritmo. Não inferir que VANT0 científico já havia passado.

VANT9/17 browser_timeout rc124: sem prova última etapa; A2 acrescenta progresso sanitizado somente diagnóstico, ≤96 packets com etapa/ordinal/counters teacher0..20 e diag0..150, extra0..6, eventos0..4096 e elapsed observado0..285000ms; não há dados de decisão/gradiente, CPU não alimenta GPU, timer Worker285/outer300 e setup permanecem. Persiste último pacote allowlisted com success=false para diagnóstico inclusive outer timeout, completo apenas após os mesmos gates; esperado/observado do arm tipado em falha, sem raw. Não reordenar diagnóstico/natural, não eliminar compilação ou operação científica nessa tentativa. A2 justificada por correção concreta acima e necessidade de localizar timeout, uma nova execução da matriz inteira, não apenas failed jobs. Todas tolerâncias, pontos, algoritmos, sementes, corpus, shader/TS/Python científico, fonte RVI03/RVS00, Auto, produto, EPI/stable, Q01/P01/P02 e RVI04 A1/A2 preservados. Não existe conclusão de performance, heap, treino GPU completo, u40, ator ou qualidade de política; gate P04 segue PENDING até seis células válidas do mesmo candidato.
