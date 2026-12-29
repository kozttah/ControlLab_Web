# Handoff independente F9 — WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE

Pré-registro A2 aprovado prospectivamente antes da execução, candidato `3d94d6770dfc8965c85f7026d80302c7022a94a5`, tree `f556b6f4db409d0d08d56644363eb2781a4a2f3e`, manifesto `0a469f619bd348370466812a7582d56fe326e52ea531f83e70dbd9e9460d79b8` (334 pins). Source gate verificou toda a cadeia histórica e a row pendente. Sem alteração dos fixtures, comparador A1, critérios, tolerâncias ou worker; apenas correção localizada das duas seams C já aceita em RVC05A. 30 shaders reversíveis, 105 intactos. 9/9 testes offline, 204/204 Node, TypeScript, governança/strict/Ruff, wheel e build Rust/WASM/49 assets.

Run único [52438541827](https://github.com/kozttah/ControlLab_Web/actions/runs/52438541827), job 162215554519 SUCCESS, artifact 18108844401 SHA256 `fb6346ae456c6914d1df299ee0f18326fdb8bdcb5a9082cdf00074c5b89b9a57`, receipt SHA256 `8937128aa29094772d56ee09a2bb2a2b8157ccbd5b2bbec378ecefdc1faf1e64`; F9 executou checker literal offline exit 0 e confirmou checkout limpo. 15/15 células, 2.297/2.297 visitas, 88 guardas, 11 recusas de falha esperadas, dois vazios e um numerical_uncertain previsto. Max DS 4,773959005888173e-15, gradiente 1,0518853227337033e-7, raw64 9,624210847325454e-6, represented64 9,599976292795631e-6, ordered32 9,5367431640625e-6, FD stock suave 7,969707185861985e-11. 1.260 dispatches, 15 maps/submits, 120 cópias, 255 buffers alocados/destruídos, 15 devices destruídos, 0 erros. [Relatório F9](../FASE_13_WEBGPU_RVC_COMPONENT_A2_ACEITE.md) detalha limites e evidência.

## Checklist F9 — Apêndice E

| Item | Evidência independente | Parecer |
|---:|---|---|
| 1 | ABI privado C/RBC e mesmos consumidores e snapshots; 2.297 visitas originais. | Conforme |
| 2 | Identidade de fonte, runtime, contagens e trace; receipt sanitizado, motivos de recusa exatos. | Conforme |
| 3 | Fixtures e comparador A1 originais, correção tanh analiticamente validada em D2; 9 testes offline. | Conforme |
| 4 | Oráculos independentes raw64/represented64/ordered32/stock e local same-snapshot; FD suave, 88 guardas, DS e VJP dentro dos critérios originais. | Conforme |
| 5 | F9 alterou apenas wrapper/pins/pré-registro, sem fixture/tolerância/código científico; source gate 334 pins, 30 shaders reversíveis, 105 idênticos; A1 ND e D2 preservados. | Conforme |
| 6 | Dedicated Worker Chromium/SwiftShader e checker CPU offline, Node/typecheck/build e WASM. Sem alegação hardware ou produto. | Conforme ao escopo |
| 7 | Sem schema público, migração ou nova API de usuário. | N/A |
| 8 | Literal gate SUCCESS, ZIP/receipt hashes verificados, trace/counters e erro numérico conferidos. Sem benchmark físico. | Conforme |
| 9 | Experimental privado, sem Auto, treinamento, desempenho, qualidade longa ou promoção de produto. | Conforme |
| 10 | Falhas resource_limit/cancelled/invalid_readback/device_lost/closed recusadas, 255 buffers e 15 devices destruídos; guard_uncertain esperado e histórico negativo preservados. | Conforme |

## Resultado e escopo
- Revisor independente: F9.
- Commit SHA auditado: `3d94d6770dfc8965c85f7026d80302c7022a94a5`.
- Data (UTC): 2026-12-29.
- Parecer F9: accepted.
- Escopo: `private_c_rbc_detached_component_15_cells_2297_visits_software_worker_no_training_hardware_speed_quality_auto`.
- Aceite exclusivamente WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE, A1 ND permanece, RVC05A D2 aceito preservado. Nenhuma execução adicional pela F9; não autoriza novo WP, treinamento, hardware, desempenho, Auto, produto, stable, EPI/MEPI, GPI ou dados de dispositivo pessoal.
