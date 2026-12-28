# Handoff independente — WP-P13-WG-RVB02-F1-TERMS-SESSION

## Identidade e escopo do candidato

Commit auditado `7c859640c5dd3566c0e1fe29b4d5c1909386d52e`; árvore `2082a2baec9d19accd434f6004fbe59406ac321c`, sobre `a7e12306e127e436fa861444d8e8fce83ec1c9a5` (RVB01 aceito). Os dois caminhos novos são os únicos arquivos modificados relativamente à base; F9 conferiu os blobs remotos e reconstruiu independentemente a árvore exata a partir da base histórica intacta. Nenhum manifesto, oráculo, tolerância, contrato ou caminho histórico foi alterado.

| Arquivo | Bytes | SHA256 | Git blob |
|---|---:|---|---|
| `control_lab/core/optimal_webgpu_rva_actor_terms_session.py` | 25378 | `5c16f20a19a2730b566a57c95768a4d944a6d1c97a7f8dab4b304307bdf5aa06` | `ff10140bb7ea04b7b8994b8662f6eea4332b8c6d` |
| `tests/unit/f1/test_optimal_webgpu_rva_actor_terms_session.py` | 23961 | `1240eedf02311a44f60fa048c0726323b6a211a8f024bd602957b9ec92c08c46` | `8992c791052a8d9960162f5b83f0563eb9b15856` |

## Checklist do Apêndice E

| Item | Critério | Aplicabilidade | Evidência independente F9 | Disposição |
|---:|---|---|---|---|
| 1 | API e contrato | Sim | Sessão privada versionada, Q01 seeds 0/9, B e R+B somente, duas épocas, DTO derivado F6 com pesos absolutos. Entrada p/m/v apenas e uma ordem original por época, sem fornecer teacher/critic ao Worker por Python. | CONFORME |
| 2 | Diagnóstico/proveniência | Sim | Revisão do claim único com tombstone compartilhado R2/R80, autenticação da fonte u40, token/owner/prior/generation, descriptor e ABI 8272 B, testemunho nativo passivo pré/pós. Stale e foreign não invalidam dono correto. | CONFORME |
| 3 | Testes analíticos/estruturais | Sim | Confere partições inclusive caudas62/63, limites de scores/hinge/máscaras/guard, gradiente combinado f32 exato, norma e clock, R ausente em B, preservação de p/m/v no skip incluindo momentos anteriores não nulos; falha retém checkpoint. | CONFORME |
| 4 | Confronto independente | Sim, estrutural | F9 reproduziu reserva e 10 adversários adicionais dos dois seeds (cinco cada). V1 falsificado por gap negativo impossível em inválido e média B acima da fração positiva; V2 recusou todos, preservou caso legal loss positivo e gradiente zero em todos inválidos. Provas numéricas nativas ficam separadas. | CONFORME |
| 5 | Ownership/independência | Sim | Duas novas fontes F1 permitidas, hashes exatos acima. Reuso de helpers aceitos sem modificar os caminhos antigos. Revisão F9 V1 e V2 independente, sem escrita de código produtor. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim, CPython apenas | Literal completo independente em árvore reconstruída; testes históricos de contrato e portabilidade. Nenhuma atestação de hardware, Pyodide ou execução Worker real neste WP. | CONFORME |
| 7 | Schema/migração | Não | Não altera DTO público, migração ou seleção de motores. | N/A |
| 8 | Logs e resultados | Sim | Governance 473/425/33, formato 1982 blocos legados em 141 arquivos e 493 estritos, pytest288/288 (94 novos e 194 históricos), 19,32 s; dez adversários F9 adicionais e prova da árvore. | CONFORME |
| 9 | Experimental | Sim | Reserva algébrica explicitamente modelada, não consumo físico. Sem inferência de desempenho, qualidade ou promoção de produto/Auto. | CONFORME |
| 10 | Limitações/falhas | Sim | Unresolved guard recusa antes de promover; fonte, witness e ordem congelados; último epoch staged até seal. Testes são estruturais e não atestam execução de kernel nem valor/gradiente/Adam calculados pela GPU; F9 independente nos gates futuros. | CONFORME |

## Reconciliação do contrato e da reserva

