# Parecer F9 — WP-P13-WG-RVI00-F9-SOFTWARE-SMOKE

**Parecer:** `blocked_by_gate`. **Estado recomendado:** `BLOCKED_NEEDS_ARGON`.

**Escopo:** ensaio funcional isolado de WebGPU FP32 em adaptador software, sobre quatro fixtures sintéticas de dois modelos 6D/2u. Não é Worker do produto, treinamento completo, otimizador residente, medição em GPU física, qualificação de desempenho/ciência ou seleção Automático.

O candidato final examinado é o commit `63680e044e05ead4ddbaa8439e6e3d370ad14ba7`, árvore `c5aebabefbb3043c6226e2ede0feb3c44ebd43b3`, manifesto `f1bee35cfa138ccb471b1f2de1275c0213f5131e59cc4c91ff8868048fd8449f`. Foram executadas três tentativas do mesmo gate manual; todas concluíram com failure na etapa de ensaio e publicaram somente receipt sanitizado. A terceira foi explicitamente a última. A regra 7 da seção 3 de AGENTS.md determina bloquear após três falhas e parar. RVI01–06 permanecem PENDING; preservar aceites e demais frentes.

## Evidências independentes, preservadas

| Tentativa | Candidato / árvore | Run / job / artifact | SHA-256 do ZIP; tamanho | Resultado do receipt |
|---|---|---|---|---|
| V1 | ec47b7bf636bcaa3c4b281f50970004ff3bebafb / 4768939e416f821090b298e8c6bc01474b8ba145 | 51955284446 / 160636104400 / 17914478549 | 4f802821347ee32d0404561501459c9bfecb08884eca6e28510223b6956d49cb; 288 B | fixture-execution, success=false; manifesto a1d309386470157d9993c31acb7a27d2d9f05e231250558096a7897d5380c57e |
| V2 | 92a7d958b53560a1cdfcc4a9ecd049583c0c1c4a / eb4130c694ca65467d08b7096c40d11f8eac6ec3 | 51956194134 / 160638978741 / 17915531523 | f533d0fe898aa8838ad7bff366a8543c77d8a1dfdbbc45b7fd7b9c838ff52681; 402 B | fixture-result, inconclusive, resident_init, fixture_index=0, timeout, pipeline_greedy; compiler error/warning/info=0/0/0; manifesto 7aa55183d293a4a8649caba0d375711f12a903b196f94e0d170fda5231438f37 |
| V3 | 63680e044e05ead4ddbaa8439e6e3d370ad14ba7 / c5aebabefbb3043c6226e2ede0feb3c44ebd43b3 | 51956933127 / 160641275402 / 17915467057 | ad19a36e5e73748996604172be6d3cab28520d32e015c58addae81987198a5f9; 498 B | fixture-result, inconclusive, resident_init, fixture_index=2, device_loss, pipeline_greedy; compiler error/warning/info=0/0/0; manifesto f1bee35cfa138ccb471b1f2de1275c0213f5131e59cc4c91ff8868048fd8449f |

F9 verificou SHA-256, CRC e arquivo único receipt.json de cada ZIP (192, 395 e 584 bytes, respectivamente). Nenhum contém evidência de sucesso final. As identidades de candidatos acima foram verificadas na associação dos runs à main e nos pins revisados antes de disparar.

### Interpretação da progressão

- V1 gravou fixture-execution depois de reconhecer adaptador software e passar a recusa normal, mas antes de instalar toda a instrumentação e executar o diagnóstico positivo. O estágio isolado não identifica precisamente a causa. A revisão independente identificou, de forma verificável, o identificador WGSL reservado `target`, substituído por `inside_target` no V2. Esse alpha-rename não alterou o conteúdo matemático dos shaders das quatro fixtures nem seus buffers; o scanner cobre os 146 tokens reservados da especificação. O diagnóstico foi adicionado sem alterar limites numéricos.
- V2 registrou compilação sem mensagens de erro/aviso/informação; o estágio pipeline_greedy implica que a criação de pipeline all_vjp e seu bind group retornaram. Houve timeout dentro do limite total de inicialização de 30 s da fixture 0, antes de evidência de dispatch positivo. Não é falha numérica.
- V3 elevou prospectivamente **somente o limite de inicialização explícita software** para 75 s, preservando default normal e dispatch 30 s, processo 300 s, job 20 min, fixtures, matemática, critérios e contadores. Chegou ao índice 2 (VANT initial), após as duas fixtures ring anteriores no fluxo sequencial do probe. Isso indica progresso interno do probe, **não** aceite das duas fixtures: o receipt sanitizado de falha não preserva os relatórios dessas etapas e o gate externo de verificação numérica/contadores nativos/limites/negativas nunca chegou a concluir.

V3 registrou no índice 2:

- limite init: **75.000 ms**; duração init: **67.106 ms**;
- compilation_info: 10 ms; pipeline_all_vjp: 11.142 ms; pipeline_greedy: 55.954 ms;
- buffers, shader_module e bind_group: 0 ms (arredondados);
- compiler error/warning/info=0/0/0; positions=[]; motivo **device_loss**.

São tempos diagnósticos no ambiente software, não medidas de desempenho físico. A perda do dispositivo ocorreu antes do limite e não foi um novo timeout, nem divergência numérica comprovada, nem prova de falta de memória ou de problema de hardware. Não há fundamento para aumentar novamente o limite.

## Revisão técnica e pré-requisitos

A F9 repetiu localmente Ruff 0.11.13, manifestação e hashes, Node static-test, e as quatro verificações CPU order/FP32, todas aprovadas para as versões propostas. O shader V3 e os buffers são idênticos ao V2; o prazo de inicialização e a telemetria tipada são as únicas alterações funcionais do harness. Os limites científicos, comparadores de estágio e contagens prospectivas permaneceram inalterados.

O gate funcional real não passou em nenhuma das três tentativas e nenhum aceite RVI00 é permitido. Há ainda um bloqueio independente no comando literal global `scripts/check_python_format.py`: oito blocos de formatação fora do baseline no arquivo preexistente de outra frente `tests/performance/epi_webgpu/verify_epi24_python_oracle.py`, constatados antes da inclusão RVI e mantidos intactos. Não alterar EPI ou baseline para contornar esse requisito. A governança local do planejamento RVI passou com 385 aceites, 428 WorkPackages e 33 corretivos no momento verificado; isso não substitui o gate científico/engenharia.

## Recomendação ao coordenador

Encerrar RVI00 como BLOCKED_NEEDS_ARGON e preservar RVI01–06 pendentes. Não executar quarta tentativa ou reabrir automaticamente. Uma hipótese de engenharia para uma trilha futura, **somente mediante nova decisão de escopo do coordenador**, é substituir o grande entrypoint guloso monolítico por estágios/dispatches menores de score, redução, VJP de vencedor e descida, com buffers persistentes, preservando a matemática e ordem. Isso poderia reduzir pressão de compilação, mas não está demonstrado e exigiria novos contadores e novos critérios prospectivos, revisão independente e teste real. Não há garantia de êxito em software ou hardware, ganho de tempo, paridade do treinamento completo, otimização global ou possibilidade de promover WebGPU em Automático.

Os resultados CPU FP32 exploratórios anteriores (ring, VANT curto) e a reprovação da referência controlodependente de três massas permanecem em seus escopos próprios. Este parecer não altera MP17, MP18 ou demais aceites, stable, EPI/MEPI, preview, ou roteamento de produto.
