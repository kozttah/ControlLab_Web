# Parecer independente F9 — WP-P13-WG-RVI02-F1-SESSION

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim, contrato privado F1 para futuro consumidor F7 | Sessão versionada, descritor passivo, ticket por atualização, permutação determinística, checkpoint, stop, abort, export/validação passiva e close. Shapes/dtypes, limites e semântica abaixo; nenhum DTO/RPC público. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Identidade owner/token/raw/typed/split/model/seed e geração/clock, scope private_structural_unverified; recusas tipadas e abort preservam último checkpoint; não atesta execução por dado do caller. | CONFORME |
| 3 | Testes analíticos prévios | Sim | F9 fixou critérios adversários e inventário prospectivo; fórmula em termos dimensionais confrontada independentemente. Nenhuma extrapolação dos resultados nem benchmark. | CONFORME |
| 4 | Confronto independente | Sim | F9 executou os mesmos 36 testes, recomputou reserva de quatro configurações, comparou seis descritores/splits/inicializações/permutação com produção e RVI01. | CONFORME |
| 5 | Ownership e expected values | Sim | Somente dois arquivos autorizados F1 novos; fixture histórica/referência F6 e produção intactas; V1/V2 changes_requested corrigidos sem relaxar predicados. | CONFORME |
| 6 | CPython/Pyodide | N/A Pyodide neste contrato experimental CPython | Literal CPython e testes independentes executados. Sessão futura Worker/Pyodide e identidade de dispositivo precisam ser comprovadas pela F7/F9, não neste WP. | N/A |
| 7 | Versão e migração de schema | Sim, contrato privado novo e sem migração histórica | optimal-webgpu-rvi-session/1, importação/exportação passiva tipada, igualdade estrutural do último checkpoint somente; sem migração de DTO, GPU ou resume. | CONFORME |
| 8 | Evidências e resultados | Sim, sem medição física | 36/36 testes nas duas execuções; hashes e reserva conservadora abaixo, casos negativos de cap, identidade, atomicidade e plateau. | CONFORME |
| 9 | Classificação experimental | Sim | scope explícito private_structural_unverified; entrada privada não registrada no RPC; nenhuma interface, Auto ou produto alterado. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | RVI01 qualidade ND, RVI00/MP18 bloqueados preservados; limites de inventário e bind groups futuros, memória modelada, sem prova GPU ou retomada FP64. Casos V1/V2 registrados abaixo. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora.
- Commit SHA auditado: 3c1d59ecd3c980410c18530d1e3c01d9bd7a6ec8
- Tree auditada: 6c8a82552ec38a5c5f9ea56dc7abb886ba3d0fcc
- Base: ff20019a0499656a3eb947a6e3812f0947793241/tree6d009c94d4a53fdcb06514032e426a11adbd3d74, RVI01 aceito.
- Data (UTC): 2026-12-26
- Veredito F9: accepted
- Escopo: contrato privado experimental CPython e reserva modelada, nenhuma medição física/atestado GPU, execução Worker, produto, Auto, qualidade de controle ou autorização de resume/refino.

## Identidade e literal

Verificados no objeto de commit exato pela comparação GitHub, somente dois novos arquivos permitidos:
- `control_lab/core/optimal_webgpu_rvi_session.py` 770 linhas, SHA256 f36478f694beab1ec6d854f3ef6a23bc3afc37607d27974e650ef6fd72429c68, blob a541b6b29d19bada66951a76a5a134c1711b9fbe.
- `tests/unit/f1/test_webgpu_rvi_contract.py` 387 linhas, SHA256 fec3932a80fdd35edcc9e080d31cafd36fc5aeda906fb79863de6f77a0118d14, blob 12d0927600568b0b0dba916d24cb395528a2b28f.

