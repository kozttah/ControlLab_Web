# MAX04 · Contrato do lote RK4 do GN na GPI convencional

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
- Parecer F9 independente ainda pendente.
