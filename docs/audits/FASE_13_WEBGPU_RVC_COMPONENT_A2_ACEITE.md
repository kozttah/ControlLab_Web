# RVC05 A2 — validação independente integral do componente C/RBC

**Data UTC:** 2026-12-29. **WP:** WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE. **Parecer F9: accepted**, exclusivamente para o gate de componentes isolados em software; não qualifica treinamento residente, hardware, desempenho, produto ou Auto.

## Identidade e cadeia histórica
- Candidato remoto detached limpo `3d94d6770dfc8965c85f7026d80302c7022a94a5`, tree `f556b6f4db409d0d08d56644363eb2781a4a2f3e`, manifesto `0a469f619bd348370466812a7582d56fe326e52ea531f83e70dbd9e9460d79b8`, 334 pins. Source gate completo confirmou cadeia D2 `fb89c9b9b944066e4836fbcc0c95d98f0101f00ade69e0d67eac4ba041c51ba4`, A1 `3a01c4f860a0c99827bf3bafc813503adbaee35f2de11438ba1bfaa97688e962`, histórico [18,8,10,11,7] e row prospectiva. Pré-registro: [A2](FASE_13_WEBGPU_RVC_COMPONENT_A2_PRE_REGISTRO.md).
- GO estrutural anterior: 9/9 testes offline (duas vezes), 204/204 Node, TypeScript, governança 435/480/33, strict 530, Ruff, build Rust 1.100.1 e wheel/WASM/49 ativos. 30 shaders das duas seams C corrigidas reversíveis aos bytes A1; 105 idênticos. Fixture, comparador, worker e demais bundles A1 intactos. D2 aceito, A1 ND permanece histórico.
- Execução única autorizada GitHub Actions [52438541827](https://github.com/kozttah/ControlLab_Web/actions/runs/52438541827), job software 162215554519, attempt 1: SUCCESS, inclusive gate literal e upload. Artefato 18108844401 (6.250 B), SHA256 `fb6346ae456c6914d1df299ee0f18326fdb8bdcb5a9082cdf00074c5b89b9a57`, igual ao digest oficial. Apenas receipt.json (45.948 B; SHA256 `8937128aa29094772d56ee09a2bb2a2b8157ccbd5b2bbec378ecefdc1faf1e64`) e status.json (SHA256 `65848e16755d09d7d01aa06ea1caedbc167293d899b2adfd1ac540429b79f04e`).
- F9 baixou ZIP via integração, verificou digest, conferiu o receipt e executou literalmente `RVC_COMPONENT_RECEIPT=<receipt> timeout 120s python -B tests/performance/webgpu_rvc_component_native/full_a2/entry.py check` usando o ambiente Python existente com dependências do projeto, candidato e variáveis exatos; **exit 0** e checkout limpo ao fim. Primeira chamada local com Python sem pytest foi inconclusiva de ambiente; repetição somente do checker offline com venv, sem executar browser ou native novamente. Status complete, success=true, hardware/training/qualified=false; Dedicated Worker Chromium 151.0.7922.34/software SwiftShader. Fixture sintética SHA `9d3b198f51c363dbc58e690796382cec25eb6c5896c9bc0435d510389edfc064`.

## Roster e comparação
15/15 registros, 2.297/2.297 visitas. Dois vazios esperados (empty_C, empty_RBC) e uma incerteza numérica esperada (guard_uncertain_+0, 16 visitas, 4 guardas): resultado correto de recusa, não sucesso de controle. 11 recusas de falhas esperadas confirmadas: 4 resource_limit, 2 cancelled, 3 invalid_readback, 1 device_lost, 1 closed. Caso guard_h_+1 recuperado em D2 reproduziu digest `c4e0a0219488eca60de918ba0aa413d61494c71b35df27976d4a478bec16863e`, 16 visitas/16 guardas, erro DS 0, erros de trajetória 0 nas três referências e gradiente 1,827667764310245e-12. Demais guardas h−, k± e zero: 16 visitas cada. Asymmetric_RBC e flip_RBC preservam digest idêntico e diferem somente no upload de origens, como requerido; FD suave com dois componentes, erro máximo 7,969707185861985e-11. O checker compara roster/contagens exatos, motivos de recusa, hashes, flags e critérios de referência originais, e verifica o oráculo stock independentemente; os dados brutos foram comparados pelo runner e não fazem parte do receipt.

| Métrica máxima | A2 | Limite do checker original |
| --- | ---: | ---: |
| DS híbrido (88 guardas) | 4,773959005888173e-15 | 1e-9 |
| Gradiente | 1,0518853227337033e-7 | 2e-4 |
| Trajetória raw64 | 9,624210847325454e-6 | 2e-4 |
| Trajetória represented64 | 9,599976292795631e-6 | 2e-4 |
| Trajetória ordered32 | 9,5367431640625e-6 | 2e-4 |
| FD stock suave | 7,969707185861985e-11 | 1e-8 |

O receipt registra por célula 84 dispatches, 9 pipelines, 6 writes, 8 cópias D2D, um map e um submit, 17 buffers, zero erros uncaptured. Agregados: 1.260 dispatches; 90 writes/110.480 B; 120 cópias; 15 maps/26.841.720 B; 15 submits; 18 encoders; 255 buffers alocados e destruídos; 15 devices destruídos. Todos os traces e writes comparados contra o esperado pelo checker, com máximo modelado 24.161.384 B abaixo de 96 MiB (não memória física medida). Destruição, falhas, término, ordenação, denominador, guards, continuidade e snapshots avaliados segundo critérios A1. Sem otimização Adam/treinamento, sem promoção de motor.

## Decisão
Todos os critérios prospectivos de RVC05 satisfeitos; **accepted** somente para componente isolado C/RBC detached, 15 casos sintéticos, software Worker. O Maestro pode promover exclusivamente WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE a ACCEPTED_BY_F9, assessed_commit candidato acima, scope `private_c_rbc_detached_component_15_cells_2297_visits_software_worker_no_training_hardware_speed_quality_auto`. RVC05A D2 permanece aceito e A1 ND histórico. Não altera código, stable, EPI/MEPI, GPI, Auto, interface ou resultado de dispositivos pessoais; no próximo WP requer decisão independente do coordenador. Nenhum dado de dispositivo pessoal consultado/publicado.
