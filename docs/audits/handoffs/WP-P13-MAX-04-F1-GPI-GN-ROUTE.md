# Handoff — WP-P13-MAX-04-F1-GPI-GN-ROUTE

Candidato F1 sobre `cfc7bfd02b2c015460fe23d9feeb6c52e3ad08b2`, com MAX03 já aceito. Não constitui promoção de Auto, aceite MAX04 pela F9 ou medição de desempenho.

1. O Worker sinaliza intenção privada no RPC interno; o usuário continua com `use_gauss_newton`.
2. O F1 só conecta o lote sob Rust explícito, GPI convencional normalizada, GN ligado e treino sem fases, após checar a capacidade do grupo caixa/ponto.
3. A cópia do grupo é local ao pedido. Python, Automático, VI, GPI direta, payload e arquivo permanecem iguais.
4. O grupo caixa requer propagação RK4, e o grupo ponto requer domínio/retido e terminal LQR já elegíveis. A ausência de capacidade preserva a recusa/fallback da rota base.
5. Sem repetição em cancelamento, validação ou limite de recursos. A reserva de memória extra permanece com o guard científico F6, antes dos buffers.
6. Os subtotais `gn_batched_rk4_rows` e `gn_batched_rk4_batches` não recebem prefixo `rust_` para evitar segundo crédito para as mesmas linhas; `gn_scalar_recheck_rows` é subconjunto do trabalho host de classificação. Os demais contadores no estágio GPI registram solicitações e aceites, não um kernel GN completo.
7. O candidato não promete lote executado em pedido legitimamente sem stencil nem afirma velocidade. Coordenar gate de tempo separadamente com F9.
8. Gates leves: formato global e teste focado no contrato. O comando registrado no PROJECT_STATE seleciona `test_rust_max_gpi_gn` em `tests/unit/f1/test_rust_cov_route.py`.
9. Gate adicional não cronometrado, só após liberar capacidade: build oficial; em processos separados, `python -m pytest -q tests/unit/f1/rust_max04_gpi_rpc_browser.py tests/unit/f7/rust_point_gpi_browser.py` e `python -m pytest -q tests/unit/f1/rust_max04_gpi_absent_browser.py` (fixtures Playwright síncronos separados). Exercita Worker/RPC de produção com caixa/ponto, GN ON/OFF, Python/Auto, ABI ausente/404 e cancelamento seguido de replay, sem sessão privada nem mock do ciclo de treino.
10. Assistência test-only da F7 em `tests/unit/f7/rust_point_gpi_browser.py`: o oráculo exige as linhas RK4 GN do estágio composto sem atribuir álgebra ou aceitação ao Rust. A suíte de ciência direta e o baseline congelado continuam exigindo sua referência escalar. Revisão independente e benchmark permanecem pendentes. A produção mantém o GN matemático, amortecimento, aceitação e Adam no host.

## Evidência desta candidata, sem cronometragem de desempenho

- Gate literal do pacote: governança válida, 33 regressões F1 e 15 testes selecionados de MAX04.
- Build oficial: inventário e integridade de 48 assets; manifesto SHA-256 `5925cfaaa7cd2b3bb981785777613c7cdaa9841c1f3d4138155cc0b6938c404d`.
- Chromium 158 no Worker de produção: 6/6 positivos cumulativos na suíte F1/F7 e 3/3 indisponibilidades em outro processo. Inclui paridade de pesos, ações, estados e tempos, GN desligado, Automático em Python, perdas dos exports de domínio e terminal, 404, cancelamento e repetição com mesmo hash.
- Testes negativos simulam ausência real do Wasm ou export; não há supressão de validação. A confirmação de cancelamento no Worker é na fronteira do progresso; não alega preempção durante um kernel síncrono.
- Parecer F9 independente registrado abaixo.


## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | A F9 reconstituiu a R3 sobre `cfc7bfd` e confirmou a árvore exata `a2a29ff9735496f6ed8fd72f5071d2f35a5d19c8`. |
| 2 | Gate literal: 33 testes acumulados e 15 selecionados; mypy independente 194 módulos, Ruff 0.11.13 e formatação estrita passaram. |
| 3 | A F9 conferiu 48 hashes do release e os blobs no wheel. Correções finais limitadas a estilo/lint de testes; AST idêntica e prova Chromium da revisão anterior vinculada. |
| 4 | Seis jornadas positivas independentes confirmaram caixa e ponto, GN desligado, referência Python e Auto, cancelamento e regressões cumulativas. |
| 5 | Três jornadas negativas isoladas confirmaram 404 e ausência individual de ABI obrigatória, sem resultado enganoso. |
| 6 | A intenção privada passa por despacho confiável; só GPI convencional com GN ligado e motor Rust explicitamente escolhido usa o lote. |
| 7 | Subtotais neutros distinguem RK4 das sondas e candidatos, reavaliações host e aceites, sem dupla contagem ou crédito ao diagnóstico. |
| 8 | Jacobiano, logits, amortecimento, resolução, região de confiança, decisão e Adam continuam no host; não é GN da VI. |
| 9 | A assistência F7 é test-only e autorizada apenas em `tests/unit/f7/rust_point_gpi_browser.py`, sem tocar o corpus nem gates de ciência. |
| 10 | Automático, Python, VI e direta não foram alterados. Desempenho permanece para o MAX05. |

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F1 e da assistência F7.
- Commit SHA auditado: 772d565a89b91e2937e9ac4e0a292b5c5bd5b9b3
- Data (UTC): 2026-12-21.
- Veredito F9: accepted na árvore equivalente ao candidato `ba6f9566f9b96fe98051f3f8d9ba70301da6d918`.
