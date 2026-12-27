# Parecer independente F9 — WP-P13-WG-RVTPH02-F6-PRIVATE-COMPARATORS

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Módulo F6 aditivo privado, somente DTO Q01 pilot seed0 exato, não registrado no RPC, entry points prepare/run/quality. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Hash raw bridge e typed fixos, recusa pública real antes da chamada, engine solicitado/efetivo, fallback rejeitado, contadores de teacher/Adam observados no stock, hashes de params/m/v e histórico; params não fazem parte do recibo público. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Roster RVT02/RVT05 já congelado, contagem determinada de updates/splits/clock/teacher final, seleção/DTO alterados e contadores Rust parciais recusados, sem novo limiar ou ajuste matemático. | CONFORME |
| 4 | Confronto independente | Sim | F9 literal 7/7 com treino completo Python e snapshot histórico CPython recuperado; qualidade externa 4/4 elegível e zero 0/4; inspeção independente dos recibos históricos e código de ponte. | CONFORME |
| 5 | Ownership e expected values | Sim | Dois arquivos permitidos F6; nenhum fixture histórico, fonte matemática, tolerância, EPI/MEPI, Auto, produto ou stable alterado. | CONFORME |
| 6 | CPython/Pyodide | Sim, escopo privado CPU | CPython 3.12.16 NumPy 2.3.5 e Node/Pyodide 0.27.5 NumPy 2.0.2, treino Python real completo. Não equivale a Worker browser real nem Rust WASM. | CONFORME |
| 7 | Versão e migração de schema | Sim | Nenhum contrato público alterado ou migração necessária; uso sob envelope privado Q01 já congelado. | CONFORME |
| 8 | Evidências e resultados | Sim | Fonte/teste exatos, hashes, literal, contagens, qualidade/histórico e desvios de runtime abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Comparador privado CPU e contrato estrutural Rust, não benchmark físico, prova de execução Rust, ator, promoção Auto ou produto. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Primeira versão recusada por formato no gate estrito, versão format-only verificada; contagem 1534 de ativos treino corrigida antes do freeze conforme histórico; Rust real, hardware e perfil browser reservados PH03/04, ausência de hash bitwise cross-runtime documentada. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA de comparador CPU; não implementador F6.
- Commit SHA auditado: 9cd7bd258898fb0ca7e2449bc397da435af9db4f
- Tree auditada: af74c4a5e2f443fd85d36ba29f0cdbeb203a5c37
- Base imediata: e98de45c18dc715479be6cd14572b17718a68860, árvore c1e9d69ee897b77e233a6016c7db7be1b06baefe (PH01 aceito). Comparação remota independente base → candidato: 1 commit ahead, 0 behind, exatamente os dois caminhos PH02 adicionados, 342 + 143 linhas.
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: comparador privado Q01 critic-only Python cientificamente verificado em CPU, contrato estrutural fail-closed para integração Rust; execução Rust browser real e medição física ainda não demonstradas neste pacote. Sem autorização para inferir performance, promover Auto ou modificar ator, EPI/MEPI, stable e produto.

## Identidade e literal, negativas preservadas

A revisão de código mostrou chamada direta intocada `actor_loss_train.train_harmonic_vi(problem, critic_only=True, engine=...)`. Somente dois paths aditivos F6; nenhum código histórico alterado. Confirmei diff remoto e blobs com o candidato local:

- `control_lab/optimization/optimal_control/webgpu_rvt_physical_reference.py`: blob060214e53bf307cf0db3040dc0e4a94122720430, SHA256 2afe4e9769d0cf9fe8dffa852b8d80efef7c64949a8e6025463bee943ab53b89.
- `tests/unit/f6/test_webgpu_rvt_physical_reference.py`: blob204112c716d9533178176ad0c390d272a346f81c, SHA256 e4f710cd8fe2cfb4665c0ec92eb22155bc720ea93a5d6d466edc7b1c300d8f36.

F9 executou literal independente, em espelho local exato, CPython 3.12.16, NumPy 2.3.5, pytest 9.2.0:

```sh
python -m pytest -q tests/unit/f6/test_webgpu_rvt_physical_reference.py
```

7 passed in 35.00 s; log SHA256 ad6a1b3f34e1986121c18201eb9facb0db87b8140617879d75c979b5151e3564. Lint e formato dos dois novos paths Ruff 0.11.13 com a configuração `pyproject.toml` real: ambos PASS, 2 already formatted. F6 literal separado 7/7 in 35.25 s. Antes da correção de formato, F9 literal 7/7 in 34.65 s mas Ruff format --check estrito falhou nos dois arquivos (lint PASS), hashes deprecatados e4338e1d9f10a8840f7ef16266e52d526b3687461f7cd7bd17463223023f26ed e 58d2bb41edbacd0be0d49e2b9882add67bc152c722b912b3c7657c0d5a8c0993. Correção solicitada a F6, sem alteração matemática. F6 relatou negativo pré-freeze por expectativa inicial incorreta de todos os 1536 train ativos; histórico Q01 determina 1534 e literal confirmou. Nenhuma redução de carga, sem alteração de fixture ou critério baseado em resultados físicos.

## Evidência científica e integração

