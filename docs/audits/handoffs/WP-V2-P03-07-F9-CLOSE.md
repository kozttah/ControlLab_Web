# WP-V2-P03-07-F9-CLOSE · Robustez MIMO na prévia 2.0

Escopo: fechar a fase 3 da prévia, sem promoção nem modificação da edição 1.x.

- Produto auditado: [PR #5](https://github.com/kozttah/ControlLab_Web/pull/5), fonte `f094d58deb6b4489f1ed9db12baca95fff641929` e [CI original](https://github.com/kozttah/ControlLab_Web/actions/runs/49097860638); seis aceites registrados sem alteração de produto, com [novo CI verde](https://github.com/kozttah/ControlLab_Web/actions/runs/49100030543). Integração: [`7c127b2e8b464f136afd503d1d75dc8317529ff4`](https://github.com/kozttah/ControlLab_Web/commit/7c127b2e8b464f136afd503d1d75dc8317529ff4).
- [CI após integrar](https://github.com/kozttah/ControlLab_Web/actions/runs/49102659687/attempts/2): oito jobs verdes. A primeira tentativa falhou no teste de memória do Controle Ótimo de perfil de 390 px por colher 2 amostras em vez de 3, sem ultrapassar o limite nas amostras coletadas. O gate passou na segunda tentativa sem mudança do código, limiar ou teste.
- [Publicação da prévia](https://github.com/kozttah/ControlLab_Web/actions/runs/49105820534) e [índice de canais](https://kozttah.github.io/ControlLab_Web/pages-channels.json) conferidos. SHA-256 dos manifestos baixados: prévia `10ae129052d00e388241a226da1ee0d740d21e3449fa249e697aa58e93805ae5`; estável `2bc6a2f928f16cf415c0e199dc6795f98f42a57850e3e0d138eea0eef2991f4d`, origem `42a0811792c3f160f73b42e14dbf6de52f88e591`. Os dois hashes coincidem com o índice.
- Na [prévia pública](https://kozttah.github.io/ControlLab_Web/preview/), o exemplo 2×2 correu com as três topologias. Para multiplicativa na entrada, W=0,30 e K=I, os limites inferiores certificados de raio foram 5,655490 (cheio) e 5,833118 (diagonal). A síntese com incerteza diagonal multiplicativa na saída mostrou cota nominal 1,000006 e cota conjunta da iteração D–K constante 0,870033. As duas métricas se referem a mapas e escalas diferentes.
- README e índice referenciam nota técnica e suplemento [Markdown](../../manual/Suplemento_Robustez_MIMO_2.0.md)/[PDF](../../manual/Suplemento_Robustez_MIMO_2.0.pdf). Wiki na revisão `ce85a3ebc9a5f0d7b5b49d04595db977babac73a`: [Home](https://github.com/kozttah/ControlLab_Web/wiki), [Manual didático](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico) e [Documentos diretores](https://github.com/kozttah/ControlLab_Web/wiki/Documentos-diretores).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Escopo LTI contínuo, topologias, classes de Δ e [contrato MIMO v1](../../../contracts/operations/mimo.uncertainty.v1.md) conferidos. |
| 2. | Evidência de entrada/saída, versão, proveniência e rejeições tipadas no teste RPC e parecer WP04. |
| 3. | Oráculos físicos e algébricos independentes; nominal e incerteza distintos antes do fechamento. |
| 4. | Testemunhos F9 de ressonância estreita, erro de fechamento/realização e conversão de TF testados; sem reprodução dos falsos positivos no candidato final. |
| 5. | CI A–G verde no PR e no SHA integrado, com oráculos e limites intactos. |
| 6. | Pyodide em Chromium e Firefox e jornada responsiva 390/1180 px; análise e síntese reproduzidas no domínio público. |
| 7. | Formato RPC não quebrado, .ctrlab passivo com reabertura isolada e novo cálculo, sem LQR. |
| 8. | Fixture 2×2 reproduzível, dimensões e limites operacionais explícitos, até quatro canais e 36 estados da planta com peso no recorte entregue. |
| 9. | Worker mostra progresso e recupera após cancelamento; D–K constante é experimental, e a cota final é verificada separadamente. |
| 10. | README, índice, suplemento e Wiki sincronizados; manifesto e interface pública conferidos sem alterar stable. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: 7c127b2e8b464f136afd503d1d75dc8317529ff4.
- Data (UTC): 2026-12-13.
- Veredito F9: accepted.
