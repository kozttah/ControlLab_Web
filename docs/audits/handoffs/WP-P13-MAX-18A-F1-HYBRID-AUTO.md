# Handoff — WP-P13-MAX-18A-F1-HYBRID-AUTO

Base de integração: main 9aa432d0b24c29f05d59a17c127095b766fa7929, dependência MAX17A aceita. Nenhuma célula nova qualificada ou aprovada pelo Coordenador para promoção; portanto, esta entrega é exclusivamente a prova de preservação da política histórica. Caminhos: teste F1 dedicado e este handoff. Nenhuma alteração em produção, política, contratos, status do projeto, aceites ou stable. A matriz MAX17A não constitui autorização para inferir ganho em escopo vizinho; preservam-se escopos historicamente admitidos e suporte explícito conforme contrato.

## Política congelada e fronteira da evidência
Os testes novos têm expectativas declaradas, não são snapshots obtidos executando o candidato. Auto BOX de malha uniforme/adaptativa e VI harmônica mantém os adaptadores admitidos historicamente. Auto POINT, GPI, GPI direta e simulação não recebe nova seleção, ainda que callback seja fornecido. Ausência da ABI não transforma uma preferência em execução: Auto permanece Python, Rust explícito mantém suas recusas/fallback de contrato anterior conforme operação e contexto; a seleção explícita com capacidade não perde disponibilidade. Testa-se configuração legada (engine omitido/nulo), config-only salvo/reaberto com preferências Python/Auto/Rust, e rejeição RPC de alegação serializada de qualificação, fingerprint ou contador terminal. Callbacks sentinelas são intencionalmente proibidos de executar e não representam medição Wasm. Os testes existentes de execução e proveniência ponto/grid/VI/GPI no gate são preservados. A versão 2 observa também VI conjunta/refit (ator e enumeração), com as nove combinações de perdas suportadas (R, B, RB, C, RBC, D, RBCD, E, RBCDE), BOX/POINT e ABI completa/ausente: 144 casos de roteamento. Asserções de force_unavailable e fallback distinguem BOX VI (admissão da rota; recusa adicional no RPC TRAIN) de POINT/GPI, e seis testemunhos do RPC TRAIN confirmam erro UNSUPPORTED_MODEL/wasm_unavailable sem execução.

## Identidade de célula e restrições
resolve_kernel_route recebe seleção, operação, tipo de malha, método, presença de alvo terminal, flags da fase/loss e callbacks privados. Não recebe dimensão, parâmetros do treino, dinâmica, custo, resolução ou identidade de hardware/runtime; GN convencional é ligada posteriormente. Logo adicionar condição ampla por método ou dimensão, ou por rótulo de exemplo/galeria, não é uma identificação suficiente.

Antes de futura promoção, requerer decisão assinada F9 + coordenador por escopo. Identificar a célula no RPC depois de validação/normalização e antes de selecionar callbacks, com hash versionado do DTO científico integral (incluindo trabalho numérico, fase, pesos/precursor quando relevante, classificação terminal, bateria/diagnóstico, horizonte/amostras) e identidade confiável do ambiente de execução: manifesto/revisão do artefato, ABI, ambiente Worker, browser/build e domínio de hardware efetivamente auditado. Para rollout incluir token validado e cenário; sem equivalência comprovada não generalizar por dimensão, método ou nome. Comparação por igualdade de escopo canônico (não pelos mesmos nomes nem aceitação de alegação do payload). A configuração pode ser normalizada semanticamente somente por transformação já demonstrada; novo digest deve incluir representação e versão normativas. synthesis_hash exclui test_battery e use_local_lqr; critic_config_hash exclui ainda actor_loss e actor_hidden_layers; _identity de malha também omite use_local_lqr. São contratos de persistência, não hashes completos de qualificação. Não redefinir esses hashes históricos. Um projeto salvo ou um perfil/seed sozinho não identifica qualificação. Refit e treino conjunto, GN on/off, terminal/custo, perdas/ator ou outra ABI jamais herdam automaticamente uma célula vizinha.

