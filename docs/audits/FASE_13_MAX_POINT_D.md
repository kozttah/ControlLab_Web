# Fase 13 — MAX11H: composição D point em Worker real (diagnóstico isolado)

A execução manual `50998252840` (job `157444866009`) examinou o candidato privado `50831a03517a5c818c893210fd209204bb3c2988`, árvore `fadad3508b2463b9044889f5dbff7b234eb57562`, derivado da base `eee10358bc202fd95b079064467c49d57f46d5fc`. Patch SHA-256 `e70481d4856eba072ff9d6bd7496e421083f18f23556f65ddda11884be52ac4b`. Build oficial e 48 ativos verificados por manifesto; os dois pins C/H são idênticos. Chromium 151.0.7922.34. Artefato autorizado `17521594342`, 332326 bytes, SHA-256 `86ea727d341c9b1ad16bb012fdc1e73f7688f19c72d360853e8c9870777a2e64` e CRC conferidos. O resumo legível por máquina em `evidence/MAX_POINT_D/MAX11H_WORKER_DIAGNOSTIC.json` contém os hashes das evidências e os contadores observados, não os pesos ou registros brutos.

## Gate e matriz efetivamente executados

82 testes aprovados sem falhas, erros ou skips: 25 oráculos CPython (8+7 históricos, 10 novos D), 32 Workers históricos (23+9 C), 15 Workers D, 6 verificações de evidência C, 1 corpus D e 3 verificações de mutantes. F9 independente repetiu os verificadores em 24 registros reais (9 C e 15 D) e conferiu os hashes. O oráculo D compara caminho escalar e gradiente por diferenças finitas, casos suaves/contato/invalidez e Adam, incluindo os ramos de adjunto fundido, separado e recusado. A nova verificação recusa atribuição indevida de contadores, identidade de pesos/diagnóstico falsa, status contraditório e sementes/identidade numérica do crítico divergentes.

| Custo de estágio | Terminal | D | RBCD |
|---|---|---|---|
| Unitário | Zero | Paridade | Paridade |
| Quadrático centrado | Zero | Paridade | Paridade |
| Quadrático centrado | Quadrático | Paridade | Paridade |
| Unitário | Quadrático | Recusa | Recusa |

Os seis casos positivos com `rust_wasm` explícito, Python, Auto e preferência omitida usaram semente 0 e o **mesmo crítico Python assinado/congelado** antes e depois. Nas quatro execuções de cada caso, os dois inícios da bateria chegaram, completaram a janela e permaneceram no alvo (2/2); os envelopes retornaram `warning`, não falha. A paridade compara pesos, históricos/termos e normas de gradiente expostas, validação, trajetórias, custos, admissibilidade e parada; não impõe identidade binária entre motores. Cada assinatura é revalidada no próprio braço, inclusive a identidade numérica do crítico, função hash da configuração, pesos e diagnóstico.

## Atribuição observada no mesmo estágio

| Perfil (6 positivos) | D: rollout | D: RK4 retido / VJP entrada / VJP parâmetros / adjunto fundido | D: terminal | C: terminal (RBCD) | Rust terminal agregado do ator |
|---|---:|---:|---:|---:|---:|
| Unitário, zero, D |143|127/127/127/127|430|0|430|
| Unitário, zero, RBCD |143|127/127/127/127|430|601|1199|
| Quadrático, zero, D |143|127/127/127/127|700|0|700|
| Quadrático, zero, RBCD |143|129/129/129/129|704|743|1695|
| Quadrático, quadrático, D |143|129/129/129/129|704|0|704|
| Quadrático, quadrático, RBCD |143|129/129/129/129|704|743|1695|

Contadores D/C pertencem ao `actor_refine`; `critic_teacher` executa preparações físicas distintas, sem crédito D/C. O diagnóstico principal continua Python e explica a razão agregada `not_dispatched_to_wasm`; teacher e ator não têm fallback. A soma global e os subconjuntos disjuntos RK4, LQR e VJP foram confrontados com as contagens reais do mesmo estágio. O crítico permanece congelado; classificação, partes da preparação, atualização Adam e diagnóstico permanecem no host conforme o contrato; a rota não é Rust integral. Auto e legado mantêm Python, sem crédito nativo.

## Recusas e recuperação

- Unitário + terminal quadrático (D/RBCD): `VALIDATION_ERROR`, sem resultado, em Python e Rust explícito; não é combinação admissível do contrato.
- Kernel de domínio, terminal, VJP retido ou HTTP 404: quatro negativas efetivas, `UNSUPPORTED_MODEL/wasm_unavailable`, sem resultado. Auto recuperou a execução Python em paridade, crítico preservado.
- Cancelamento após progresso 1 com `CANCELLED`, sem resultado, seguido de retomada no mesmo tab: D rollout429, retido/VJP/fundido387, terminal2112, paridade e 2/2 chegada/permanência.
- Ausência opcional do export fundido: D rollout143, retido/VJP127, terminal430, zero adjunto fundido; 2/2 e paridade confirmam caminho separado nativo, não crédito inventado.
- E isolado e RBCDE ainda **não suportados no método principal**: híbrido auxiliar com razão `main_method_uses_python_for_point_target`, teacher/ator Python; apenas avaliação terminal Rust (1717/2763 linhas) e simulação auxiliar diagnóstica (4/4 linhas). Sem crédito D/C/E principal. Preservada paridade e referência Python.

## Limite do parecer

Aceite do diagnóstico isolado para este candidato e cobertura funcional. Não mede ganho de tempo, RAM/cold-start, não promove Auto, não autoriza stable nem comprova preview. O pacote MAX11H permanece pendente até a integração, execução de D/G e gate padrão A–G na fonte corrente, e verificação do artefato servido, preservando todos os aceites anteriores. Os respectivos resultados futuros serão registrados separadamente.