Literal: `python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f1/test_webgpu_rvi_contract.py tests/unit/f1/test_webgpu_mp_contract.py`. Maestro V3 governança387 aceites/429 registros/33 corretivos, Ruff0.11.13 1.982 blocos legados/141 arquivos e 414 strict, 36/36 pytest 4,90s, log SHA256 1421085f2c1d1bc741eaee4c12e1a3580c4d3b3499a8858b9ba98e82ecf37ab9. F9 confirmou SHA dos dois arquivos, governança e formatação iguais, repetiu todos 36/36 em 5,05s; acomodações somente leitura sem cache/capture/bytecode (nenhum skip). Ambiente CPython3.12.16 NumPy2.3.5 SciPy1.17.0 pytest9.2.0. Nenhuma alegação de ganho por duração de testes.

## Histórico das revisões

V1 33/33 testes, porém **changes_requested** pela F9: ausência das capacidades requeridas do dispositivo (maxComputeInvocationsPerWorkgroup, maxComputeWorkgroupSizeX, maxStorageBuffersPerShaderStage); possível MemoryError em cópia do retorno após publicar checkpoint; possibilidade de regressão posterior ao plateau exato de validação. V2 36/36: adicionou guardas e limites tipados, detach completo antes do swap, injeção MemoryError que preserva checkpoint/RNG, plateau descrito por metadados reduzidos e verificação terminal; false flag não publica atualização. **changes_requested** estreito: active=0 aceito em plateau, contradizendo recusa do teacher original sem nenhum admissível. V3 apenas limite active=1..N, teste active0 recusado e active1 pode parar antes de >323 regressão, além de comentário explícito sobre preservar outputs do teacher fresco: F9 comparou V2/V3 textualmente, não houve outras alterações. Não afrouxar fórmula/tolerância nem ampliar domínio; nenhuma mudança em RVI00/MP18 ou aceites históricos.

## Contrato e cobertura adversária

Version optimal-webgpu-rvi-session/1. Raw JSON estrito e bounded128KiB, profundidade≤16, sem não-finitos, typed parse via MeshlessProblem, hash raw/typed/model/split distintos, geometria validada por referência F6, estado 6D, comando 2u, unitário, box, RK4/1, sem GN, 14–14 critic, seeds0/9/17, 1.536 treino/96 validação/1 teste, batch64, block5, warmup0, 2 updates, vi_tol0. Parâmetros 323 floats f32; pesos, momentos e variâncias seis arrays layout C contiguous little-endian f32 exact, finitos, variância não negativa; máscaras u32 0/1 e scores f32 [0,1], máscara0 implica score sentinela1. Não qualificar genericamente todos os grafos admitidos estruturalmente; apenas roster RVI01 comprovado numericamente anteriormente.

Registry privada única, sem sessão concorrente, token randômico privado e owner, generation/ticket+prior digest, descriptor somente antes treino. Model/hash e split/nominal imutáveis, export views de backing bytes imutáveis, sem alias de conteúdo mutável. Permutação atualiza RNG apenas em commit, usa número de linhas admissíveis >323 para regressão e relógio previsto incremento ceil(active/64), hash exato da permutação. Reduced flag validation_unchanged estritamente bool não certifica ciência: depois de atualização anterior, count válido, active≥1, request de stop não consome RNG/Adam; rvi_stop requer arrays completos de validação e igualdade de máscaras/scores ativos, retém checkpoint anterior, marca estado stopped. Se false flag em plateau real, commit recusa. RVI04 precisa do teacher atual/fresco para resultado final, não usar alvos antigos do checkpoint na parada. A qualidade científica dos pesos/alvos recebidos precisa ser confrontada pelo gate F7/F9; completed=true e digest não atestam GPU.

Commit exige campos completos, all checks/allocations antes de publicação do retorno detached e swap síncrono, sem atualização parcial; erro/injeção de MemoryError preserva última identidade e snapshot, só pode publicar em etapa confirmada. Cancelamento, device loss, timeout, invalid readback, resource limit abortam ticket e preservam último checkpoint; close retira registry, novos tokens não reutilizam antigos, importação passiva só igualdade do mesmo último checkpoint/owner/versão/shapes/digests, não autoriza resume, não transfere momentos ou proveniência, não converte FP64. Testes cobrem falsificação, stale, owner, nonfinite, bool/float, array shapes/dtypes, máscara/clock/permutation inválidos, cap±1 e limites de dispositivo, recusa zero antes de parsing, cleanup/close, novo owner, plateau verdadeiro/falso e nenhum admissível.

