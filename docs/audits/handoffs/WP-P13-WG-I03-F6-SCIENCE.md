# Handoff F9 — WP-P13-WG-I03-F6-SCIENCE

**Parecer:** accepted, exclusivamente fundamento científico escalar privado I03 V1. Base 2d42b06f65fe34cf06b24636136800a3f2abaee8, árvore 8a1ba0dd80c9b2c27a4631acde1ce355e6c5463a; candidato ee1847576faaf9ad67358ef95f26a93da239f029, árvore 3d70a9ed0bf3642f476512846228efd005438f41. ADR-WG-P13, I03 em docs/architecture/FASE_13_WEBGPU_INTEGRACAO.md; CL-DIR-001 Apêndice E. F6 autora, F9 independente.

## Arquivos exatos auditados
Caminhos sob control_lab/optimization/optimal_control/:
- harmonic_vi.py, SHA-256 ae52e7d6052e61e3b793fd9ca8b8075d3f1c576739cbe78e3e7914dd42b11a65, blob a38d9de80fba519f277e8bc06939c58582980a5a.
- reverse_objective.py, SHA-256 91cb06aab91a2ffef019a9bccc178c9147d333f1901c96524e272bb5ce4cc890, blob 0d6aa834e0b0d7bdeb762d3c33f8cadf9b805ca0.
- reverse_gpi_rk4.py, SHA-256 c8c2e0d32c50bdf09558f2476e34cbe40b686262dc832bbf546cc18cfd815871, blob 847d1ba38b6ddc1b3adc50ac86203d9141637d28.
- webgpu_mixed_decision.py, SHA-256 f6e0c47dc648359ac5bb06a96c660e784625fab0263077399f324ae77c6fbcab, blob f6ad436b390009d598f6cd82a2c07d004fc487cd.
- tests/unit/f6/test_webgpu_optimal_mixed_decision.py, SHA-256 465a538bf50e84ee27947b9a0f8f320a3e064e159ebd7ff614dc63b255995335, blob 82eb3ab6e3ae9a3e73ee5be09d9e0b85c653bf20.

F9 conferiu independentemente os cinco Git blobs na candidata local, examinou diferenças frente à base I02 e executou governança (367 aceitos, 33 corretivos, 395 WPs) e formatação (Ruff 0.11.13, 1982 blocos de dívida em 141 arquivos, 389 arquivos estritos), ambos aprovados. Pytest em ambiente somente leitura, sem captura/cache: 27/27 testes dedicados, mais 31/31 testes históricos (test_harmonic_batch.py, test_reverse_gpi_rk4.py, test_reverse_gpi_gpi.py, test_reverse_gpi_tape.py), zero falhas. F6 relata adicionalmente 43 regressões e aceitação literal. F9 verificou 50.000 pares de entradas binárias64 aleatórios (incluindo expoentes subnormais e caudas próximas de 1), todos contidos no intervalo; 2.500 escolhas com índices arbitrários, candidatos inválidos e incumbente, das quais 389 certificadas, todas iguais à referência de ordem estrita; demais não certificadas. Não é teste de hardware. Teste de trajetória escalar mantém estados, comandos, custos, admissibilidade e chegada em igualdade exata.

## Demonstração e fronteira
O estado e ação originais permanecem binários64, com passo RK4, classificação de região/alvo, custo e cauda avaliados pelo host. O preview privado fatorado usa o mesmo caminho escalar do adjunto até as entradas g,w; apenas 0 < g <= 1, 0 <= w <= 1 são admitidos pelo certificado. Para cada entrada, vizinhos da projeção f32 formam intervalo checado; o host alarga operações binárias64 usando nextafter (diferença, produto, soma, inverso, produto final), explorando não negatividade e denominador >= 1. Portanto o intervalo refere-se à composição efetiva host, não à precisão de um shader. O retorno externo é somente índice não confiável; f32 não fornece decisões ou valores finais. O vencedor é reproduzido por score escalar completo, incluindo validade, valores finitos e dimensões de dx/du. Um perdedor inválido no adjunto não pode melhorar sobre um vencedor válido provado pelo limite inferior. A seleção exige superioridade estrita sobre incumbente e candidatos anteriores, permitindo igualdade apenas com candidatos posteriores. A ausência de certificação, preview inválido, índice malformado ou vencedor inválido retorna à avaliação integral do grupo. A ordem nominal, bordas por eixo, deduplicação e congelamento da base/direção antes da descida são preservados; sem GN e sem lote. A conclusão pressupõe score e composition determinísticos e confiáveis no host; não aceita limites atestados por terceiros. O contador de avaliações é lógico, não execução efetiva GPU.

A prova não caracteriza erro de RK4, expressão, custo, MLP, gradientes ou classificador executados em FP32, nem certifica o caminho batelado Rust/Python. O arcabouço não acelera os previews host e não há comparação de tempos. Não se pode inferir paridade bit a bit da implementação em lote a partir da coincidência observada. I04 deve validar o caminho produtivo real, inclusive composição, candidato, ordem, VJP, classificação, recurso, cancelamento e referência por estágio, com gate científico adicional se necessário; alternativamente manter a rota desabilitada. Nenhum motor, UI, Automático, EPI ou histórico MAX alterado. I02 permanece fechado para opt-in público.

## Checklist (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | F6/F9 | Opt-in privado escalar de teste; nenhuma mudança na entrada RPC pública. | CONFORME |
| 2 | Status/diagnóstico/proveniência | F6/F9 | Retorno certificado ou fallback integral; contagem lógica explicitada, nenhuma execução GPU creditada. | CONFORME |
| 3 | Testes prévios à otimização | F6/F9 | 27 testes específicos, incluindo intervalo, empate, cancelamento, invalidez e trajetória. | CONFORME |
| 4 | Confronto independente | F6/F9 | 31 regressões independentes; 50.000 pares e 2.500 escolhas adversariais, 389 certificados exatos. | CONFORME |
| 5 | Ownership | F6/F9 | Três arquivos F6 existentes e dois novos; cinco blobs exatos acima; nenhum schema, EPI ou histórico alterado. | CONFORME |
| 6 | CPython/Pyodide | F6/F9 | CPython apenas, teste escalar privado; não há gate de Worker ou Pyodide neste aceite restrito. | CONFORME |
| 7 | Schema/migração | F6/F9 | Sem mudança pública persistida ou migração; I02 mantém gate fechado. | CONFORME |
| 8 | Artefatos | F6/F9 | Candidato e árvore identificados, hashes de arquivos, governança e formatação aprovadas, 58 testes independentes. | CONFORME |
| 9 | Experimental | F6/F9 | Não exposto ao solver produtivo, UI ou Automático; sem GPU real, aceleração ou equivalência batelada. | CONFORME |
| 10 | Limitações | F6/F9 | g,w host, não shader, escalar, BOX, sem GN; I04 deve provar composição e paridade do caminho produtivo real ou preservar gate fechado. | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Revisor independente: F9, distinto da frente produtora F6.
Commit SHA auditado: ee1847576faaf9ad67358ef95f26a93da239f029.
Data (UTC): 2026-12-24.

**Decisão:** aceitar exclusivamente os cinco blobs no escopo da prova escalar privada. Não habilitar WebGPU em produção por este aceite, nem inferir aceleração, equivalência de lote ou decisão do Automático. Estado, registro de cota e publicação são do Maestro.
