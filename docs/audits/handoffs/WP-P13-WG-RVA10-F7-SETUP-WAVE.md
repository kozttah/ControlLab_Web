# Parecer independente F9 — WP-P13-WG-RVA10-F7-SETUP-WAVE

Candidato remoto exato analisado apenas no escopo de engenharia estrutural do opener privado Q01.

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | Sim | Opt-in experimentalSetup serial/width2 restrito ao perfil privado mobile Q01 u40 e seeds 0/9/17/7/23/41; modo ausente serial original. | CONFORME |
| 2 | Status e proveniência | Sim | Perfil de 18 marcas finitas e ordenadas, imutáveis no retorno; sem alterar status de treino ou claims de desempenho. | CONFORME |
| 3 | Testes | Sim | 162/162 testes Node WebGPU (mock), TypeScript aprovado, inversão independente dos sete caminhos. | CONFORME |
| 4 | Revisão independente | Sim | Publicação do grupo completo somente após waves, allSettled das esperas limitadas, check antes e após; falha/cancel suprime próximo grupo. | CONFORME |
| 5 | Ownership | Sim | Nove caminhos F7 autorizados; sete inversões por spans e hashes preservam fusão e R80/R2. | CONFORME |
| 6 | Worker/build | Sim estrutural | Literal Node 162/162, governance e typecheck; ordinary E build step7 complete/success no SHA exato. | CONFORME |
| 7 | Schema/lifecycle | Sim | Device único, buffers21, no compute, erro/cancel/close sem nova wave ou sessão parcial no mock. | CONFORME |
| 8 | Evidência | Sim | Nove blobs remotos iguais ao candidato, SHA/tree exatos e commits históricos. | CONFORME |
| 9 | Classificação | Sim | Engenharia estrutural, sem compilação WGSL realmente executada neste gate. | CONFORME |
| 10 | Limitações | Sim | RVA11 native opening-only independente, first-work/lazy compiler e físico ainda ND; não promover Auto. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: bd0d569881f8be9421aa152a1c657911ba6ffdf9
- Tree auditada: 96d22f8e85188e17cc529c0248571925a75c3c4c
- Data (UTC): 2026-12-28
- Veredito F9: accepted
- Escopo: abertura privada Q01 u40 serial/width2 engineering structural only; sem execução nativa/software WebGPU, sem tempo de treino, qualidade, hardware, PH04, Auto, produto, stable ou EPI/MEPI.

State blob f59a2591ea4a4e0f856cee141ce3eaad82ff798e; adendo blob195feb3d94d3ab1adc0f2dd9149903c1ab5e236e; R09 source manifest remains 7c5ffa49fbfdbf1b3f641289755d7f51e52aa24851a08460065d2d975798b69c.

