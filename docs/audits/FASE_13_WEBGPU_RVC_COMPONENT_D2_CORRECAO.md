# RVC05A D2 — parecer independente F9 sobre a correção isolada de tanh

**Data UTC:** 2026-12-29. **WP:** WP-P13-WG-RVC05A-F7-C-TANH-SATURATION.
**Parecer F9: accepted**, exclusivamente no escopo da correção localizada C-only
e confirmação real da célula `guard_h_+1` em software.
**RVC05 permanece PENDING, A1 permanece ND.** D2 não é A2, não é reexecução
da bateria de 15 casos e não autoriza composição C/RBC, treinamento, qualidade
longa, hardware, performance, Auto, stable, produto, EPI/MEPI ou GPI.

## Identidade e evidência independente

- Candidato remoto `00309d3668ff649e997965ecf8f3a50ef9c9bd71`, tree `d0343fc8fb7432ee067464726bc988ced3da2282`, manifesto `fb89c9b9b944066e4836fbcc0c95d98f0101f00ade69e0d67eac4ba041c51ba4`.
- F9 verificou checkout remoto detached limpo antes e depois do gate; `source_gate_d2.verify(environment=True)` PASS, 325 pins, D1 310 e A1 299 preservados salvo duas seams reversíveis byte a byte, 273 A5 e histórico [18,8,10,11,7] mantidos. O único novo registro prospectivo está PENDING no candidato, demais registros imutáveis.
- Execução única autorizada GitHub Actions run `52430179809`, job software `162187401153`, attempt 1, terminal SUCCESS. Todas as etapas do job e upload passaram. Não houve rerun pela F9. Artifact `18107285944` ZIP 2.522 B, SHA256 `af8ed1cb4bf5a9ef1c6bb7ea7ebc27afc8f3572b1d4192624d96b9deee19c6ab` idêntico ao digest oficial. Somente receipt.json 4.269 B SHA `fc8355391ed551b8fef53ec2176482acc5d875f1e56263292ac0086654ccf428` e status.json 106 B SHA `3a00570d59e3da5f625483bc0ebfd0dd69a692a6275e37b8b4cfb11a982ae5a3`.
- Status `correction_complete`, success=true, scope `single_cell_correction_not_rvc05_acceptance`, hardware=false, qualified=false, training=false. Receipt inteiro abaixo de 64 KiB, sem payloads brutos.
- Checker independente literal do candidato `RVC_D2_RECEIPT=/tmp/rvc05-d2-receipt/receipt.json timeout 120s python -B tests/performance/webgpu_rvc_component_native/correction/check.py` exit 0 em checkout limpo e identidade ambiental exata, após baixar ZIP pelo GitHub connector. Isso é conferência de receipt e oráculo independente, não nova execução GPU.
- Fixture completa original A1 SHA `9d3b198f51c363dbc58e690796382cec25eb6c5896c9bc0435d510389edfc064`; revisados offline os 135 WGSL (30 revertidos exatamente nos dois shaders C-only, 105 idênticos à A1). Sete hashes bundle D2 conferiram com o PINS; Chromium 151.0.7922.34, Dedicated Worker real, software SwiftShader. Apenas índice 9 foi executado, a derivação reversível do Worker rejeita quaisquer outros índices ou segunda chamada.

## Correção matemática localizada

D1 reproduzira `invalid_readback/count_stop` antes da primeira visita, sticky 1, ctl0=0. Em sonda pós-mapa, o built-in WGSL tanh(-100) não era finito no software testado, embora matematicamente devesse arredondar para -1 em FP32. A sonda isolada não provou a fórmula interna do compilador; não houve mudança em DS/comparador ou tolerâncias.

F7 introduziu um fragmento WGSL compartilhado somente para o rollout C e a reavaliação forward C. Para |raw|≥10 finito, 1−tanh(10)=2/(exp(20)+1)≈4,1223e−9 < 2^-25≈2,9802e−8, metade do espaçamento abaixo de 1 em binary32. Assim devolver o endpoint ±1 é o arredondamento correto; a derivada representada original 1−y² é exatamente zero. Signed zero é preservado; raw não finito não é tornado válido e permanece sujeito aos guards originais; o built-in permanece no interior. Ramos explícitos evitam avaliação antecipada de tanh na saturação. Mapeamento físico assimétrico, preparação, buffers, score, VJP, contagem e matemática de C não são alterados. F9 validou a identidade bitwise do comando e da margem em ambas seams e revisou a prova de reversão exata. R/RB/R80/A5 e produto não foram modificados.

