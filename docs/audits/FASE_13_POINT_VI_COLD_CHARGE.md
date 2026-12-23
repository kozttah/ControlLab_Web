# Fase 13 — VI com LQR terminal: primeira RPC a frio e carga agregada

**Parecer F9 independente, 23/12/2026.** Diagnóstico [51314951458](https://github.com/kozttah/ControlLab_Web/actions/runs/51314951458), tentativa 1, head `385a259bf3bb9f8218b9d1acd4fbd3a3d7210286`. Ambos jobs concluíram com sucesso, IDs 158523409237 (GN off), 158523409725 (GN on), incluindo 94 falsificadores, execução e verificação final do release. Workflow SHA256 `2b80aaa572e1ebb9dcd930ab102e0fb1f994d8f44e2dd6b9d18ec5d4f830e314` (blob `0fd3b73c4d81330c74f3b3f79ec44d3cbd738dcc`), helper SHA256 `f23cd96c6c5c155a63f6e2cbd5d21126f7db15939064e686abd2d59f20f1ef89`. Fonte `8936518743dafa0525017647e3e88e8e3d97c7c4`, árvore `3464f55a8d61c7fabc8c7f1c773ee8f8324a82d0`, manifesto SHA256 `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361` (48 ativos únicos), Chromium 151.0.7922.34.

| Perfil | Artefato | ZIP bytes | ZIP SHA256 | Recibo SHA256 |
|---|---:|---:|---|---|
| GN off | 17655431875 | 6924 | `f02bc8e46f69c5a6f0a494748b8f097341c49154b3dac3b56181634a95f773ec` | `515a10f904d7f8ca08427566397342e27bee90c6dd6c765939e8ad995290da26` |
| GN on | 17656305030 | 7019 | `a1a5107561bdf3edf1efdceac318df9639bcfdbfb9b8bd9bbe367035fa3391ab` | `bdf1525531bfd53fdf997195b55dadfbee12ab285078d4d867aec939303c7e91` |

ZIPs conferidos quanto a SHA256, tamanho, CRC e quatro membros exatos (`checkpoint.json`, `success/{receipt.json,release-manifest.json,pin.json}`). Pin comum SHA256 `f7b84112787c0ac08bd0547056aa09b3da2c144e111e1fb01855a9685082196f`. DTOs originais Current9 V6 (SHA256): off `5b5c56cc1ab5ba03dd95c19a3eda20afcfac68c6f93bc239ef044141852ff944`, on `6d04206d2b53bf822fbcb2a3c4c83b9573788063ac6b66a9c2e382b0339e1379`. Reexecutei `validate_public_receipt` com allowlist e hashes DTO recomputados do produtor fixado. Não reabri dado bruto ou log privado. Cinco pares alternados em cada configuração (10/10 válidos), 20 braços/folhas exclusivas, 20 primeiras RPCs reais, 100 observações de memória; ciência de cada par comparada no produtor, proveniência validada pelo verificador. Zero pressão/swap observados, vazio natural e remoção comprovados, sem limpeza forçada. Contadores mínimos Rust domínio/terminal/RK4 retido: 2112/6760/1872 (off), 2334/12755/2094 (on), positivos simultaneamente na operação principal; Python sem crédito Rust/bridge. Linhas VI compostas 2112/2334; adjunto elipsoide host 240 em ambos, GN escalar host 0/264. Cópias de ponte Rust exatamente 2.424.000/2.695.800 bytes por braço (IQR zero), tempo de ponte mediano 7100/6100 µs, IQR 1400/700 µs (não tempo integral de kernel).

## Tempo separado por fronteira

Cada braço inicia browser/processo/folha novos, sem operação de aquecimento. Setup inclui verificação dos ativos, servidor, browser, página e inicialização Worker, excluindo atestação anterior à fixture; init é subconjunto de setup. Primeira RPC é cronômetro `performance.now()` em torno de `app.client.execute`, não tempo de kernel. Setup+RPC é soma dessas duas janelas, não tempo de vida total: exclui esperas de handshake, captura e teardown. Razões Python/Rust são medianas dos cinco quocientes pareados, IQR = Q3−Q1 (quartis inclusivos); não quociente de medianas.

| GN | Janela | Mediana razão | IQR | Mín–máx | Medianas P/R (s) |
|---|---|---:|---:|---|---|
| off | init | 1,006575 | 0,038605 | 0,989906–1,046422 | 4,9602/4,9278 |
| off | setup | 1,032660 | 0,031424 | 0,996307–1,558660 | 5,756398/5,610724 |
| off | RPC | 3,251692 | 0,061283 | 3,208617–3,321507 | 3,1644/0,9563 |
| off | setup+RPC | 1,351291 | 0,030639 | 1,329100–1,803130 | 8,824798/6,563424 |
| on | init | 0,992272 | 0,028087 | 0,929358–1,054073 | 4,6611/4,6974 |
| on | setup | 0,986720 | 0,057513 | 0,952995–1,099910 | 5,466465/5,385110 |
| on | RPC | 1,465517 | 0,156138 | 1,355908–1,542000 | 3,5466/2,4888 |
| on | setup+RPC | 1,135529 | 0,088557 | 1,084277–1,234425 | 9,028626/7,847810 |

## Carga agregada isolada

Pico lifetime cgroup v2 exclusivo, sem reset; inclui benchmark Python, servidor, driver, browser e Worker, startup, primeira RPC, captura e teardown. Cache SO não controlado; não é pico RPC/Wasm/browser-only nem RSS/PSS (ND). Pico observado após saída natural, antes da remoção. Razão de memória Rust/Python pareada.

| GN | Mediana pico P/R (bytes) | Mediana P/R (MiB) | IQR P/R (MiB) | Faixa P/R (MiB) | Mediana razão R/P | IQR razão | Faixa razão |
|---|---|---|---|---|---:|---:|---|
| off | 1093640192/1096142848 | 1042,9766/1045,3633 | 2,8594/12,8555 | 1042,4258–1084,2969 / 1043,6914–1058,1094 | 1,001960 | 0,004238 | 0,975848–1,013859 |
| on | 1095090176/1111027712 | 1044,3594/1059,5586 | 5,4063/16,7148 | 1042,2891–1081,9219 / 1044,0000–1061,5469 | 1,011165 | 0,014974 | 0,965704–1,018461 |

## Limites e disposição

Não misturar séries. [Full45 aquecido](FASE_13_COV15_POINT_FINAL.md) para esses dois críticos deu 7,714783× e 1,731416×; [cgroup aquecido](FASE_13_CGROUP_MESHLESS_POINT.md) deu razões agregadas pareadas 1,003576 e 1,001758. O presente GN off supera 1,5× em todas as cinco primeiras RPCs, mas a mediana setup+RPC é inferior a 1,5×. GN on tem mediana primeira RPC inferior a 1,5× (somente duas das cinco acima), e setup+RPC também abaixo. A evidência melhora a caracterização de regime para as células exatas, não qualifica automaticamente um fluxo frio, um método inteiro, outro hardware/DTO ou o VANT completo. O roteador não possui prova da identidade de ambiente nessas medições para aplicar uma promoção. Preservar política existente até uma decisão por perfil, não transformar memória agregada em RSS/PSS nem afirmar retenção/mobile. Sem promoção, aceite COV15/MAX, alteração de produto ou stable. Não repetir às cegas.
