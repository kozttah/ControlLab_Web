# Handoff F9 — WP-P13-WG-I02-F1-CONTRACT

**Parecer:** accepted (escopo privado I02, V2). **Base:** 2ae22ad6e362d0e507403ed738b97d4a9d2e26ef, tree e4d39a71a8abcc8f2ee5d34fefa5c957c2c1b449. Candidato auditado `65052aef92664772f15cfaaa11ece57c20555abd`, árvore `109e8a7c4b2a8a6eb64f102c74ad76c33e0ff6ba`. Requisito: ADR-WG-P13, seção I02 de docs/architecture/FASE_13_WEBGPU_INTEGRACAO.md; CL-DIR-001 Apêndice E. Frente autora F1 Core/IO, revisora independente F9.

## Arquivos exatos aprovados
- control_lab/core/optimal_webgpu_contract.py, SHA-256 5c83d8fe2a05f7ce076af1b1a93b250ed77d92e5ff6a7d39edf1b2a24678665f; Git blob 22c650de4962c33b17d5b24b295b2ad365a36b18.
- tests/unit/f1/test_webgpu_optimal_contract.py, SHA-256 5077892fc2c73aa8abb0b0bb480a11adf005a39a67789e13e05fe1b2ff105862; Git blob 15bcfa980107fc4298d191411bea2800c3ae4d20.

## Evidências e limites
F9 baixou independentemente o arquivo fonte do SHA base e comparou SHA-256 de todos os arquivos existentes com a candidata F1: zero arquivos da base alterados, dois arquivos novos. Reconstruiu a candidata com estes dois blobs. Executou a aceitação literal: python scripts/project_governance.py (366 aceitos, 33 corretivos, 395 work packages), python scripts/check_python_format.py (Ruff 0.11.13, 1982 blocos legados em 141 arquivos, 387 arquivos estritos), python -m pytest -q tests/unit/f1/test_webgpu_optimal_contract.py (55/55). Na reconstrução independente, rodada combinada dos 55 novos +62 regressões (test_optimal_control_rpc.py, test_optimal_control_contract.py, test_optimal_rust_contract.py, test_rust_execution_contract.py, test_rust_meshless_rpc.py): 117/117, zero falhas. Aviso de depreciação do plugin anyio/pytest sem impacto. F1 informa 114 regressões próprias; o número independente é 62.

V1 teve changes_requested depois de 39 testes passarem: fallback silencioso, disponibilidade contraditória, quatro leituras para uma linha e referência não classificada. V2 corrige os quatro contraexemplos, acrescenta estado pending/complete/incomplete e contagem unfinished_rows, impede enumeração por subclasses que forjam igualdade, classifica replay f64 de linhas aceitas separadamente de buscas integrais de referência. Verificação independente combinatória (65.610 combinações pequenas de estado, disponibilidade, contadores e razões): 128 observações válidas respeitaram todas as invariantes classificatórias e 65.482 foram recusadas tipadamente. Sem oráculo de hardware; valores esperados derivam das relações de contagem e não de outra execução do código. Nenhum consumidor do novo módulo fora do teste. O contrato é exclusivamente privado, versão optimal-webgpu-private/1.0, não cria schema JSON de RPC/projeto, não implementa autorização de execução nem validação numérica/certificação. Uma observação interna não constitui atestado de dispositivo. Linha aceita exige replay f64 e deve ser contada uma vez por grupo; somente leitura não confere contribuição. Uma etapa incompleta não autoriza commit de saída. O limite seguro de inteiro JSON e o máximo de uma leitura não vazia validada por submit são parte desta proposta estreita.

## Checklist (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | F1/F9 | aceite do contrato privado F1/F9 exato para futura implementação F6/F7, preferência explícita e recusa incondicional antes dos gates; nenhuma nova API pública. | CONFORME |
| 2 | Status/diagnóstico/proveniência | F1/F9 | estado explícito, razões tipadas, recurso desconhecido None, contador solicitado/efetivo separado, sem fallback silencioso ou contribuição sem replay. | CONFORME |
| 3 | Testes prévios à otimização | F1/F9 | 55 casos de contrato e negativos; nenhum kernel ou otimização numérica neste pacote. | CONFORME |
| 4 | Confronto independente | F1/F9 | reconstrução da base, regressões e invariantes combinatórias F9; V1 reprovada antes de V2. | CONFORME |
| 5 | Ownership | F1/F9 | somente dois arquivos novos F1; nenhum mock, fixture ouro, tolerância, schema vigente, código F6/F7/F8, EPI ou histórico alterado. | CONFORME |
| 6 | CPython/Pyodide | F1/F9 | contrato puro Python validado em CPython; não existe consumidor Pyodide/Worker de solver, portanto nenhuma afirmação de execução browser neste aceite. I04 exigirá teste real. | CONFORME |
| 7 | Schema/migração | F1/F9 | nenhum contrato público/persistido foi alterado, nenhuma migração necessária; versão privada separada. Enum público continua python/rust_wasm/auto e o novo motor não entra por DTO público. | CONFORME |
| 8 | Artefatos | F1/F9 | hashes e comandos acima, 55/55 gate, 117/117 combinado, 65.610 casos combinatórios; nenhum benchmark neste pacote. | CONFORME |
| 9 | Experimental | F1/F9 | não disponibilizado na UI, no solver nem no Automático; a opção privada válida recebe UNSUPPORTED_MODEL com reason gate_closed. | CONFORME |
| 10 | Limitações | F1/F9 | nenhuma attestation real, certificação numérica, interface assíncrona, GPU física, medida de recursos ou vantagem de desempenho demonstrada. Preservar I03/I04/I05/I06 como gates separados. Qualquer futura extensão de schema/versionamento ou contagens requer revisão F9. | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Revisor independente: F9, distinto da frente produtora F1.
Commit SHA auditado: 65052aef92664772f15cfaaa11ece57c20555abd.
Data (UTC): 2026-12-24.

**Decisão:** aceitar somente os dois blobs descritos e escopo privado. Não promover WebGPU a motor, não inferir execução real, não alterar o Automático, não reabrir Rust MAX nem EPI. Atualização de PROJECT_STATE, registro da cota e push atômico cabem ao Maestro, após conferir pai remoto.
