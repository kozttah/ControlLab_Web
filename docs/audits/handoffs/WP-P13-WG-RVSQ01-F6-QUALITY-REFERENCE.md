# Parecer independente F9 — WP-P13-WG-RVSQ01-F6-QUALITY-REFERENCE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim, teste CPU de referência | Fixture único não linear acoplado; API de treino/diagnóstico original, sem entrada GPU/ator. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | CPU FP64 observado, seis DTOs/splits/checkpoints autenticados por hashes, piloto e heldout separados, clock real e expected. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Prereg F9 modelo, perturbação transversal, seeds, zero contrafactual e elegibilidade congelados antes de resultado; nenhum tuning. | CONFORME |
| 4 | Confronto independente | Sim | F6 preflight e F9 literal completo repetido, 36/36 trajetórias FP64 e 0/36 zero, todos starts heldout nontrivial. | CONFORME |
| 5 | Ownership e expected values | Sim | Somente teste F6 novo, fonte científica/fixtures RVI01 e trabalho original intactos; observação pass-through não altera treino. | CONFORME |
| 6 | CPython/Pyodide | N/A Pyodide no WP exclusivamente CPU | CPython e NumPy FP64 efetivo; não testado GPU, WASM ou Worker. | N/A |
| 7 | Versão e migração de schema | Sim, nenhum schema público novo | DTO de referência existente; sem rota, UI ou migração. | CONFORME |
| 8 | Evidências e resultados | Sim | Literal 1/1, seis células, 240 atualizações/5760 Adam reais, métricas/hashes abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Referência CPU elegível apenas no roster congelado; qualidade de política geral, hardware, tempo e Auto fora do escopo. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Preflight accessor e limitações de ambiente registradas sem mudança numérica, RVI04/04A negativos preservados. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F6.
- Commit SHA auditado: 283bae7033feeae4f08517dff2004a307f556404
- Tree auditada: 44a9d30875af2885df04016d44db4c842375ca77
- Base: 09e21bfa8a4aa8513753a092aa69831b87f4ad98; 431 registros prévios preservados, RVI04/04A bloqueados.
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: referência experimental CPU/FP64 com controle não trivial elegível no roster prospectivo, sem qualificação GPU, desempenho, estabilidade/controle global, ator, produto, Auto ou autorização de integrar u40 GPU. Q01 é evidência necessária mas não suficiente para futura integração; P01–P04 independentes.

## Identidade e literal

Candidato introduziu somente cinco WPs PENDING, duas doc arquitetura e teste `tests/unit/f6/test_webgpu_rvi_quality_reference.py` (blob32b3bd5acaf20494b00077b729bde1189665542c, SHA256 01ed258d75006decda8f55d9afa664a453963570c95d5d9be6cf10555262c250) em quatro caminhos. F9 conferiu fonte remota/local SHA exato e estado blob ccf7909740a9b1bd16bdfbbeb3dca69b319c97d3, raiz confirmou git tree/blob e nenhum delta da fonte auditada. 
Literal `python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_rvi_quality_reference.py`. F9 executou integralmente: estado436/390/33; 1.982 blocos legados/141 arquivos e 419 Python strict Ruff0.11.13; pytest 1 passed em218,82 s, seis células no teste, 219,73 s literal total, log SHA256 39aa4f1318bbc57791a002db35d5e12e3e22d65d7dd022817a051a380de1ab34 (84.444 B, hash stdout+stderr, isto não é benchmark). CPython3.12 ambiente bloqueado NumPy2.3.5, OPENBLAS_NUM_THREADS=1/OMP_NUM_THREADS=1; ajustes de ambiente somente leitura: PYTHONDONTWRITEBYTECODE=1, RUFF_NO_CACHE=true, PYTEST_ADDOPTS="-p no:cacheprovider -s" para não criar caches ou FD capture, sem alterar literal/skip/cálculo. Duas tentativas técnicas **antes de qualquer numerical test** registradas: primeiro RUFF_NO_CACHE=1 inválido, rc1 log SHA0573981105da8b7dfced181ad47097757693a2a4c4ecc843ecd37dca17ca9221; segundo pytest FD capture não achou tempfile escritável, rc1 log76085c061e68700535a948a0a3642fe905f4837371e81c188c561d118ee835b4, governança/format já passavam. Ajustes de ambiente corrigiram ambos sem alterar código nem treinar caso isolado. F6 preflight inicial tinha KeyError de accessor do resultado antes de qualquer rollout, corrigido acesso para `result["critic"]` e não inputs/algoritmo; depois piloto e final resultaram iguais a F9 nas métricas de qualidade. A fonte formal foi congelada após preflight e independentemente repetida; prereg de modelo/roster/eligibilidade anterior aos resultados, não otimização retrospectiva.