F9 comparou adicionalmente o descritor real nas seis combinações ring/VANT seed0/9/17 da fixture RVI01 (DTO serializado JSON), origens e splits exatamente iguais aos arrays de referência cast f32, pesos iniciais f32 iguais ao Network FP64 cast da mesma inicialização, 800 índices de permutação iguais ao RNG usado pela produção após inicialização em cada célula; nenhum checkpoint publicado nesse ensaio, prior digest preservado. Raw estrito recusa tuplas Python não JSON; para comparar o DTO de produção foi usada serialização JSON explícita, não relaxar tipos. Resultados do modelo de reserva para C64 mobile por perfil são os abaixo. Isso demonstra identidade de dados do contrato, não treinamento executado pelo dispositivo.

## Reserva conservadora prospectiva

C capacidade fixa1..512, k nós1..256; S=1632, P=323, B=64. RVS00 layout (STRIDE24 + telemetry4): greedy_input=4+32C, model=4(k+43+P), greedy_output e greedy_staging cada112C, greedy_scratch180C. Inventário inclui split S*6*4, teacher current/previous 2*S*28*4, permutação e índices 2*1536*4, 8*4P estado do crítico (frozen/current, momentos/variâncias/gradientes e next p/m/v), regressão B*4*(35+29+P), redução4P, tape upper256*C*k, progress256, checkpoint staging 4(3P+4S)+4096. Resultado bruto one; device=2one (old/new), host=4one+8MiB (mirrors/coexistência, transporte JS/Python, margens bounded de descritores, fonte e metadados), total=6one+8MiB+reference_bytes, onde orçamento original budget(parsed, critic_only=True) intacto. Cap neutro min(profile cap 64MiB mobile/256MiB desktop, requested_max≤256MiB); nenhuma redução do orçamento/caches/transport MP. Modelado e conservador, NÃO RSS/PSS, memória física, heap real nem prova de execução; compiler overhead não medido. Buffer/staging até min(maxBufferSize,maxStorageBufferBindingSize), grupos≥max(5,ceil(C/64),ceil(S/64),ceil(P/64)), max invocations e sizeX≥64, storage bindings≥4 (seis passes RVS00). RVI03/04 devem pré-registrar e checar limites adicionais, inventário e lifetime reais se novos layouts/bindings exigirem; recusar caso inconclusivo, não exceder inventário nem reduzir trabalho. Nenhum resize ativo. As quatro réplicas host e duas GPU são envelope declarado de coexistência; F7 precisa manter lifetime bounded e não reter múltiplos descritores/readbacks/proxies fora do modelo.

F9 recomputou a fórmula agrupada independentemente e confirmou com a função reserve quatro casos (modelagem em bytes, não medições):

| C | k | Perfil | reference | one | total |
|---:|---:|---|---:|---:|---:|
|64|79|mobile|12502976|1886088|32208112|
|64|70|mobile|12520576|1738596|31340760|
|512|256|desktop|12520576|34342220|226962504|
|1|1|mobile|12520576|564228|24294552|

Para todos os quatro, cap total−1 e os limites maxInvocations63, workgroupSizeX63, storageBindings3 recusados; testes literais incluem cap exato, cap0, overflow e storage/maxWorkgroups insuficientes. Ring/vant seis descritores CPython reais em C64 adotam respectivamente 32.208.112/31.340.760 B modelados, valores iguais em cada semente.

## Disposição

Aceite somente RVI02 contrato estrutural e inventário prospectivo. RVI03 ainda deve demonstrar sessão async e RVS00 seis kernels REAIS em Worker software, capacidade real, sem proxies vivos, prova de readback/cópias/allocation/lifetime e cleanup. RVI04, referência independente RVI01, frozen critic/Adam residente e qualidade; RVI05 ator/refino opcional após gates; RVI06 físico. Qualidade RVI01 permanece ND, nenhuma nova aceitação de MP04/05/06, Auto, stable, EPI ou produção. Nenhum benchmark/tempo ou CI geral verde inferido.
