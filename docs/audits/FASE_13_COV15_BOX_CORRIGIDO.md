# Fase 13 — Adendo de auditoria COV15: campanha BOX corrigida

**Parecer F9: PASS para a campanha funcional e de desempenho aquecido BOX, no Chromium real.** Este resultado autoriza prosseguir para o diagnóstico VANT separado; não constitui aceite do fechamento COV15, da extensão MAX, da publicação corrente ou de alteração do Automático.

## Identidade e escopo

- Execução [51142215672](https://github.com/kozttah/ControlLab_Web/actions/runs/51142215672), conclusão SUCCESS; artefato 17584520934, ZIP de 26.611 bytes, SHA-256 `56987a2a5ec57296dd18e8e809b84ccdf3de3a17bb660d4b607a5205b37d67c9`.
- Candidata efetivamente executada `b924dfb9cde494d597084d3faf3453b68893af2e`, árvore `172f0874e309bff4de3ab5427480848572cfaea8`; produto de referência `5223f290a2a78944405c8a00132de406ae41ac83`, manifesto de 48 ativos `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361`.
- Pré-requisito funcional independente: run 51132373958, 132 testes, recibo SHA-256 `175da0a93c60cfb2e7f24531aea34c73299c723c5d4b793c7a62f51415dd3e48`.
- Chromium 151.0.7922.34; 28 casos JUnit sanitizados, sem falhas, erros ou skips. SHA-256 do conjunto ordenado de pseudônimos `fa4d18ac024b35ff51e002029869885f11ccc2d4bf449c77ec8bada36af62393`.
- As 24 configurações congeladas tiveram cinco pares alternados Python/Rust cada, totalizando 120/120 pares válidos; o comparador e o recibo independente revalidaram paridade científica e proveniência do método principal. Os 24 hashes de DTO foram recalculados a partir dos arquivos exatos e conferidos independentemente. O Automático e as primeiras chamadas por perfil também passaram em paridade, sem alteração de seleção do motor.
- Janela de medição: soma das RPCs de solução ou treinamento (crítico + ator quando aplicável) e diagnóstico separado, conforme o perfil. Ganho = tempo Python / tempo Rust do mesmo par. Mediana, IQR e extremos são calculados sobre os cinco ganhos válidos por perfil, sem misturar campanhas.

| Membro sanitizado | SHA-256 |
|---|---|
| `pin.json` | `0445b86f9b07cb55b7f827463dd0a69477576d2cf28ac1d1df99e883662965ea` |
| `release-manifest.json` | `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361` |
| `gate-status.json` | `957a8a3fbf32b468dc1ec9cba74d20f62542c3c59b2a8bce56304990e5c5960d` |
| `box.xml` | `77c7ec612662b8ceda3d1b43860eb0c7e508169e7cbbebc92a3be5d3f2009583` |
| `box-receipt.json` | `af432fc9f005790ea3b487fe44e693ba231b0419b988865f265708f801536820` |

## Preservação da campanha anterior

A campanha [51138196020](https://github.com/kozttah/ControlLab_Web/actions/runs/51138196020), candidata `c5048c6827f0199fd2db18bd2e5fb9b6430386f7` (árvore `0a62e1ec4e65e35d49f2b2c251b5043114356562`), terminou reprovada: 105/120 pares válidos e 15 rejeitados nos três perfis adaptativos (0/5 cada), sem autorização de promoção. O ZIP sanitizado histórico tem 26.727 bytes e SHA-256 `2f82c09542c739196ebcf7ca34eb69a1ee19379c4b77acf9ffc3121e1e7dd933`. O comparador anterior aceitava apenas estados `success`/`warning`, recusando indevidamente a resposta `inconclusive` quando o indicador adaptativo não atingia a tolerância no máximo de dois refinamentos, mas a última política convergida era preservada.

A correção foi exclusivamente no validador de evidência: os três perfis adaptativos específicos aceitam esse resultado somente se o estado da solução é `partial`, o da política é `converged`, a parada é `refinement_limit`, há token válido, níveis 0/1/2 e defeito amostrado acima da tolerância, com os avisos previstos e nenhuma falha de RPC. A paridade numérica e a proveniência continuam obrigatórias. Não se afirma convergência do refinamento nesses casos. A candidata corrigida preserva a mesma configuração, custo, amostras, algoritmos e manifesto do produto. O gate inteiro foi executado novamente. Os números abaixo pertencem somente à campanha corrigida; os 105 pares anteriores não foram combinados, substituídos retroativamente ou usados para escolher resultados convenientes.

## Ganhos por perfil — cinco pares aquecidos válidos

| Perfil | Mediana (×) | IQR (×) | Mín. (×) | Máx. (×) | Pares >1,5× |
|---|---:|---:|---:|---:|---:|
| `uniform-1d` | 1.734 | 0.165 | 1.570 | 2.108 | 5/5 |
| `uniform-2d` | 2.644 | 0.054 | 1.130 | 2.850 | 4/5 |
| `uniform-3d` | 3.715 | 0.103 | 3.357 | 3.950 | 5/5 |
| `uniform-4d` | 4.720 | 0.209 | 4.357 | 5.075 | 5/5 |
| `uniform-5d` | 5.026 | 0.060 | 4.116 | 5.091 | 5/5 |
| `adaptive-local-2d` | 2.047 | 0.132 | 1.359 | 2.193 | 4/5 |
| `adaptive-tensor-1d` | 2.410 | 0.031 | 2.324 | 2.442 | 5/5 |
| `adaptive-tensor-3d` | 3.720 | 0.078 | 3.554 | 3.775 | 5/5 |
| `6d-gpi` | 1.578 | 0.033 | 1.380 | 1.718 | 4/5 |
| `6d-direct_gpi` | 4.206 | 0.033 | 3.997 | 4.253 | 5/5 |
| `6d-harmonic_vi` | 2.490 | 0.236 | 2.244 | 2.540 | 5/5 |
| `12d-gpi` | 3.065 | 0.077 | 2.645 | 3.152 | 5/5 |
| `12d-direct_gpi` | 16.555 | 0.114 | 15.521 | 16.700 | 5/5 |
| `12d-harmonic_vi` | 7.045 | 0.528 | 6.562 | 7.210 | 5/5 |
| `20d-gpi` | 3.287 | 0.100 | 3.046 | 3.345 | 5/5 |
| `20d-direct_gpi` | 15.449 | 0.877 | 14.744 | 15.983 | 5/5 |
| `20d-harmonic_vi` | 13.744 | 0.675 | 12.943 | 13.827 | 5/5 |
| `6d-gpi-gn` | 1.836 | 0.027 | 1.653 | 1.855 | 5/5 |
| `6d-harmonic_vi-gn` | 2.828 | 0.162 | 2.628 | 2.959 | 5/5 |
| `12d-gpi-gn` | 4.178 | 0.067 | 4.090 | 4.262 | 5/5 |
| `12d-harmonic_vi-gn` | 7.427 | 0.073 | 7.145 | 7.638 | 5/5 |
| `20d-gpi-gn` | 4.804 | 0.128 | 4.780 | 5.079 | 5/5 |
| `20d-harmonic_vi-gn` | 13.319 | 0.178 | 12.474 | 13.547 | 5/5 |
| `12d-new-quadratic-vi-gn` | 4.568 | 0.033 | 4.394 | 4.681 | 5/5 |

Os 24 perfis tiveram mediana estritamente superior a 1,5×; 16 atingiram pelo menos 3× e quatro atingiram pelo menos 10×. O Rust foi mais rápido nos 120/120 pares, e 117/120 superaram 1,5×. Os três perfis com um par abaixo de 1,5× foram `uniform-2d`, `adaptive-local-2d` e `6d-gpi`; essa dispersão é importante na futura qualificação por perfil. Resultados da campanha histórica não foram agregados a estes.

## Limitações e próximos gates

Esta é uma medição aquecida do Chromium em execução real, válida exclusivamente para as cargas e a janela cronometradas. A primeira chamada de cada perfil é apenas *profile-cold*, não uma medida de processo frio. RSS/PSS não foram medidos; a campanha não estabelece pico contínuo, custo de partida de processo, memória, desempenho em outras máquinas ou dispositivos, nem qualificação automática. Permanecem as medições separadas VANT, de memória e, quando aplicável, de processo frio e a auditoria final de cobertura. Nenhuma política de seleção do motor foi alterada; o aceite de COV15 e MAX permanece pendente. A CI padrão e o manifesto efetivamente servido precisam ser verificados para qualquer declaração de publicação atual.