## Modelo e protocolo congelado

Seis estados, dois comandos; índices módulo6:
f_i=-0,9 x_i+0,65 x_(i+2)+0,65 x_(i-2)+0,10 x_(i+1)+0,10 x_(i-1)+0,05 sin(x_(i+3))+0,8 u_(i mod2)-0,1 u_(1-i mod2). Domínio/ação±1, alvo caixa±.3, nominal0, l=1 tempo mínimo, dt=.18, RK4/1 treino, MLP6–14–14–1, sem GN, warmup0/vi_tol0, N1536/V96 batch64/block5, 40 updates máximos original. Modelo de ensino não linear acoplado com modos coletivos instáveis (linearização aprox +.65/+ .15), não prova dificuldade/ordem geral. Todos starts têm perturbação transversal não nula em 6 componentes e soma por paridade zero; quatro sinais lexicográficos (s_even,s_odd). Piloto magnitude .5 em ambas paridades + [-.03,.02,.01,-.04,.02,.02], seeds0/9/17. Após todos elegíveis e sem retune, final seeds distintas7/23/41, quatro piloto congelados e quatro heldout magnitude .65/.4 + [.04,-.03,-.02,.01,-.02,.02]. Todos disjuntos treino/val, nenhum acesso heldout durante piloto, nenhum ponto/seed descartado. Train_harmonic_vi critic_only=True engine=python original; teste observa pass-through de `Network.apply_gradients` (params/m/v/grads FP64, finite e clock incrementa uma vez por minibatch, um único Network) e `MeshlessModel.sample_splits` (actual split hash idêntico ao calculado independentemente). Não muda RNG, peso, ponto, retorno, matemática ou custo. Política de avaliação externa original `_diagnose_meshless` com catálogo enumeração 3×3, substeps3, dt.18, chegada28s/permanência3s; comando zero contrafactual mesma dinâmica. Finite, comprimento x/t/u, admissibilidade de domínio/controle, contato/janela e motivo verificáveis; não confundir contato inicial com permanência.

## Resultados seis células

| Seed | Etapa | Updates | Clock Adam real=esperado | Teacher evaluations | Val target change final | Unsupported treino/val último | FP64 chega/permanece/admissível | Zero chega/permanece |
|---:|---|---:|---:|---:|---:|---|---|---|
|0|piloto|40|960|469422|.0057271931729823145|2/0|4/4/4|0/0|
|9|piloto|40|960|470658|.007210843874678963|1/0|4/4/4|0/0|
|17|piloto|40|960|470781|.01237767969008896|2/0|4/4/4|0/0|
|7|final|40|960|469887|.006648839735345191|2/0|8/8/8|0/0|
|23|final|40|960|469926|.0032252731756563513|1/0|8/8/8|0/0|
|41|final|40|960|470658|.006921315577513909|1/0|8/8/8|0/0|

