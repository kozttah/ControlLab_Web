# Parecer F9 · WP-P13-PERF-07-F9-BENCH

O relatório `docs/audits/FASE_13_PERF_RUST_BENCH.md` identifica a revisão medida, os hashes dos artefatos, a configuração de execução, as tentativas brutas em CSV e as estatísticas reprodutíveis. O hash da revisão que inclui este pacote de evidências é informado abaixo separadamente do binário de navegador medido. Nenhum resultado nativo foi confundido com Wasm ou com publicação no Pages.

Árvore candidata `217bccd866d8bbea93f890aca1fd88e1bc8d045b`, patch SHA-256 `006f5adbb35857573c8941665750f584d9d9b432b617fff8cfcfc5894aec5c97`, sobre a correção nativa `22de4a07d730d5a4462756a44059b510c286c867`. Os relógios são do build de produção `244cdc3c68b7f236c503555b4ef100702b1d5540`, manifesto `db2166d20061486793ca30d98f5ca29b8cd41d701d5c1bd03077ed34d03564ce`. A ABI Wasm binária tem o mesmo SHA-256 `70685e86c54528b825cb7a28824c5ccb402c8fddefcde6b5a29491f1699da81e` no rebuild para regressões do candidato corrigido, manifesto `eb1b9b49815d7669f1c7a103c83fd292f08d27c8ba381820ccc1d1e8cfdfdd52`; o segundo build não recebe os tempos do primeiro.

40/40 pares, oito células com cinco pares cada. As razões medianas curto OFF/ON são 2,830×/3,204× (6D), 7,847×/7,988× (12D) e 14,085×/13,362× (20D). VANT completo OFF/ON: 3,282×/3,370×, com 4/4 chegadas e permanências em todo braço. O alvo de 10× foi medido apenas para 20D; o piso de 3× não se confirmou em 6D curto sem GN. O benchmark não altera motor padrão, política Auto ou stable e não certifica aceleração em outro navegador/dispositivo. A medição do ator inclui diagnóstico obrigatório, e mediu-se também a repetição isolada.

Gate registrado: `python scripts/project_governance.py && python -m pytest -q tests/wasm/test_rust_worker_execution.py tests/performance/test_meshless_worker_perf.py tests/e2e/test_rust_phase13_reopen.py`; governança validada e 8/8 testes, sem skips (61,66 s). Este último inclui conservador Auto, Python com artefato indisponível, Rust forçado real com/sem GN, treino D ativo e falha fechada quando o módulo recebe 404. Todos os testes existentes no arquivo histórico foram preservados. Dados integrais (sem publicação no Git) SHA-256 `016f420e5c92165dd98f4f3e9900795452d24f219852f6eb9d402ac210e7be88`.

## Checklist do Apêndice E

| Item | Área | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | Contrato existente | Treinos e diagnósticos passam pela interface e pelas operações oficiais de Worker, sem mudança em DTO ou ABI de produto. | CONFORME |
| 2 | Diagnóstico | Motor efetivo | Python sem contagens Rust; híbrido com contagens reais reconciliadas; diagnóstico de política permanece Python. | CONFORME |
| 3 | Referência | Pareamento | Igualdade dos DTO científicos, amostras/configurações fixadas, tolerâncias rtol=1e-7/atol=1e-8 e rastros da planta fechada. | CONFORME |
| 4 | Independência | F9 | Execução e fixture sem alterações no produto; construção e manifesto próprios, alternância AB/BA e revisões registradas. | CONFORME |
| 5 | Ownership | Escopo F9 | Alterações somente em testes de F9 e evidências/documentação permitidas; nenhum motor/política alterado. | CONFORME |
| 6 | Ambiente | Chromium/Pyodide | Local /preview/ com assets reais, arquivos verificados, dados separados de eventuais verificações posteriores de deploy. | CONFORME |
| 7 | Compatibilidade | Aceites anteriores | Casos históricos preservados no arquivo de regressão; padrão/Auto conservador e contratos permanecem inalterados. | CONFORME |
| 8 | Evidências | Protocolo | Tentativas, negativas e detalhes de mediana/IQR, contagens, admissibilidade, erro numérico e chegada/permanência no relatório. | CONFORME |
| 9 | Maturidade | Critério de desempenho | Ganho julgado perfil a perfil; resultados abaixo de 3× ou sem paridade não qualificam; nenhuma promoção global de Auto. | CONFORME |
| 10 | Limites | Escopo das conclusões | Faltas e recusas mantidas; ganho de ensino/qualidade ou de hardware/browser não ensaiado não foi inferido. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9, revisão da implementação F1/F6/F7 e execução do banco de ensaios.
- Commit SHA auditado: `2563b7c27a5fd9e69065b508b05fc96ee6c17de8`.
- Data (UTC): 2026-12-20.
- Veredito F9: accepted no escopo do benchmark e suas limitações, sem promoção geral do motor automático.