A whitelist exige `profile=q01`, seed0, 40 updates, K90, raw bridge e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e e typed a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e, sem troca de DTO mobile. A chamada prévia `_audit_public_budget` F1 original confirma recusa pública 4.817.664 work units > 4.000.000, estimativa 12.430.976 bytes, 2.408.832 forward e 2.408.832 reverse. O envelope experimental GPU Q01 de 96 MiB/reserva modelada 71.437.752 B permanece separado e intocado; não há alegação de medição de RAM ou autorização pública. F9 verificou 0 origens terminais nas amostras congeladas de train 1536, validation 96 e test 1 para caixa alvo ±0,3. A política do adaptador Rust exige kernel main teacher real, zero fallback/boundary scalar no próprio roster, coerente com esse domínio.

Observadores leves de `sample_splits`, `vi_targets` e `Network.epoch` capturam apenas referências/contagens/clock e snapshot hash, sem reconstruir targets, sem alterar RNG, optimizer, lógica de parada, operações FP64 ou regressão. Contexto de monkey-patch restaurado e lock liberado via finally. Cronômetro da chamada stock exclui validação/replay/quality posteriores. No CPython o literal executou 40 atualizações, 81 teacher boundaries (40 train/validation e último train fresco), 66.816 origens, 469.422 candidatos, 1534 train ativos/96 validation em cada época, 24 minibatches por atualização e 960 clocks. Checkpoint SHA 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6 idêntico ao baseline RVT05 congelado. Python solicitado/efetivo python, fallback_reason None, executed_in_rust False, sem contadores Rust. Quality FP64 em chamada separada no snapshot real: 4/4 piloto chega/permanece/admissível, 0/4 zero; testemunha de interface com mesmos parâmetros como candidato artificial não representa GPU nem Rust.

Rust é aceito estruturalmente somente solicitado rust_wasm, efetivo hybrid/true, fallback_reason None, critic_vi único, `rust_greedy_calls > 0`, greedy candidates = Rust VI rows = compose rows = 469422, retained saved RK4 rows = VJP rows >0 e nenhum scalar fallback/boundary. O mapa de kernels tem de conter retained_rk4, vi_fn, vjp_fn, greedy_fn e compose_fn, sem flags incompatíveis de terminal/refit. Fonte histórica verificável MESHLESS_WASM_PYTHON_ADAPTER / openMeshlessBridge da ponte original; os testes de contadores são negativos/estruturais, não prova do WASM. PH03 deve comprovar chamada real da ponte, contadores do runtime/ABI, ausência de fallback, trabalho e qualidade exatos, ambiente browser. Se falhar, recusar comparador Rust e reportar ND; jamais rotular Python como Rust, substituir workload ou omitir falha. Operações Python remanescentes reportadas pelo engine; nenhum ator é executado. Não houve toolchain Rust/binário local disponível para comprovação WASM neste WP.

## Node/Pyodide e evidência histórica

F9 repetiu independentemente, em Node e com a versão final formalmente pinada do módulo F6, a entrada via `py.toPy(raw)` (conversão de JSON como browser), importando wheel histórico RVT05 SHA256 67a8df995daf4d07e88d6121c161fa91fe484dfc2abfbdbb92c21c7d853a78a1 e Pyodide 0.27.5/NumPy 2.0.2, com apenas o novo arquivo F6 sobreposto. RC 0, log SHA256 f12f6f828960c71f1f15834be7ad0e4b7e90a225acbd70ca3fb81fe06319ae57. Treino completo 40 updates / 81 teachers / clock960 / 66.816 origens / 469.422 candidatos, quality status accepted, 4/4 e zero0. F6 obteve anteriormente o mesmo checkpoint/qualidade em Node no predecessor antes da formatação (log SHA256 a565b7393ea76d8eb720a8eff1e5f7ea8aeca97ac0c98d1215d705246e326692). São execuções CPU Pyodide reais mas não dedicated browser Worker nem Rust ABI real.

Comparação do recibo Node com antigo RVT05 seed0: todos 16 campos comuns de identidade (typed, IR, split64/32 e parts, física/represented/hi-lo/residual, initial64/32 e roster) coincidem; raw_hash distinto apenas porque o histórico do produtor guarda canonical typed e o Node armazena raw bridge; `bridge_raw_hash` histórico e16f4fa... corresponde exatamente. Checkpoint Node b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210 diferente de CPython 860187...; mesmos custos e elegibilidade, 3/4 hashes de trajetórias históricos cross-runtime iguais, quarto distinto. No mesmo Node, as duas políticas de mesmos parâmetros tiveram hashes idênticos em 4/4. Não há requisito de bitwise cross-runtime, não generalizar para paridade de Rust/GPU ou causalidade BLAS. Zero não chega 0/4 em ambos; custos aprendidos .54/.36/.36/.54, todos finite/reached/stayed/window_completed/admissible, outside=exits=0. Nenhum tempo local constitui ganho físico.

## Disposição

PH02 aceito apenas comparador CPU privado e contrato de integração fail-closed. PH03 continua obrigatório para pacote portátil e execução real browser, identificação de artefatos e evidência Rust efetivamente utilizado, com medição isolada e qualidade fora do relógio. PH04 permanece condicionado a dispositivo físico explicitamente atestado e recibos reais, equivalência científica audit/lean e cinco rodadas aquecidas completas prospectivas; uma tripla é observação, não qualificação robusta. Preservar aceites históricos, falhas e escopo. Não alterar Auto, produto, ator, stable, EPI/MEPI.
