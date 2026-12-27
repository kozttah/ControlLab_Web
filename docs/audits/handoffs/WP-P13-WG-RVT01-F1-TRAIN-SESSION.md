# Parecer independente F9 — WP-P13-WG-RVT01-F1-TRAIN-SESSION

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Contrato privado novo, 12 DTOs congelados, modo A somente, C256, u2 e Q01 u40, commit LE exato e sem RPC público. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | private_selective_training_structural_unverified, raw/typed/IR/split/physical/snapshot/ABI e admission hashes, ticket owner/token/generation/update/prior, sem atestar GPU. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Reserva base + DS + full current metadata + lane witness, cap inferior e limites, orçamento público preservado, hash de representação física f64 original. | CONFORME |
| 4 | Confronto independente | Sim | 71/71 literal F9 e verificador adicional reconstituiu 12 identidades, recusas cap−1 e commits sintéticos com signed-zero/permutação reais. | CONFORME |
| 5 | Ownership e expected values | Sim | Dois arquivos novos F1, nenhum caminho de F6/F7/F9, RVI01/RVI02/RVSP02/RVSP03 preservados, referências CPU independentes imutáveis. | CONFORME |
| 6 | CPython/Pyodide | N/A Worker nativo neste WP estrutural | CPython real e NumPy; sem prova F7 de bridge assíncrona, PyProxy, WGSL ou execução WebGPU. | N/A |
| 7 | Versão e migração de schema | Sim | Versão privada /1, nenhuma mudança schema/default/público, perfil original mobile Q01 como metadado, envelope privativo separado. | CONFORME |
| 8 | Evidências e resultados | Sim | Fonte/árvore exatas, literal 71/71, rastreabilidade estrutural/seed/ordem/RNG/clock/atomicidade/cap e ausência de alias confirmadas. | CONFORME |
| 9 | Classificação experimental | Sim | Reserva modelada, não mensuração heap/RSS, qualidade/treino científico/dispositivo/tempo não inferidos. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Escopo CPU sintético e estrutural, cross-registros não constituem mutex global; negativos RVI04A/04 antigos PENDING A3 preservada; native e treino completo pendentes. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F1.
- Commit SHA auditado: c831989010f31d90d666ee45dd3d4211aa7cd6f1
- Tree auditada: 63fc2c1b61d885e7787b8abd7417d517a53e1d82
- Base: 498477a32fd41a478455e80d1333b51451ae428e (cinco RVT prospectivamente PENDING, 395/441; aceites P03/P04 e Q01 preservados).
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: contrato/reserva privativa estrutural RVT01 para roster congelado u2 e Q01 u40, modo A, continuations/pack/hashes/clock/segurança de sessão. Sem treinamento numérico GPU, qualificação científica integrada, qualidade, ator, desempenho físico, memória medida, PyProxy/Worker, Auto ou produto.

## Identidade e literal

Diff remoto independente do base confirma exatamente dois arquivos **novos**, sem alteração de histórico, docs/state, stable ou outros proprietários:
- `control_lab/core/optimal_webgpu_rvi_selective_train_session.py` Git blob 187c4d176a380de7cde9735c2b1c0f96d73243bd; SHA256 982039a3308499f0dc269e1f54c76a91b454e0df96e7cd6764e484220a25252a.
- `tests/unit/f1/test_webgpu_rvi_selective_train_contract.py` Git blob 048060931abc5c75976845bef556ebbe75a499e9; SHA256 ee37dbcba7f19925f852dc0d23d0a201ccabd13ce3bef6364e81deed4ab800c5.
- PROJECT_STATE.json blob fd3da34633114485a20735c23d4943e5c3d4727f permanece inalterado; os 5 novos WPs ainda PENDING.

