# Handoff e parecer F9 — `WP-UX11-04B-F8-SISO-NYQUIST-RLOCUS-DISCRETE`

- **Frente produtora** — F8, com F3 para o motor científico e F1 para o RPC.
- **Escopo** — CL-DIR-001, R-07, R-26, T-FREQ-01, T-FREQ-02 e T-UI-01, e CL-UX-DIR-001 §9.2.1. `PROJECT_STATE.json` referencia os dois primeiros testes pelos identificadores históricos `T-FR-01` e `T-FR-02`.
- **Dependência** — `WP-UX11-03-F8-SISO-CHARTS-NYQUIST-DISCRETE-RLOCUS`, aceita pela F9.
- **Superfícies auditadas** — `control_lab/frequency/siso/` e `tests/unit/f3/` (F3), `control_lab/core/rpc.py` e `tests/unit/f1/` (F1), `web/charts/scientific_chart.ts`, `web/features/siso_workspace.ts`, `web/features/views/siso_view.ts` e `tests/unit/f8/` (F8), `tests/oracles/` e `tests/e2e/` (F9).
- **Contrato** — `frequency.eval_response` aceita `include_nyquist_contour: true`. A resposta inclui segmentos ordenados com origem, imagem complexa, frequências em rad/s quando aplicáveis, ponto crítico, P/N/Z, motivo, diagnóstico e proveniência. Sem solicitação, os consumidores existentes recebem a resposta habitual.
- **Hipóteses e maturidade** — Malha SISO racional própria com coeficientes reais. Na realimentação negativa o ponto crítico é −1. Na positiva é +1, com as margens convencionais identificadas na bancada como referência de realimentação negativa. O domínio instável está à direita, N horário é positivo e Z=P+N. A conclusão refere-se ao modelo de malha analisado.
- **Riscos e bloqueadores** — Atraso exato, cancelamento polo-zero, ganho direto degenerado, proximidade do ponto crítico e resolução numérica insuficiente podem impedir a conclusão. A aproximação racional de Padé é identificada e seu resultado limita-se à aproximação. A prévia exibe a faixa selecionada; o critério é calculado na confirmação. O recorte de tela tem aviso visível e preserva o contorno de cálculo.

## 1. Oráculo independente e geometria

A F9 registrou as raízes em forma fechada antes dos ensaios, verificou-as por substituição em D e D+B e confrontou a contagem por interseções orientadas com a semirreta real de −∞ a −1. Duas janelas e grades de 49 e 501 pontos verificaram independência da faixa da tela. O oráculo conferiu a continuidade entre segmentos e as respostas ao longo dos eixos, e inverteu as funções racionais para verificar a geometria do semicírculo e dos desvios. A suíte confrontou DC e ±π/Tₛ quando livres, o sentido do percurso, a exclusão de polos no eixo e no círculo e a separação de desvios em pares ressonantes.

| Caso de referência | Indentações | P | N | Z | Resultado |
| --- | ---: | ---: | ---: | ---: | --- |
| CT 2/(s+1) e CT bipróprio estável | 0 | 0 | 0 | 0 | Estável |
| CT k/(s−1), k=2 | 0 | 1 | −1 | 0 | Estável |
| CT k/(s−1), k=1/2 | 0 | 1 | 0 | 1 | Instável |
| CT k/(s−1), k=1 | 0 | 1 | — | — | Fronteira |
| CT integrador e par ressonante amortecido | 1 e 2 | 0 | 0 | 0 | Estável |
| CT ressonador puro | 2 | 0 | — | — | Fronteira |
| CT zero de fase não mínima em +1, k=2 | 1 | 0 | +2 | 2 | Instável |
| CT mesmo zero em +1, k=1/2 | 1 | 0 | 0 | 0 | Estável |
| DT estável e DT polo de fronteira em z=−1 | 0 e 1 | 0 | 0 | 0 | Estável |
| DT polo fechado fora do círculo próximo à frequência de Nyquist | 0 | 0 | +1 | 1 | Instável |
| DT k/(z−1,2), k=0,6 | 0 | 1 | −1 | 0 | Estável |
| DT k/(z−1,2), k=0,1 | 0 | 1 | 0 | 1 | Instável |
| DT k/(z−1), k=1/2 | 1 | 0 | 0 | 0 | Estável |
| DT k/(z−1), k=5/2 | 1 | 0 | +1 | 1 | Instável |
| DT k/(z−1), k=2 | 1 | 0 | — | — | Fronteira em z=−1 |
| DT −1/[2(z²+1)] | 2 | 0 | 0 | 0 | Estável, polos fechados ±j/√2 |

## 2. Evidência em CPython, Pyodide e navegador