A proposta prospectiva F1/F7 foi conferida independentemente antes da implementação. Fonte fixa 71.437.752 B, handoff incluindo buffers, staging e host 2.504.456/2.504.696 B, inventário ator lean 296.292/296.332 B e audit 2.946.660/2.948.044 B nos seeds0/9. Audit e map contêm cada um 1.325.184/1.325.856 B, reutilizados por época, sem retenção das testemunhas brutas. Pacote 6×338 FP32 (p/m/v, último gradiente combinado, R e B), 40 palavras de progresso tipadas, 8272 B; audit por linha 168 palavras e 3066 por minibatch. Os totais modelados independentes são lean 79.914.264/79.914.744 B e audit 95.816.472/95.825.016 B, pior margem 4.838.280 B abaixo de 96 MiB, incluindo fonte simultânea, handoff, buffers, staging, mirrors e envelope host. Admissão e testes cap−1/limites precedem a alocação do novo caminho. A contagem real de recursos nativos e eventual mudança de inventário exigem gates posteriores, não se confundem com este modelo algébrico.

As duas origens autenticadas têm 1534/1535 linhas ativas, 24 minibatches por época com caudas62/63 e máximo 48 updates Adam. O parser preserva contadores de válidos/inválidos, terminal, sinais de gap, diagnóstico near-hinge, resolução ou recusa guard, além de termos R/B independentes. A igualdade e sinal de hinge são estritos, near-hinge não é zona morta. Linhas inválidas q=1/du=0 podem contribuir com perda positiva ao denominador completo, nunca gap negativo; origens terminais q=0 não podem gap positivo. A perda B não pode ultrapassar a fração de gaps positivos. O gradiente combinado tem identidade FP32 e única atualização Adam por minibatch, admitindo cancelamento de termos não nulos. O segundo epoch fica em staging até selar fonte/teacher próprios inalterados; nenhuma promoção em interrupção, perda do dispositivo, source fechado ou alterado, erro, witness ou ticket inválido. Nenhum dado é baixado/reinjetado no treino pelo contrato. Verificação matemática de p/m/v, valores e gradientes nativos cabe à F9 posterior.

## Verificação literal independente e V2

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_actor_terms_session.py tests/unit/f1/test_optimal_webgpu_rva_r80_session.py tests/unit/f1/test_optimal_webgpu_rva_compose_session.py tests/unit/f1/test_optimal_webgpu_rva_session.py tests/unit/f1/test_rva_historical_portability.py
```

V1 literal passou 284/284, mas dois contraexemplos F9 de contadores/hinge inconsistentes foram aceitos pelo parser, logo não foi aprovado. V2 acrescentou apenas as desigualdades determinísticas (epoch e tail) e testes: gap negativo ≤ válidos (incl. tail), gap positivo ≤ linhas menos origens terminais, média B ≤ fração positiva dentro do envelope de arredondamento herdado. A F9 reexecutou os adversários por seed0/9 isoladamente: todos inválidos com negativo, tail inválido com negativo, média epoch acima da fração positiva, média tail acima da fração positiva, positivos incompatíveis com origens terminais. As dez entradas impossíveis foram recusadas. O controle positivo de perda B não nula em todos inválidos, sem gradiente, passou nos dois seeds. O teste novo de cancelamento combinado com momentos anteriores não nulos passou. Literal V2 F9: governance 473/425/33, formato 493 estritos/1982 blocos legados, pytest288/288 em 19,32 s (94 novos e 194 históricos). Os pacotes sintéticos não representam observações de treinamento nem medições de dispositivo.

## 5. Parecer F9

- Revisor independente: F9 (integração e QA).
- Commit SHA auditado: `7c859640c5dd3566c0e1fe29b4d5c1909386d52e`.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_Q01_RB_composed_session_contract_reservation_atomic_structural_cpython_only_no_native_or_quality`.

Aceite restrito ao contrato estrutural F1. Não confere aceite a RVB03–06 ou RVC01, não atesta execução de kernel/Worker, paridade nativa, qualidade, aceleração ou Automático. C/D/E, GPI, EPI/MEPI, stable e produto público permanecem intocados. Próximo pacote da trilha: RVB03.