Todos stop epoch_limit, 240 updates/5.760 clocks e 2.821.332 avaliações teacher. Final teacher recalculado (últimos treino 10782,10818,10821,10806,10806,10818 por seed respectivamente), checkpoint final hash coincide com history; não afirmar convergência a solução de viscosidade/ótimo exato a partir de 40 updates. Resíduos/variação alvo não zero ao limite, explicitamente. Nenhum learned outside_time ou exit, todos observation_complete. Todas 12/12 piloto e 24/24 final, em particular heldout 12/12, zero 0/36 domain_exit finite (sem infraestrutura). Custos de chegada por sinais lexicográficos piloto [0,54;0,36;0,36;0,54] s em todas seis seeds; heldout [0,90;0,54;0,54;0,90] s em todas três final. Mediana/máximo piloto0,45/0,54 s, heldout0,72/0,90 s, final oito0,54/0,90 s; métricas separadas. Critério zero falha pelo menos um heldout plenamente satisfeito (4/4 por seed). Não declarar todas trajetórias bitwise iguais: índice heldout5 diferença hash seed7 versus23/41, mesma chegada/permanência/custo. Zero baseline é não trivial para este domínio; não extrapolar a outros starts/referências.

### Identidades exactas de dados
| Seed | DTO SHA256 | Checkpoint SHA256 | History SHA256 |
|---:|---|---|---|
|0|2566f71505635c5e0f4eee43a3f7c7b847e89ee7c6206c42711754a8f349f41c|860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6|dd1c15aed075c29c664d50ddf68520d781e68e5dd00f1bcf492af20e7f32ef57|
|9|03e6daa9848291f874581ba98919368180aa6bea563fed724b328e08b02c8319|b9d16f29d436c03e98fda29c2b1b5c59a52a4dd5be658c5c46dabc8458aae6eb|144d310393687700790f4aafb69c5fff7d85ce9dade51ddd4ba79f7690ffaf58|
|17|4682c884f55ac98b57f20f219ffdfa6dfafea0ea14ccc4229c4f03c5faa8f506|953723a91a6c840d841d3369984c1b45e4ac8b9e4f834e5229f581f6213b667b|a45836b764167ed05c6eda48b027fb9e424526c8e528f85287b513039105deba|
|7|b46fd6ddf77000fb3f3fc0b4d30c08f62bc4f3249a23ebf76a9c592b8a8fec46|03befea8af8a14a23b88ed3900b60ad691189f60827b7605117da7a7b251c441|a997863d65c47883beac03a186e0e6380fc4f0ca9c01ad516322c6fda6fd5f83|
|23|d4b0129ab8e439ed7985a220d35f21b944f539f15cbcd7960a633ebedfda98ce|556be8499d54e5be08287eb79ff0a0bda6725596dce05b02d4126784d64ffe59|2b17b533dabb8db42815300944dd8d1ed34f445915020df7cd3cdf614918b011|
|41|edf8a86a27da023e212e06fa5e17bed8d0e1dcfb180785aed13465c9c9cb6899|367255ab882f1d94ef963901417ee84eecbe0d6fcca4b3a81bd03f15fda1e5b8|e19a10ffafe364bd9a68dc8b58ec57bcaebb59cf382fecd0021f98a6dd1640dc|

| Seed | Train SHA256 bytes f64 | Validation SHA256 | Test SHA256 |
|---:|---|---|---|
|0|1820be9be3a3c7505826e68bbcd575f5cab48d8e77a7ff551882a2fe6e508d23|b19102254c682c2ba7c16323c590394c200739210936c7d31da3d38aeb0f5796|fdce8e2a3b581cf0c6dc283b4149edfcc7ed6eef42a7adb1c63517620ac9ab60|
|9|116cb419448bd2fb1733b3977b5e80a96376c4cc2d254a306f463fa019eb90ef|a08f1310ce648b614de4ee65783d2922c24729b48c885bb8a3135d2690b530a4|6e3e146d017ee99734dbc07aa257df1e7620ab6409597d303d600330ebca188b|
|17|7e9be7110cec1787d139cd1603c381209b9f6da8e4589fc2bbc5d45149de5742|69b5fbcc3f138c31e30520221efb176700eeb5749a6437d50f62209c04ac63f3|cc7b470a63837bdee0af3805b3ee280b85e786a0cb32281c91f40769cc5d5a6a|
|7|7c9ab632b821776e7b667d9b2dabb6b477e68fa7eb8aa079a8259e09e6ae4e6f|aea93b2b506d6dd0fc553e7d7d3b28232308bd61f5be7f91a5607c9f6aaf6215|e996652422320144e982322c99fbcf12d2d34b40317efc7c224f508e8b6ced9e|
|23|1c1eea003d74f392ffdeae83d57633ca2ba7b973eac126d59945ed7637aaba55|a607a6fa27488817a39d01c9aa665522c29c5816951860d4e64b405d049779a6|66dfccae324a9f37012c63f9a4f87b72fca250cc8d4d2b91f7927f150151d7ec|
|41|5280034dad0ddc3e4d2f3a3085c4a9b2de736573d8bbdf692216f989df872e42|efcde95f76e752b570cd04b3cd8a2322337705906f7d81c11af6b425b2b2e230|64566cf69d2e8ce5577399e87fc31412b3a3ff5b3ac0782acacb154c8f06b38a|