F9 consultou ambos blobs remotos pelo SHA explícito do candidato, comparou `git hash-object` local aos blobs e a identidade do estado; nenhum commit adicional lançado por F9. A árvore foi informada e fixada pelo Maestro na CAS; o diff remoto independente confirma os dois caminhos somente. F9 executou a literal completa em checkout/espelho local com arquivos e estado exatos, sem alterar fontes ou testes:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f1/test_webgpu_rvi_selective_train_contract.py tests/unit/f1/test_webgpu_rvi_selective_contract.py tests/unit/f1/test_webgpu_rvi_contract.py
```
Resultado rc 0, 395 aceitos/441 pacotes/33 correctivos, 429 arquivos Python strict Ruff, 1.982 blocos legados em141 arquivos; 71 passed em 4,33s, literal elapsed5,254981542s, stdout+stderr 253B SHA ea7bcf80ec30b432a58c1847c553b5683f2133a25acbad06a2511689b016ed94. 37 testes novos +34 históricos. Variáveis somente de ambiente/read-only e numerics serial: PYTHONDONTWRITEBYTECODE=1, RUFF_NO_CACHE=true, PYTEST_ADDOPTS="-p no:cacheprovider -s", OPENBLAS_NUM_THREADS=1, OMP_NUM_THREADS=1. Não benchmark. Testes exercitam 12 DTOs, 252 commits sintéticos (6×2+6×40), ordem, rollback, malformed, cap−1, legacy collisions, plateau/clock/permutação, reason numerically_uncertain e outros aborts. Esses commits testam protocolo e shape/dtype, não executam otimização matemática.

## Independência, reserva e prova adicional

A verificação independente F9 separada (script local 5.120B SHA256 797d00d1226f577c7b24629519dac8bc11adbd9387213780d56a8688bd82f1ef) reconstituiu do fixture RVI01 original (seis ring/VANT 0/9/17) e do fixture Q01 aceito (0/9/17 pilot, 7/23/41 holdout) os doze DTOs. Para cada sessão refez a inicialização RNG SeedSequence(seed).spawn(2)[0], amostragem CPython raw/split F32, vetor físico raw64 independente do helper de produção F1 a partir de IR/geometry/nominal/dt/quadraturas, arredondamento hi e resíduos lo; comparou todos os hashes typed, split, snapshot, raw physical, represented, hi/lo e residual, bytes de física, bytes LE dos splits e parâmetros/momentos/variâncias iniciais. Não utilizou dados GPU nem expected obtido do próprio RVT01 como oráculo. Refez a permutação independente, recusou digest de permutação errado sem avançar a checkpoint, e fez **um commit sintético** por DTO (active1024, val96, clock16) com primeiro parâmetro IEEE754 −0 exato: bytes completos e sinal preservados na exportação. 12/12 identidades, 12/12 recusas cap exato−1, 12/12 commits sintéticos. Testes adicionais verificaram ausência de compartilhamento de ndarray interno/descriptor para física hi-lo e split train, tentativa de mutar shape de backing array descriptor sem efeito sobre armazenamento interno, params readonly, cleanup de registry. Dois erros técnicos do script de auditoria (DTO local ainda não JSON-normalizado, typo physical_hi_lo da inspeção) corrigidos antes da execução plena; não houve falsificação numérica, ajuste da implementação ou alteração do gate literal.

Reserva:
- RVI02 base + P02 extras de física hi/lo, staging512*C, DS private workspace modelado; novos buffers correntes metadata 400*S =652.800B e lane36*S=58.752B, S=1632. Extras 2×device+4×host total 4.269.312B sobre P02. Totais 67.003.184B ring K79 (margem105.680 B abaixo64MiB), 63.333.592B VANT K70, 71.437.752B Q01 K90 sob cap96MiB=100.663.296; 64MiB u2 mantido. Perfil mobile original Q01 **continua recusado** pelo pipeline público: estimated_work_units 4.817.664 versus teto4.000.000, reference_bytes12.430.976, não reinterpretar como execução pública/móvel suportada. O contrato novo reaproveita somente fórmula aritmética do base com branch de cálculo desktop para Q01 e expressa cap privativo explícito96MiB, confirmando antes a negativa pública e seus campos por budget real. F9 reexecutou o budget público em todos os doze: seis u2 permitidos e seis Q01 recusados exatamente pela estimativa/work cap, sem alterar ou enganhar o DTO. 
- Limites 8 storage bindings e 67 workgroups, pack4234 words=16.936B, duas alocações de checkpoint16.936×2=33.872B abaixo do inventário34.084. F9 independente somou a lista de 21 buffers explicitamente prevista por F7 e conferiu que coube na reserva device modelada e storage bound. Não é prova de alocação real: confirmar objetos/bytes/ordem/dispositivo no gate nativo RVT04. 
- Modelo de captura privada uma fronteira por vez 4*S*(28+100+9)+16.936+4*N+16KiB <=2MiB e 41×fronteira <=64MiB disco. Nenhuma autorização de reter 41 arrays no Worker. F7/F9 devem verificar captura/detach e consumo sem feedback, contadores, limites reais e limpeza.

O contrato usa raw JSON canônico bounded, whitelist typed exata, verifica RFC/protocol owner/token e igualdade ticket, retorna cópias imutáveis sem backing compartilhado, staged next_rng apenas publicado no complete commit; plateau valida array real e não atualiza RNG/clock, abort preserva último checkpoint completo, signed zero por pack bytes LE. Guardas de registro legado incluem as sessões antigas no momento das operações; não alegar mutex global em chamadores arbitrários/out-of-band, a sessão dedicada F7 mantém isolamento. Nenhuma saída estrutura/training contract constitui prova de aritmética WGSL ou de que o treinamento esteve na GPU. 
   
## Disposição

Aceite RVT01 restrito. RVT02 deve ser aceito por confronto independente antes do candidato nativo RVT03/04. RVT04 exige seis células u2 reais e F9 gate de science/metadata/counters/quality nos mesmos pesos efetivos; RVT03 formal depende desse mesmo candidato. U40 somente depois de RVT03/04 aceitos, Q01 referência elegível e gate separado com roster/tempo/cap prospectivos, pilots antes dos finais. RVI04A/RVI04 PENDING e A1/A2 negativos intocados, A3 não usada. P03/P04 aceites teacher-only não integram treino; nenhuma promoção ator/físico/UI/Auto/EPI/MEPI/stable/produto. 