- `python -m pytest -q tests/unit/f1 tests/unit/f3 tests/oracles/test_siso_nyquist_independent.py` — **263 aprovados**. Os **26 testes independentes** incluem 19 contornos e 7 cenários inconclusivos de escopo (atraso, função imprópria, cancelamento e ganho crítico no infinito).
- Job B com dependências fixadas pelos arquivos de lock — **791 aprovados** em `core_no_sdp` e **492 aprovados** em `sdp_available`, zero skips.
- `npm --prefix web run typecheck` — **aprovado**. `node scripts/run_web_tests.mjs --scope f8` — **103 aprovados**. `npm --prefix web test` — **186 aprovados**.
- `npm --prefix web run build` — wheel do motor construído e **42 ativos locais verificados**. SHA-256 do manifesto do candidato `78e5b1f7d40a24b38bc5b38971d024376f6f5946a8238022926a7ac3ebb686c7`.
- `python -m pytest -q tests/e2e/test_siso_nyquist_contour.py tests/e2e/test_gatecd_interactions.py` em Chromium — **24 aprovados** em Chromium 153.0.8010.0 (39,86 s, zero skips).
- `python -m pytest -q tests/e2e/test_siso_nyquist_contour.py` em Firefox — **22 aprovados** em Firefox 153.0 (47,54 s, zero skips).
- Regressão da vertical de identificação e SISO em Chromium — os 27 testes do conjunto `test_siso_nyquist_contour.py` e `test_id_siso_verticals.py` passaram na rodada anterior ao ajuste tipográfico final.
- `python scripts/verify_fixtures.py` — **11 schemas válidos, 7 fixtures ouro com SHA-256 intacto e 4 exemplos válidos**. `python scripts/project_governance.py` e `git diff --check` passaram antes da atualização de status. A comparação com o commit base mostrou nenhum diff de fixtures, schemas ou tolerâncias de oráculos existentes.

O Playwright usa o worker Pyodide do bundle, verifica os hashes dos ativos, opera a aba SISO real e impede aprovação quando há requisições externas. Os 19 casos de referência verificam os mesmos vértices em SVG e no contorno completo usado para a contagem. O navegador verifica distinção dos trechos, laço no plano da resposta e ausência do círculo-guia no Nyquist, círculo central 1:1 no Lugar das Raízes discreto, inspeção por clique, margens de ganho e fase, atualização via teclado, mensagens acessíveis e ausência de conclusão de estabilidade na fronteira ou no atraso exato. O harness produz `reports/browser/nyquist-<navegador>-<caso>.json` com browser, manifesto, polos de referência, contagem, segmentos, recorte e tempo de acionamento até o resultado. A mediana por caso foi de 66 ms no Chromium (51–183 ms) e 120 ms no Firefox (88–538 ms), nos 19 casos de cada navegador.

## 3. Checklist do Apêndice E

| # | Item | Evidência F9 |
| --- | --- | --- |
| 1 | API testada contra o contrato F1/F9 e fornecida à F7/F8 | A suíte CPython valida o envelope contra o schema RPC. Playwright consome o mesmo campo opcional pelo EngineClient e renderiza o resultado na bancada F8. |
| 2 | Status, diagnóstico e proveniência também na falha | RPC anexa status, motivo, diagnóstico e proveniência do contorno. A interface anuncia fronteira ou condição inconclusiva, e preserva a resposta em frequência disponível. |
| 3 | Referências analíticas anteriores à otimização | As raízes fechadas e valores P/N/Z prescritos pela §9.2.1 foram declarados nos testes antes dos ensaios do motor. |
| 4 | Confronto independente | Substituição em D e D+B, cruzamentos orientados da semirreta, inversão da imagem das indentações e comparação afim de todos os vértices do SVG. |
| 5 | Ownership e integridade das referências | Caminhos de cada frente verificados contra `CODEOWNERS` e o `allowed_paths` do pacote. Fixtures assinadas e oráculos anteriores conferidos por comparação Git. |
| 6 | CPython e Pyodide no domínio anunciado | O mesmo conjunto de polos, contornos, critérios e casos de fronteira foi validado em RPC CPython e na aba real em Chromium e Firefox. |
| 7 | Alteração de schema versionada e revisada | Campo opcional dentro do objeto `result` do envelope existente. O envelope oficial passa na validação e a resposta comum da operação mantém compatibilidade. |
| 8 | Logs, matriz e medições | Saídas e matriz analítica acima. Os arquivos JSON de navegador registram manifesto, versão, resultado e tempo por caso, sem criar meta de desempenho para esta correção. |
| 9 | Método experimental identificado | O critério tem escopo racional explícito. Padé é identificado como aproximação e os guias de segunda ordem retêm classificação heurística. |
| 10 | Limitações rastreadas e mensagens adequadas | O escopo fica registrado na §9.2.1 e neste dossiê. Atraso exato, cancelamentos, casos impróprios e criticidade têm diagnóstico; o recorte é anunciado e a prévia exige confirmação antes de apresentar o critério. |

## 5. Assinatura da auditoria independente

- **Veredito F9**: accepted
- **Revisor independente**: `f9-integration-qa`
- **Commit SHA auditado**: `4c4e46c2fdbbb30199b9deebe4861c25448c5576` (base da árvore candidata, identificada pelo manifesto acima)
- **Data (UTC)**: 2026-11-28T18:38:48Z