### Trajetórias (hashes sem arrays brutos)
| Start | Learned SHA256 (todos salvo indicação) | Zero SHA256 |
|---|---|---|
|pilot0|02ef1031537c2ef1c4a5a021388bbe973411d2fa113dac428ba52dbc50b6d233|4b0e0c7129a226b6dac96b0e44dd6c66b933c8624a297961ec698b03fc0acaa0|
|pilot1|7340c86a9a83d32082db7eecb6534c849695bd710b853d40d9d1c7701f6cd32c|76401fe9c2fd6f86ebf49009cdbe71d1c6b540641f4f6c208b8aa1c516cbe12a|
|pilot2|632a63ff9f5cf1c049b8abec92ac35c2275efad24f455f5266c320b42c002c8c|612de3bc200b2e02839877c51a24203b164c2b703944bcf3aed7f9e6f1868313|
|pilot3|da62afb0eca96f283054b8803aff8fbb536f0bedef038e42449c67aae2a08265|70f576534b2de8938dd8db25757affce043c40590403c516cc16d5efdccb4e0e|
|heldout0|d2d239f6e79a78d6942ee44cffe2c7bc7c2e1bd770e10f3576b6bd7568e4743f|a4fa77f2814527382379cc0b49a7d603821f7db7960af2fabccf06fa850a1a72|
|heldout1 seed7|f00353adcc6240a35ff41033e5c57ca08053587d2101dfd2194547f5647ae242|4c471340aefd16432cd4b4362d21127d21e09982325118c437c9734e3ccac2b5|
|heldout1 seed23/41|682ad8914475636a74b096577ff1d9ada96fa737868dede341da635b780c6d56|4c471340aefd16432cd4b4362d21127d21e09982325118c437c9734e3ccac2b5|
|heldout2|a9ea4fdd028f3e532c470a2e6e6676886da990a191f85f13a74d2e614b1e9d29|aec2e8e5ab43287e4c675a2cf88df81da03b111e01a721c266b77b845d421832|
|heldout3|29e98a9f18fe813778909561d055053c0ffaded213345f7ac3ee195d9bf75e7f|62e2f83f3c5bf0b614e54f74cf0a9c4e393867033491ae2707e9295a1f131bc2|

## Disposição

Q01 aceito apenas como referência CPU/FP64 não trivial elegível, seis seeds/starts congelados, sem substituição do roster histórico RVI04. P01–P04 precisão seletiva precisam de aceites independentes; mesmo ambos Q01/P04 positivos só permitem ao coordenador decidir nova campanha separada de integração/treino e qualidade. Mesmo modelo/custo/stops/seeds/pontos/catálogo/starts em GPU e CPU; nenhum retune; nenhuma nova violação, chegada/permanência oito em cada seed final, custos mediana/máximo≤1,05×ref+.18 por célula e piloto/heldout separados. Não usar Q01 como licença antecipada para treino u40 GPU, RVI05/06 ator, auto/produto ou físico. RVI04/RVI04A A1/A2 negativos, A3 não utilizada, todos históricos e EPI/MEPI/stable/Auto intactos. 