A evidência de hardware/browser não está disponível ao núcleo hoje. Um futuro encaminhamento deve ser provido por caminho privado de Worker/F7 com escopo auditado e informação verificável, sem confiar em opções de RPC ou UA isolado; se hardware não distinguível, só uma qualificação explícita para todo aquele domínio testado permite a regra. Sem essa informação, nem mesmo uma igualdade perfeita do DTO habilita nova promoção. Rust explícito continua suportado para o domínio funcional. Não selecionar automaticamente perfil ND, limítrofe sem decisão, fora do domínio, com recibos incompatíveis, ou que só mediu fase auxiliar; no futuro, se houver recorte admitido, testar identidade, vizinhos e ausência de credencial interna, ABI/hard errors/cancelamento e validação seguros, sem relabel de contadores e sem repetir erro científico silenciosamente.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato API | F1 | Expectativas explícitas por rota e testes RPC de preferência e recusa; API de produção intacta. | CONFORME |
| 2 | Proveniência | F1 | Engine solicitado/efetivo, fallback e força indisponível; nenhum contador sintético creditado. | CONFORME |
| 3 | Oráculo | F1 | 191 casos novos com expectativas da política histórica, sem execução de kernel sentinela; nenhuma alteração de método. | CONFORME |
| 4 | Confronto independente | F1/F9 | 55 casos de regressão das rotas existentes, total 246; confrontos CPython, não medições Worker. O revisor F9 deve conferir o postimage contra a fonte. | CONFORME |
| 5 | Ownership | F1 | Somente teste unitário e handoff; nenhum mock/expected de teste prévio modificado. | CONFORME |
| 6 | CPython/Pyodide | F1 | Gate MAX18A estritamente CPython, teste e formatação; os testes reais do Worker permanecem nos gates F9 já definidos, sem novo escopo Pyodide. | N/A |
| 7 | Schema | Preservado | Sem novo DTO, migração ou alteração de esquema; rejeição de alegações serializadas, reabertura de preferência salva. | CONFORME |
| 8 | Evidência | F1 | 246 testes prescritos sem promoção de escopo; AST da versão formatada idêntica à revisada, sem alterações funcionais. | CONFORME |
| 9 | Experimental | Preservado | Nenhuma célula candidata é promovida, nem há declaração nova de desempenho, memória ou cobertura universal. | CONFORME |
| 10 | Falhas/limites | F1 | ABI ausente explícita recusada quando contratada; Automático conserva Python nos novos perfis não qualificados. Identidade completa do DTO/hardware ainda ausente no roteador, registrada acima. | CONFORME |

## Evidência e decisão independente F9

V3 corrige unicamente formatação do teste segundo a configuração Ruff do repositório. AST sem atributos de posição, SHA-256 antes/depois: 10dd2e2478a052ff3229eae1cfbf63eddb207cc48aaaa859c41e872a4962dae3. Gate literal executado em overlay de leitura da base 58e399d0, com arquivos Python, estado e documentos novos conferidos por hashes Git contra a base 9aa432d0b24c29f05d59a17c127095b766fa7929. Governança 363 aceitos / 33 corretivos / 389 WPs; formato 378 arquivos estritos, dívida 1982 blocos / 141 arquivos preservada; 55 regressões e 191 novos testes, 246/246, JUnit novo SHA-256 b40b530b1648da211612333ffcc8add2d73e397ba378d6d38d29e1349683f780. Nenhum teste omitido, erro ou falha. A evidência de aceite independente deverá referenciar exatamente o postimage e a fonte auditada.

Parecer F9: accepted

Revisor independente: F9 (revisão do MAX18A V3, distinta da autoria F1).
Commit SHA auditado: base 9aa432d0b24c29f05d59a17c127095b766fa7929 + postimage de teste SHA-256 812ed72020bc1aa6e6e41579ce5318b34b9c45fd29569638ed9e098409b09d06.
Data (UTC): 2026-12-23.

F9 reexecutou o gate literal: 363 aceites/33 corretivos/389 WPs antes deste aceite; 378 arquivos estritos de formatação, 55+191 testes aprovados, zero falhas, erros ou skips. Verificou AST idêntica e ausência de mudanças de produto. Aceite exclusivamente da preservação da política histórica, sem nova célula qualificada/promovida, sem aceite COV15/MAX20 e sem resolução do problema de UI adaptativa.
