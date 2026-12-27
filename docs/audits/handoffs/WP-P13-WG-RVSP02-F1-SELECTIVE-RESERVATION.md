# Parecer independente F9 — WP-P13-WG-RVSP02-F1-SELECTIVE-RESERVATION

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Versão privada aditiva, somente modo A mask_only, snapshots ordinais 0/1/2 e C256, sem treino ou RPC público. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Escopo structural_unverified, identidade raw/typed/split/params/model/physical/residual/represented, ticket owner/token/generation/order, sem atestar GPU. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Derivação independente de inventário, hi/lo a partir de f64 original, cap exato, resíduos e disposição de buffers. | CONFORME |
| 4 | Confronto independente | Sim | 18 snapshots reais CPU RVI01, 120 chunks e 730 negativas, seis abortos, overlap real com sessão RVI02. | CONFORME |
| 5 | Ownership e expected values | Sim | Dois arquivos novos F1; RVI02/P01/RVI01 antigos intactos; sem alteração da referência e sem identidade GPU inferida. | CONFORME |
| 6 | CPython/Pyodide | N/A GPU/Worker neste WP estrutural CPU | CPython/NumPy independentes; nenhuma alegação de execução Pyodide ou GPU real. | N/A |
| 7 | Versão e migração de schema | Sim | Namespace novo privado e versionado, sem alterar schema público/default, modos e layout fixos. | CONFORME |
| 8 | Evidências e resultados | Sim | Literal 34/34 e verificação independente V2, hashes e reservas exatas, isolamento confirmado. | CONFORME |
| 9 | Classificação experimental | Sim | Modelo conservador de reserva e protocolo estrutural, não heap/RSS/velocidade, qualidade ou energia. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | V1 alias de metadados falsificado e corrigido V2; sobreposição out-of-band exigirá isolamento F7; RVI04 A1/A2 negativos preservados. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F1.
- Commit SHA auditado: 012f288f6fe9db6534e66a60baa230e087bceb29
- Tree auditada: 7b94a97bc54af8596e6c8272b9ddc6ef7e6c0be2
- Base: 82338a0e59e3d05454ffb377855ee22812e1e660; P01 formalmente aceito, Q01 preservado.
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: contrato/reserva privativa estrutural P02 somente para perfil experimental e roster congelado, sem prova de aritmética GPU, GPU física, memória real, execução Worker, treinamento completo, ator, qualidade, Auto ou produto.

## Identidade e literal

Somente `control_lab/core/optimal_webgpu_rvi_selective_session.py`, blob fd24bc54a70d2f63f6e81653fc77801e4cc6e6fd, SHA256 4eb4979c5df8c6b694d5bb870d4e52a83480014eab8d90c917d02af0f9b0323d; e `tests/unit/f1/test_webgpu_rvi_selective_contract.py`, blob 1a12e4b6cd815946f4725ed6d40606f3e8d9789d, SHA256 36a14182727a844a295bbb7bbbc9ebcd84cc987c636d087ea2c1ef55bf94ada4. F9 conferiu hashes locais, conteúdo, FETCH_HEAD/tree e estado inalterado. Arquivos históricos não modificados. Primeira checagem técnica de FETCH_HEAD ocorreu enquanto o fetch do Maestro ainda não tinha terminado, sem executar gate; verificada posteriormente.

