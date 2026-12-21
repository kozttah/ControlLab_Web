# Handoff F1 · WP-P13-COV-02-F1-RPC

Base: `533dfb1e6724f150efcf016d857d108678a80536`. Solicitação de auditoria independente; este documento não é um aceite F9.

| Item | Evidência do autor |
|---|---|
| 1. API | O dispatcher aceita mapas internos nomeados, inclusive a ponte sem malha existente. O payload só seleciona o motor; não aceita mapas de callbacks. A resolução interna de rota é comum à preparação e ao cálculo sem malha. |
| 2. Diagnóstico | Preparação anuncia apenas etapas compatíveis com operação e perfil. Rota candidata não equivale a execução. O treino mantém proveniência baseada em contagens e rejeita Rust forçado sem execução; rollout com pedido explícito registra a referência Python. |
| 3. Oráculo | Asserções independentes de que um adaptador sentinela não é invocado onde falta cobertura, e de que a fase do crítico não anuncia a do ator. |
| 4. Comparação | Casos de RPC existentes verificam critic-only/refit, chamadas Rust simuladas, histórico, cancelamento e restauração com identidades preservadas. |
| 5. Ownership | Somente `control_lab/core/`, `tests/unit/f1/` e este handoff; sem ajuste de tolerância, schemas, orçamento ou registros de aceitação. |
| 6. Ambiente | RPC CPython exercitado usando o dispatcher público da camada Python. A ligação em Worker/Wasm real aguarda os WPs proprietários; adaptadores de teste não são prova de aceleração. |
| 7. Compatibilidade | Ausência de seleção continua Python no núcleo. VI compatível mantém as mesmas exigências de ponte; GPI, LQR, diagnose e malha não ganharam capacidade. O fallback legado explícito de solve da malha fica preservado até o pacote de roteamento final. |
| 8. Testes | Comando de aceite previsto: `python -m pytest -q tests/unit/f1/test_rust_execution_contract.py tests/unit/f1/test_rust_meshless_rpc.py tests/unit/f1/test_rust_cov_rpc.py` (26 passaram). Regressões de contrato e RPC de malha, sem malha, LQR e perda do ator somadas: 159 passaram. |
| 9. Maturidade | Não anuncia ganho de velocidade nem habilitação nova. Gates e limites do WP anterior permanecem. |
| 10. Limites | Transporte/Howard/adaptativo, GPI, LQR e simulação ainda exigem provas nas frentes proprietárias antes de serem elegíveis. |

Para revisão F9: a presença de callbacks numa injeção interna não deve, sozinha, habilitar malha; valide também preparação por fase e ausência de falsas atribuições na restauração. A ponte legada pelas chaves `vi_fn` e `vjp_fn` continua compatível.