Nove arquivos fonte/test remotos exatos:
- `web/worker/optimal_webgpu_rvi_selective_train.ts`: SHA256 `a5a340d53b13af38b8d8cebc9faead2df10083aec0f2c05d51cdd51712f192e0`, blob `fd11b1344363e718b0d085862f4fe5be02ea54da`, 42821 B.
- `web/worker/optimal_webgpu_rvi_selective_train_session.ts`: SHA256 `dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46`, blob `d1cdf759574d6e0ce2cb397df4edd404fee2dde8`, 28064 B.
- `web/worker/optimal_webgpu_rvi_physical_session.ts`: SHA256 `8e83c7443f29d16c8e771b3c23de8579ef765fe3513b36b6a00a5d3b5dc5a2ee`, blob `34fcc728131fc1aa50f11c1a79119b5661c0439e`, 15639 B.
- `tests/unit/f7/webgpu_rvi_physical_session.test.ts`: SHA256 `798b675ec11bfb3910da3a06ca94ea58e1e0058468cf8f09edc5f932898a7cae`, blob `d4e45d86424836fc5e5327fc969fe5d0233ec910`, 32105 B.
- `tests/unit/f7/webgpu_actor_r_session.test.ts`: SHA256 `3bc5ea04eb7cd0d33353d9110e29abb882ed7321857d2779824153e49e70b935`, blob `0005076b61eebac1ec23026cbf34b49126c84746`, 41704 B.
- `tests/unit/f7/webgpu_actor_r80_session.test.ts`: SHA256 `13c2c4a546001ad56a247efe4f9eb7d7de699e7ebd860124de59522de696fd0e`, blob `e9c44b6136f29b78857bab6f341ab0860ca1cdb3`, 35051 B.
- `tests/unit/f7/webgpu_actor_r_fused.test.ts`: SHA256 `e9acb2f7e7419f6d4fd59d52638aea9e9a32ac4809d9f9edef4ff8b93852f2e0`, blob `85c8492ee3c0f307601e2e89f2e10b0884329da2`, 21309 B.
- `web/worker/optimal_webgpu_compile_wave.ts`: SHA256 `335b6e90ff021aa3ca7f3167c580f0f6d11af56a32ed0188328a565b55d4cb0d`, blob `32b1a9b4c1425d8b149e2d1c6ad60aa7d51e200e`, 1748 B.
- `tests/unit/f7/webgpu_rvi_setup_wave.test.ts`: SHA256 `de76cc9eb405414c4898d06c913a4a74b5c89045a93fc9987478b572bde85208`, blob `fe146b470d8a3eaa8dc2d99c6d3a4f698f18d94c`, 28016 B.

F9 rodou independentemente todas as 15 suítes webgpu*.test.ts, 162/162 aprovados; npm typecheck aprovado. O literal congelado na linha RVA10 enumera os mesmos quinze arquivos, não amplia os testes ou escopo. F9 recuperou em Python os bytes históricos dos sete caminhos com SHA e spans bottom-up e igualdade dos bytes à base da fusão; sidecar SHA256 4dd90069f334d58bba3da5dff7b3783ad64a546683d20771d5e979e3e6a8ce7b. A execução literal do Maestro 162/162, TSC e governança466/421/33 também passou. Confirmação da build: ordinary push run 52205153861, E job 161435830025, step7 Build complete static release, independent GitHub job step check status completed/conclusion success; step8 in progress, no global CI PASS claimed. Build literal npm --prefix web run build.

Revisão da lógica: compileWaves inicia no máximo duas promessas por wave, aguarda allSettled das esperas já limitadas pelo prazo e cancelamento do owner, não publica resultados de nenhuma wave até que todo grupo tenha sucesso, e publica na ordem do roster. Uma chamada nativa tardia pode se completar após cancelamento/destroy mas a espera da aplicação já rejeitou, não inicia wave seguinte e não publica sessão. Kernel compila módulo-info três e pipelines quatro; trainer seis module-info+pipeline jobs agrupados, sem concorrência entre kernel e trainer. Mesmas strings WGSL, bind layouts, uploads, 21 buffers e reserva, nenhum novo dispatch/encoder/map/checkpoint e nenhum treinamento no opener. Invariante de proxies e device único preservadas; encerramento destrói buffers, fecha token da fonte. Timeout da abertura e demais operações permanecem dentro do envelope antigo, os mocks exercitam erro de compile-info, erro posterior de pipeline, cancel e late settlement. Modo ausente percorre branch serial antiga sem timing, explicit serial/width2 têm marcas iguais. Peak compiler memory não medido. Não afirmar que duas promessas outstanding significam duas compilações concorrentes no driver.

RVA09 anterior é isolado e continua preso à sua source/tree; sem edição de seus arquivos de harness ou aceites antigos neste candidato. RVA11 foi estruturado separadamente como opening-only: cinco pares alternados fresh serial/width2, mapa de promises e 18 marcas, zero compute; apenas prospectivo e não executado. Não confundir mock 162/162 com driver, GPU físico, tempo de trabalho real, qualidade ou Auto.