Literal:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f1/test_webgpu_rvi_selective_contract.py tests/unit/f1/test_webgpu_rvi_contract.py
```
F9 rc 0; governança 392/436/33, 424 Python strict Ruff e 1.982 blocos legados/141 arquivos. 34 passed em 2,38 s, literal total 3,2117 s, stdout+stderr 216 B SHA256 6e43bbecc8a48973176a1646099192a7bdfab25e224c87eadcf6a43e8a41996c. CPython venv com acomodação somente leitura PYTHONDONTWRITEBYTECODE=1, RUFF_NO_CACHE=true, PYTEST_ADDOPTS="-p no:cacheprovider -s", OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1. Sem skip, modificação de comando/teste ou trabalho numérico. Tempo do gate não é benchmark.

## Parecer V1 histórico e correção V2

F1 V1 preflight 33/33, porém F9 changes_requested por contraprova de isolamento: descriptor devolvia view com `np.shares_memory` true e mesma `.base`; modificar `descriptor.physical_raw.base.shape=(5,25)` alterou metadado do backing ndarray interno de (125,) para (5,25). Shape da view interna e bytes matemáticos não mudaram, logo não afirmar corrupção numérica. Contrato de dados destacados sem referência transferível, contudo, falsificado. V1 não publicado como candidato, source SHA256 88643da96df6f0ece3b8e3d16368b32459a374a25334034ea7daa8ec4e6b255d, testes 281f2434d495d227f4fea358c2f836cb94f9b5c3b349a092d251492c3eefa556. V2 implementa cópia profunda de containers e bytes independentes imutáveis de cada ndarray, dentro da reserva host preexistente; compara representação por bytes exatos, preserva signed-zero. Regressão explícita de alias/metadados e liveness após close. Nenhuma mudança de física, limiar, algoritmo, capacidade ou orçamento. F9 independentemente confirmou `np.shares_memory` false e .base distinta em cada array, além da mutação de metadado externo isolada. V2 é a única versão aprovada.

## Identidade física e reserva conservadora

RVI01 seis DTOs exatamente tipados (ring/VANT × seeds0/9/17), mobile C256 único, seis estados e dois comandos; cenário unitário e caixa, sem GN/LQR, MLP6–14–14–1. Guarda fixa 1e-4, só A mask_only, sem treino/Adam. Snapshot caller p é estrutural, não autenticado como resultado de treino; F9 regenerou snapshots CPU RVI01 verdadeiros e conferiu seus bytes, não prova origem GPU. Física raw f64 original extraída de IR e modelo, não de truncamento: K slots de constantes IR (não constantes zero), limites de estado e alvo, centro e escala raw, limites de ação, nominal, dt e quadraturas 1/2,1/3,1/6. Layout segue prefixo legado RVI03 (K+46). hi=f32(raw), lo=f32(raw−f64(hi)), residual=raw−(f64(hi)+f64(lo)). Hash primário sobre bytes raw f64 originais, secundário representado FP32 promovido distinto, hash residual, hash metadado e dtype/shape/identity; residual não é garantia de representação exata. Dois buffers extras (physics_hi_lo readonly binding4, guard_metadata storage binding5), staging total 128 palavras f32 por linha (512*C bytes) e incremento 400*C sobre staging base. Metadados por linha 100 f32 palavras: status/minabs/initial score/action/du original e usado/máscaras/h/k original/hi/lo/reservados zero. Sem leitura intermediária ou execução GPU neste pacote; P03 deve demonstrar ABI real compatível.

Inventário independente derivado a partir de RVI02 aceito, preservado integralmente, incluindo modelo, input/output/staging/scratch, splits, targets, permutação/índice, network, regressão e tapes, progress/checkpoint. Um inventário base multiplicado por seis para coexistência dispositivo/host, margem 8 MiB, referência R. Extras explícitos E=8(K+46)+400C+400C; local DS modelado L=4(K+128)8C; extra dispositivo 2(E+L), extra host 4E+2*8(K+46)+2 MiB. A sessão isolada pode utilizar menos buffers, mas nenhum preço real de heap medido; P03 não pode exceder inventário sem novo prereg.

| Perfil | K | Ref R (B) | Base (B) | Extra device (B) | Extra host (B) | Total (B) | Residual raw hi+lo max |
|---|---:|---:|---:|---:|---:|---:|---:|
| ring |79|12502976|56008432|3803088|2922352|62733872|3.3306690738754696e-16|
| VANT |70|12520576|52486872|3655488|2921920|59064280|1.0658141036401503e-14|

Ambos abaixo de 64 MiB=67.108.864 B. Sem resize, shrink, fallback ou ocultação de custo. Limites reais de tamanho de buffer/binding, workgroups (>=26 conservador), invocations e workgroup size x >=64, 6 storage bindings, max de inteiros e cap por perfil. Testes recusam cap0; cap necessário−1; limite 5 storage bindings, invocations63, workgroup63, groups25, staging e storage insuficientes; bool/fração/absurdamente grande, dtype errada, noncontiguous, nonfinite, overflow. Signed zero hi/represented preservado; residual pequeno não implica certificação de sinal.

| Perfil | SHA256 bytes físicos raw f64 | SHA256 representado f32→f64 |
|---|---|---|
| ring | beeb0c0e20aed4c240aa4afbfff71b61ae1fbaaffb51f0885ece6f968676c4d1 | da3b93ea7232728f485528e7b8fb0fbb61eff8187b3dea82a612f3d8c35923d4 |
| VANT | 2ccc0bb831aeb97aa621ab422a5bf8f302a70423283da2f5c2ffbf564b6352d0 | d90e796e5c01961a332e6580bffdbaf04f0176f45e6a3c6826b93ebe810294c9 |

## Verificação F9 suplementar independente

Pré-aceite V2, script independente SHA256 d524a4238db4e4ea2094ce283afa780cde2fa1c8051af831dd9a7908fc56cd4b rc0, com mesmos hashes fonte/teste do candidato final. Regenerou todos os 18 snapshots CPU de RVI01: seis DTOs × estados congelados antes de update1/2 e final, parâmetros 1292 B binary32 LE, nenhum treino dentro da sessão. Recalculou raw físico e hi/lo/residual/represented byte a byte sem helper P02, splits reais, cap total usando soma do inventário original e fórmula explícita. 18 sessões aceitas exatamente no cap, cap−1 recusado antes da chamada de sampling (fault injection exclusivamente para demonstrar ordem da rejeição), 120 chunks completos como 7+7+6 por seed, 730 recusas tipadas sem avanço indevido: offset, geração bool, stale/foreign, tentativa de alegar GPU, completude inválida; adicionalmente big-endian/negative stride/nonfinite. Sem tratar receipt estrutural como atestado GPU.
- Todos os arrays retornados independentes e imutáveis (shares_memory false), backing shape externo mutável não alcança interno; identity/data revalidados, bytes de pesos/splits/física idênticos.
- Seis braços de abort (cancelled/device_lost/timeout/invalid_readback/resource_limit/numerically_uncertain), último chunk estrutural completo retido, sem aceitar finish tardio, sessão fechável.
- Sessão RVI02 real aberta out-of-band enquanto seletiva existe torna operação seletiva recusada; cleanup seletivo autorizado e RVI02 preservado, depois ambos registries zero. Isso é guarda de protocolo observada, não mutex global para chamadores arbitrários; F7 deve garantir isolamento do Worker dedicado.
- Cancel/close/foreign/stale e cap/refusal observados apenas em CPU; nenhuma prova de fault real GPU ou redução de readbacks.
- Comparação de metadados, hi/lo e parâmetros raw usa bytes exatos, não valores aproximados ou expectativas derivadas do candidato. Roster e fórmula congelados antes dos resultados.

## Disposição

P02 aceito apenas como contrato estrutural e reserva modelada; P03 e P04 podem preparar candidato isolado com A fixo, mesma ABI e limiar, sem modificar RVI02/RVI03/RVI04 aceitos/negativos. P04 deve validar device/Worker software real, conformance, snapshots independentemente regenerados e efetiva divergência real de sinal/derivada corrigida; sem isso ND. Não interpretar este aceite como GPU, produto, física, heap/RSS, tempo, robustez, treinamento u40, ator, qualidade ou Auto. RVI04/04A PENDING negativos preservados, A3 sem uso, RVI05/06 bloqueados. Q01 e P01 permanecem em seus escopos; futura integração full training depende nova disposição explícita do coordenador após P04. EPI/MEPI/stable/Auto intactos.