## Resultado real D2

| Métrica do único caso | D1 original | D2 corrigido |
|---|---:|---:|
| Visitas esperadas pela referência | 16 | 16 |
| Visitas efetivas | 0 | **16** |
| Comandos físicos exatos [-1,0] | não produzidos | **16/16** |
| Reeavaliações de y e raw exatos [-1,0] e [-100,0] | não produzidas | **16/16** |
| ctl0 (16 visitas + stop=4/horizonte) | 0 | **1040** |
| Sticky | 1 | **0** |
| Guardas DS verificadas | 0 | **16/16** |
| Erro máximo DS híbrido | não avaliado | **0** (limite 1e-9) |
| Erro máx de estado raw64/represented64/ordered32 | não avaliado | **0 / 0 / 0** |
| Erro máximo gradiente local | não avaliado | **1,827667764310245e-12** |

O gate original A1 foi efetivamente reutilizado **sem editar** o comparador numérico, tolerâncias ou fixtures. Observou cada visita e confirmou ordem, passos/IDs, flags/stop exatos, padding/tail/continuidade, contagem e divisor reais, estados/sucessores/comandos, margens e kink, score e VJP por visita e independente local/trajectória, máscaras originais/raw/represented/híbrida/usada e erro DS 1e-9. Snapshot p/m/v e clocks não mudaram; R/B permanecem intocados. Qualquer falha desses checks recusaria o comando. O raw integral foi comparado no runner e não publicado; é identificado pelo SHA256 `c4e0a0219488eca60de918ba0aa413d61494c71b35df27976d4a478bec16863e`. Independentemente, F9 conferiu a fixture analítica e stock, os resultados agregados, as tolerâncias e o checker. A célula de saturação não é um perfil FD suave: fd_components=0, fd_max_error=0, não-hinge=false, rb_terms=true; nenhuma inferência nova de FD/não-hinge além do seu escopo.

Observer nativo exato: nove pipelines, 84 dispatches (2 rollout/scan + 82 C), um encoder/submit; 17 buffers alocados e 17 destruídos, um device destruído; seis uploads 6.212 B, oito cópias D2D e um mapa 1.789.448 B, zero erros uncaptured. Footprint modelado 3.673.832 B, envelope modelado conservador 24.140.144 B ≤96 MiB; não é consumo físico medido. Trace SHA `a5a3e5ae9987e7f582148a490bafbc22a44ca1534594a91e05f2a624db19ea88`; mesmos contadores, fingerprint de transferências e seis hashes de escrita do primary D1. A sonda separada D1 não é usada em D2, nenhum feedback CPU e nenhum optimizer/Adam.

## Verificação estrutural independente e decisão

Antes do gate, F9 validou localmente o literal estrutural completo: governança 480/434/33; 527 arquivos strict format, 204/204 testes Node, typecheck, wheel/Rust WASM/49 assets; testes D2 3/3, incluindo reversão histórica, fixture/raw64/represented64/ordered32, prova de cutoff f32 e 14 adversários de receipt (célula inválida, raw, contadores, shader histórico, DS excedido, saturação errada, cleanup ou escopo falsos, entre outros). Log estrutural SHA256 `92d468a8ddece7577536fbe36fea7c882da2fc4e90fe23af2937934ba0f375e5`, log D2 offline SHA `00cc68832fd1c42b01b930e90bbee7157778346e083f6b6cf5e8ae4d9f4ea59d`. Job remoto executou novamente as verificações previstas antes do único native e terminou SUCCESS.

D2 sustenta a correção de saturação **no caso que falhara**, sem afrouxar nenhum critério. A combinação de D1 (sonda separada) e D2 (full component) confirma a recuperação do rollout e da reavaliação de tanh no software examinado, não uma universalização da causa em todo hardware. O resto da campanha não foi medido. Recomenda-se, quando o coordenador explicitamente autorizar, pré-registro A2 integral com o mesmo roster, comparador, limites e fonte corrigida; não reusar D2 como aceite da bateria.

O Maestro pode aceitar **somente WP-P13-WG-RVC05A-F7-C-TANH-SATURATION**, assessed_commit acima e scope `private_c_only_tanh_f32_saturation_d2_single_guard_h_plus_1_software_no_rvc05_acceptance_training_hardware`. Não alterar RVC03/RVC04, RVC05, históricos ou dependências. Não publicar padrão de uso, hardware/performance, dados móveis ou produto. RVC05 permanece bloqueador para RVC06. Nenhum novo teste sem autorização.
