# MAX08C — disposição do diagnóstico isolado de residência do ator

**Situação: PENDING; experimento OFF.** Evidência diagnóstica reprovada, sem qualificação de desempenho, aceite integral, promoção do Automático ou alteração da stable. Não realizar terceira repetição automática deste ensaio.

## Identidade e resultados verificados

| Ensaio manual | Job | Artefato sanitizado | SHA-256 ZIP |
|---|---:|---:|---|
| [51038008626](https://github.com/kozttah/ControlLab_Web/actions/runs/51038008626), V2 | 157578691860 | 17540200455, 481 B | `431c7260f2587cb96af4bf00ec7eb7a5c9235ed52fad11c3b3657f91e09ee18d` |
| [51042458051](https://github.com/kozttah/ControlLab_Web/actions/runs/51042458051), V3 | 157593794176 | 17540237447, 1.262 B | `606fadbf7e20be92fbce7b5a073b8d4063c857dcdf660a91d8fb3a09057bb4ea` |

Houve código de saída 1 nos dois gates. O V2 (candidato 7011649a13559b9c2e64bd8f0b9f661c12a5b9a7, árvore f4039a66e68165f8465dc68722db6a5a88bfcc0e) publicou somente um resumo de falha, sem identificação da etapa, e os nove perfis de desempenho como **not_run**. Em CPython reproduziu-se uma diferença no comparador entre motores: o seletor explícito de motor na raiz do snapshot do workspace não é resultado científico. O V3 passou a verificar a proveniência e esse seletor, projetando somente esse campo no confronto Python/Rust e preservando a igualdade do confronto Rust OFF/ON; o teste CPython independente e seus mutantes passaram. Não há evidência de que essa diferença tenha sido a única causa remota.

O V3 (candidato bce51d13cdbe9cefd01cc43ae647ff7795fa4711, árvore 600736c56caefc21787fd37180b681767efbfd0d) preservou os cinco builds diagnósticos da referência corrigida 7433b3c6ae017715fc0913ac8b3feaf091bf15d8, acrescentando observabilidade sanitizada da etapa. O gate falhou em **Worker**: 13 testes, 11 falhas, zero erro de coleta e zero skip. A F9 conferiu a correspondência dos hashes dos nomes do JUnit com os casos esperados: falharam os nove positivos científicos (VI/GPI/direto, caixa/ponto e dimensões ensaiadas), orçamento zero e cancelamento/reexecução; passaram somente as negativas 404 e ausência da exportação forward. O JUnit sanitizado tem SHA-256 `f7d66636a61c259745e52b3088f050707966c8e96b7f7364676e802ea835dc5b`. Os nove perfis cronometrados ficaram **not_run**: zero par A/B, sem mediana, IQR, RSS/PSS, conclusão sobre ganho ou perda de desempenho. O recibo não contém causas detalhadas de asserção; não atribuímos a falha a defeito matemático específico nem à instrumentação sem prova.

## Separação da produção e dos resultados históricos

A referência de produção corrigida, com experimento privado desligado, passou 8/8 jobs na [CI padrão 51035430464](https://github.com/kozttah/ControlLab_Web/actions/runs/51035430464), SHA 7433b3c6ae017715fc0913ac8b3feaf091bf15d8. Essa aprovação não equivale à prova do experimento ON. Os aceites localizados MAX08A/B/D permanecem intactos: geração, ponte privada e correção de auditoria de exceções. O microteste Node/Pyodide de B verificou igualdade de buffers/Adam no mesmo backend e nove hits que evitaram 5.112 bytes JS→WASM; isso não é tempo de Worker, memória do processo ou qualificação de produção.

Evidências separadas, sem extrapolação:

- [MAX06 — decisão GN](FASE_13_MAX06_GN_DECISAO.md): contraexemplo de mudança de decisão com solve alternativo; a proposta algébrica GN convencional continua no host. O perfil CPython pareado não demonstrou ganho detectável (medianas 0,988× total e 0,994× driver).
- [MAX06A — diagnóstico quente](FASE_13_MAX06A_COMPACT_WORKER_WARM.md): 1,574×/1,583× relativamente ao Rust anterior nos dois perfis GPI pontuais GN, ou 1,454×/1,468× incluindo replay; sem extrapolar a Python ou aceite integral. [Partida fria](FASE_13_MAX06A_COMPACT_WORKER_COLD.md): observação de processos interrompeu ambas as tentativas antes de pares válidos; sem quociente cold, não repetir o mesmo instrumento.
- [MAX13/14 — cache adaptativo 2D](FASE_13_ADAPTIVE_R2_WARM_AUDIT.md): transporte 1,092×, IQR 0,298 e 2/5 perdas; reúso combinado 0,786×, cinco perdas. [Observador](FASE_13_ADAPTIVE_DIAGNOSTIC_OBSERVER.md): buckets locais não identificam causalidade nem substituem o benchmark. Sem qualificação de RAM/partida fria ou integração.
- [MAX15/16 — SIMD](FASE_13_MAX15_SIMD_WORKER_PILOTO.md): o ganho isolado de forward em ABI Node (1,23–1,33×) não se repetiu de forma consistente no Worker 6D: 0,978× total, 0,987× ator, 2/5 vitórias em cada janela. Não ativar com base nesses pilotos.

## Disposição proposta à coordenação

O PROJECT_STATE.json em 7a7e4cf9ac4f57968b131e4dd9bb24374334adb2 contém 379 pacotes e 356 aceites; MAX08C, MAX06, MAX06A e COV15 estão PENDING, com dependências diretas aceitas. O estado não é modificado por esta nota. MAX08C não completou seu comando de aceite; nenhuma repetição adicional automática, sem relaxar o gate. Se a coordenação decidir formalmente suspender este experimento, registrar a disposição bloqueada/deferida e o limite de escopo com parecer F9, sem converter falha em aceite. Os demais MAX07–16 dependem formalmente da cadeia MAX06/07; não remapear dependências para conceder aceite amplo, nem duplicar os aceites pontuais já comprovados MAX11A–L. MAX17–20 e MOB01–05 seguem dependentes de fechamento normativo. MAX20 não lista expressamente as frentes diagnósticas independentes MAX06A/MAX08C: antes de eventual fechamento, delimitar formalmente seu escopo negativo/deferido ou os pré-requisitos ainda necessários, sem omissão silenciosa.

A auditoria COV15 da referência de produção OFF é independente desta falha experimental e já elegível. A [matriz cumulativa](FASE_13_COV15_MATRIZ_CUMULATIVA.md) preserva os protocolos históricos, mas ainda exige tratamento das exceções de desempenho a 3×, recursos/partida fria, verificações de arquivo/fallback/cancelamento e vinculação ao artefato final. Em especial, 2,995× não é 3×; >1,5× estrito é apenas piso para avaliar o Automático com paridade, consistência e recursos. Fechamento parcial ou exclusão de experimentos necessita decisão explícita da coordenação e revisão independente, não um novo status inferido. Nenhuma alteração de produto, Automático, aceites ou stable é proposta por esta nota.

Esta nota usa somente resultados e recibos públicos sanitizados; não republica arrays, pesos, DTOs, trajetórias, leases ou logs brutos.
