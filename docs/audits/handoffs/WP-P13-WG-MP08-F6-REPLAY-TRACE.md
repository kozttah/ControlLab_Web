# Handoff F9 — WP-P13-WG-MP08-F6-REPLAY-TRACE

**Parecer:** accepted, exclusivamente instrumentação privada de contagem de replay solicitada, sem alteração de decisão, precisão, workload, contrato, exposição pública, seleção Automático ou afirmação de desempenho. Frente produtora F6; revisão independente F9. Dependências MP01/MP02/MP03 anteriormente aceitas. MP04 permanece PENDING.

## 1. Identidades e escopo

Pai `61bb0d09ac5b43705aa86689d87cae0da4774b39`; candidato `cbfdc55383613fb46cca51ca89b1fe3a6b3acd83`, árvore `dc07f2d254853d3cc62f121b49372bfcec1e2c14`, dois arquivos F6 exclusivos:

| Arquivo | SHA-256 | Blob Git |
|---|---|---|
| `control_lab/optimization/optimal_control/webgpu_mp_stage.py` | `6a5b0065159318f9903d65b9a7a85faa5f117ed691802d5b218f1e7afbf32d9f` | `43dd4eaa73fbe6c112f7b7ae32c759d1d6505773` |
| `tests/unit/f6/test_webgpu_mp_science.py` | `006284d0cafdb126c34b7fd928445695bcb583a464df93a3bad5b97ccfe1c695` | `6dff7f37f36ff9b775191ec1a2866823c76a5507` |

F9 materializou e conferiu os bytes exatos das duas imagens em checkout independente, sem usar saída de teste da produtora como substituto. O comando registrado `python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_mp_science.py tests/unit/f1/test_webgpu_mp_contract.py` foi verificado: governança 373 aceitos/33 corretivos/410; formato 407 arquivos estritos/1.982 blocos legados e Ruff direto; 41/41 testes F6/F1 aprovados em 24,35 s. O candidato V1 apresentou 40 pass/1 fail por fixture com snapshot desatualizado (novo grupo inicial criado na retomada da descida, propostas 391→782) e um bloco de formatação; V2 corrige somente snapshot fresco destacado antes da mutação e formatação Ruff, sem alterar stage ou guardas. O V1 permanece registrado como negativo.

## 2. Conservação, decisões e escopo

O observador acrescenta contadores de cardinalidade fixa por `initial`, `descent` e total cumulativo `teacher`, em correspondência exata aos incrementos legados. Os oito campos de contagem incluem propostas, observações, replays do vencedor/linha/grupo, grupos e fallbacks de linha/grupo. Motivos exclusivos por evento de linha ou grupo pertencem a rosters fixos; a contagem dos candidatos de grupo atribuídos a cada motivo soma o total de replays de grupo. Grupos que recaem em replay após tentativas locais conservam ambas as ocorrências, sem apagar o trabalho anterior; o saldo líquido pode ser negativo. O snapshot é destacado, verifica somas iniciais+descida, igualdade com todos os campos/reasons legados, soma dos motivos por evento e soma dos candidatos por motivo de grupo. O cancelamento conta avaliações **solicitadas** antes do ato interrompido, não certifica que a avaliação terminou. O observador não é serializado nem incluído no RPC/proveniência pública, não adiciona avaliação matemática, RNG, mudança de decisão ou critério. Contagens são observabilidade determinística local, não uma métrica de tempo ou memória do Worker.

F9 verificou o diff: apenas incremento no mesmo local dos contadores originais, nenhum RHS, tolerância, seleção, máscara, ordem, critic ou estado de otimização alterado. Executou independentemente antes/depois oito grupos candidatos 20D, alternando observação normal, ausência de observação, máscara, custo alterado, dimensão malformada, ausência de propostas e flag de finitude, mais uma interrupção da avaliação escalar. Projeção determinística dos descriptors (arrays, parâmetros, bindings), escolhas, ordinais, índices replay, grupos e todos os campos legados teve SHA-256 idêntico em ambos `483a0ae961cba81c38033224b519248249a52e740c6b0d165838348a6a8856ba`. A projeção não remove qualquer contador legado, exclui somente nova estrutura privada. A cada grupo candidato F9 verificou as invariantes do snapshot. Os testes adicionais cobrem discrepância após recheck, replay de grupo tardio sem apagar replay de linha, detecção de alteração indevida do total/motivo, cancelamento e isolamento de snapshot. Não se afirma qualificação de todas as trajetórias, execução nativa ou performance: esta instrumentação será utilizada em diagnóstico posterior, mantendo critérios MP04.

## 3. Limitações

Não houve promoção do MP ou alteração de EPI/MAX/stable. A aquisição dos snapshots privados no Worker real será função de observação independente numa etapa posterior. Contadores não são um novo certificado numérico nem distinguem, por si só, custo de compilação ou duração de avaliações. Não substituir os registros históricos. Sem modificação de escolha ou reutilização de avaliações, que requer autorização e provas próprias.

## 4. Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F6/F9 | Estrutura privada; contrato F1 intacto; suíte F1 | CONFORME |
| 2 | Status/diagnóstico/proveniência | F6/F9 | Roster fixo, conservação e contagem de solicitações; sem avocar hardware | CONFORME |
| 3 | Testes prévios | F6/F9 | 41/41; V1 negativo preservado, correção V2 limitada ao teste | CONFORME |
| 4 | Confronto independente | F9 | Diferencial antes/depois SHA idêntico em oito grupos e cancelamento, invariantes privadas | CONFORME |
| 5 | Ownership | F6/F9 | Dois blobs F6 e parecer F9, nenhuma mudança externa | CONFORME |
| 6 | CPython/Pyodide | F6/F9 | CPython e contrato F1 verificados; observação Worker fica no escopo posterior | CONFORME |
| 7 | Schema/migração | F6/F9 | Nenhuma mudança de schema ou persistência pública | CONFORME |
| 8 | Evidências | F9 | SHA/blob exatos, comandos, roster e hash diferencial; escopo local | CONFORME |
| 9 | Experimental | F6/F9 | Somente instrumentação MP privada, sem seleção pública ou hardware | CONFORME |
| 10 | Limitações | F9 | Contagem de pedidos, replays sobrepostos, sem tempo/memória/qualificação e MP04 pendente | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Commit SHA auditado: cbfdc55383613fb46cca51ca89b1fe3a6b3acd83.
Revisor independente: F9, distinto da frente produtora F6.
Data (UTC): 2026-12-24.

**Decisão:** aceitar apenas a instrumentação privada MP08 nos dois blobs auditados, no escopo funcional da contagem e conservação exata das solicitações. O Maestro é responsável por atualização de estado e integração. MP04, fases de qualificação física e exposição e todos os demais gates continuam independentes e pendentes.
