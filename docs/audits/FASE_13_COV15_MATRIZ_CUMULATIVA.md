# Fase 13 — Matriz cumulativa de evidências do COV15

**Fechamento pendente.** Consolidação das evidências publicadas, não uma nova execução. Mediana e IQR da razão Python/Rust, por série e endpoint originais. Não combinar séries nem extrapolar para outros perfis.

| Série | Perfil | Mediana | IQR |
|---|---|---:|---:|
| BASE18 | Uniforme 1D | 1,912 | 0,203 |
| BASE18 | Uniforme 2D | 2,506 | 0,168 |
| BASE18 | Uniforme 3D | 3,479 | 0,204 |
| BASE18 | Uniforme 4D | 4,772 | 0,497 |
| BASE18 | Uniforme 5D | 4,659 | 0,468 |
| BASE18 | Adaptativa tensorial 1D | 2,436 | 0,104 |
| BASE18 | Adaptativa local 2D | 1,983 | 0,132 |
| BASE18 | Adaptativa tensorial 3D | 3,459 | 0,098 |
| BASE18 | GPI 6D sem GN | 1,519 | 0,169 |
| BASE18 | GPI 12D sem GN | 3,313 | 0,034 |
| BASE18 | GPI 20D sem GN | 3,212 | 0,222 |
| BASE18 | GPI direto 6D | 4,293 | 0,301 |
| BASE18 | GPI direto 12D | 16,763 | 0,348 |
| BASE18 | GPI direto 20D | 16,422 | 0,547 |
| BASE18 | VI 6D sem GN | 2,586 | 0,119 |
| BASE18 | VI 12D sem GN | 7,177 | 0,375 |
| BASE18 | VI 20D sem GN | 13,915 | 0,459 |
| BASE18 | VI quadrática 12D com GN | 4,710 | 0,448 |
| GN6 | GPI 6D com GN | 1,884 | 0,207 |
| GN6 | GPI 12D com GN | 4,149 | 0,222 |
| GN6 | GPI 20D com GN | 4,926 | 0,669 |
| GN6 | VI 6D com GN | 2,959 | 0,490 |
| GN6 | VI 12D com GN | 6,985 | 0,320 |
| GN6 | VI 20D com GN | 12,960 | 0,542 |
| LQR | Uniforme 1D | 0,849 | 0,037 |
| LQR | Adaptativa local 2D | 0,841 | 0,182 |
| LQR | VI, crítico sem GN | 6,516 | 1,568 |
| LQR | VI, crítico com GN | 1,562 | 0,147 |
| LQR | Refinamento R+B, crítico congelado | 1,443 | 0,031 |
| LQR | GPI, terminal zero / ator / sem GN | 0,880 | 0,029 |
| LQR | GPI, terminal quadrático / enumeração / com GN | 0,835 | 0,056 |
| LQR | GPI direto B1 | 1,571 | 0,291 |
| LQR | GPI direto B5 | 2,995 | 0,246 |
| VANT literal | Sem GN | 3,273799 | 0,153663 |
| VANT literal | Com GN | 3,398741 | 0,061213 |

Fontes: [BASE18](FASE_13_COV15_BASE18.md) e [pares publicados](evidence/FASE_13_COV15_BASE18.json), [GN6](FASE_13_COV15_GN6_R5.md), [LQR](FASE_13_COV15_POINT_LQR_WARM.md) e [VANT literal](FASE_13_COV15_VANT_LITERAL.md). Em BASE18, a razão de cada um dos cinco pares foi recalculada: mediana central e IQR pela diferença entre a quarta e a segunda razões ordenadas. As demais séries foram transcritas. Crítico isolado, refit e treinamento integral medem etapas distintas. No GPI convencional com GN, acelerar a propagação não demonstra que a álgebra do passo GN roda em Rust. Nos perfis LQR a evidência refere-se ao método principal e ao terminal na mesma operação declarada, não apenas a um contador terminal. Componentes Python permanecem nas rotas híbridas.

## Pendências de aceite

- **Recursos e partida fria:** o [piloto PSS](FASE_13_COV15_PSS_PILOT.md) tem quatro amostras válidas em um único braço Rust adaptativo local 2D, com lacunas (`partial_ND`). Não é pico, comparação pareada de memória ou latência fria. Falta essa comparação, com cobertura declarada e efeito do observador separado.
- **Artefato e cobertura:** vincular SHA, manifesto e ativos servidos ao candidato final. Testar fallback, cancelamento, arquivos salvos, memória e as rotas da matriz normativa antes de executar o gate.
- **Desempenho:** registrar e tratar as exceções em relação à meta original de 3×; 10× é objetivo. O resultado de 2,995× é inferior a 3×. Mediana estritamente acima de 1,5× é condição necessária, mas não suficiente, para mudar o Automático: também se exigem paridade, consistência, memória e execução real no Worker por perfil.
- **Publicação final:** completar a evidência reproduzível e atualizar README, guias, Wiki e manuais com o alcance comprovado. Esta consolidação não declara cobertura plena, não muda o Automático e não altera `PROJECT_STATE.json`.

Gate oficial, não reexecutado nesta consolidação:

```sh
python scripts/project_governance.py && python -m pytest -q tests/oracles/test_rust_cov_base.py tests/wasm/test_rust_cov_worker.py tests/e2e/test_rust_cov_ui.py tests/performance/test_rust_cov_profiles.py
```
