# Handoff F9 — `WP-UX11-06-F9-PHASE11-UX-MULTIIO-AUDIT`

- **Frente responsável** — F9. Este pacote conclui a auditoria da Fase 11 conforme CL-UX-DIR-001 §9.2–9.6 e CL-DIR-001 R-02, R-09, R-10, R-13 e R-26, com cobertura de T-FREQ-01, T-FREQ-02, T-MIMO-01, T-ANFIS-01 e T-UI-01. O estado do projeto conserva os identificadores históricos T-FR-01 e T-FR-02.
- **Dependências aprovadas** — `WP-UX11-04-F8-MIMO-CONTROLLER-DISPLAY-AND-LAYOUT`, `WP-UX11-04B-F8-SISO-NYQUIST-RLOCUS-DISCRETE` e `WP-UX11-05-F8-FUZZY-ANFIS-MULTIIO-UI`.
- **Superfícies auditadas** — `tests/oracles/` e `tests/e2e/`. O dossiê é registrado em `docs/audits/handoffs/`. Os ensaios consomem os contratos RPC vigentes, a interface pública de gráficos SVG e o Workspace tipado.
- **Hipóteses e limites** — Nyquist considera malha SISO racional própria conforme §9.2.1, com ponto crítico −1 para realimentação negativa e N horário positivo. O Lugar das Raízes discreto usa `z = exp(s Ts)` e o ramo de frequência principal. As regiões de segunda ordem permanecem heurísticas. A referência ANFIS avalia inferência Sugeno estática, duas entradas, duas saídas e regressor de posto completo. A bancada MIMO apresenta o controlador sintetizado pelo contrato de espaço de estados.

## 1. Cobertura dos sete critérios

| Critério do pacote | Evidência independente |
| --- | --- |
| 1. Geometria discreta e anotações de Nyquist | `phase11_frequency_geometry.test.mjs` recupera os pontos do SVG no plano z e aplica o logaritmo para verificar ζ constante nas espirais e ωₙ constante nos dois arcos. O raio espectral é verificado pela relação com o tempo de acomodação. Para `L(s) = 4/(1+s)^3`, os cruzamentos analíticos verificam MG, MF e as extremidades do vetor até −1 no plano de resposta. |
| 2. ANFIS multi-saída com pertinências heterogêneas | `test_phase11_anfis_independent.py` reconstrói por NumPy a matriz de regressão com duas pertinências gaussianas na primeira entrada e três sino na segunda. Confronta seis regras, posto 18, coeficientes consequentes por mínimos quadrados independentes, previsões e erros das duas leis separadas em treino e validação. |
| 3. Bancadas reais e fluxo CSV | Playwright mede o aproveitamento de largura nas Abas 1, 2, 3, 4 e 7 e ausência de transbordamento em viewport de 390 px. Confere as extremidades do vetor pelo clique real, o círculo discreto centrado e isotrópico restrito ao Lugar das Raízes e as quatro matrizes de K∞ antes do registro manual. Valida o nome `5. Controle Fuzzy e ANFIS`, a leitura de arquivo CSV, a associação de colunas a entradas e duas saídas, a validação de capacidade e o treinamento pelo worker. |
| 4. Contorno, contagem e inconclusão | A referência comum a CPython e à bancada SISO usa polos explícitos, substituição em D e D+B, e interseções orientadas da semirreta a partir de −1. Compara todos os vértices projetados no SVG com os segmentos do contorno completo e verifica a comunicação visual de inconclusão. |
| 5. Indentações contínuas | O integrador tem um desvio e o par ressonante tem dois. O ressonador puro produz polos fechados na fronteira e conclusão inconclusiva. A inversão analítica da imagem dos trechos confirma a geometria dos desvios. |
| 6. Zero de fase não mínima | A referência para o mesmo zero em +1 dá P=0, N=+2, Z=2 com k=2 e P=N=Z=0 com k=1/2. O mesmo resultado é exigido do RPC e da bancada. |
| 7. Fronteira discreta | O polo em z=1 é evitado por um desvio. O caso z=±j tem dois desvios e polos fechados ±j/√2. A passagem crítica tem polo fechado em z=−1 e conclusão inconclusiva. Os testes conferem a orientação do contorno, os polos analíticos e P/N/Z onde definidos. |

As geometrias, hipóteses e casos de contorno preexistentes estão detalhados no [handoff da correção de Nyquist](WP-UX11-04B-F8-SISO-NYQUIST-RLOCUS-DISCRETE.md). O fluxo da bancada teve verificação adicional do editor fuzzy multi-saída, da capacidade e do seletor nativo FML.

## 2. Execuções e integridade

- **Build de produto** — `web/dist/release-manifest.json` SHA-256 `d7b1d6521a0390af36f01902b9e33ad78339d505a62da261ba49e1b6c6d8e33d`. Inventário e hashes de 42 ativos locais verificados. Dois builds em checkout limpo geraram manifestos e ativos idênticos aos auditados.
- **Job B com locks do projeto** — 793 aprovados no perfil `core_no_sdp` e 494 no perfil `sdp_available`, ambos sem casos pulados.
- **Job C** — 26 aprovados nos contratos do worker por Node.
- **Suíte web** — 193 aprovados com `npm --prefix web test`.
- **Aceite integral em Chromium 151.0.7922.34** — 420 aprovados (360 casos da suíte de oráculos e 60 E2E em Playwright), sem casos pulados. A suíte incluiu a atualização offline do Service Worker e a interoperabilidade com PathView e PathSim.
- **Chromium 158.0.8127.0, recorte das verticais** — 27 aprovados em identificação, Nyquist e Fuzzy/ANFIS e 2 aprovados na verificação da largura dos gráficos e das matrizes de K∞.
- **Firefox 153.0, mesmo manifesto** — 26 aprovados na reexecução das verticais de Nyquist e Fuzzy/ANFIS, incluindo a interação Nyquist/Lugar das Raízes e os quatro casos Fuzzy. Nenhum caso pulado.
- **Integridade** — o verificador de fixtures conferiu 11 schemas, 7 fixtures ouro assinadas e 4 exemplos. A comparação com a base confirma a integridade dos contratos, das fixtures assinadas e dos oráculos preexistentes.
- **Evidência reproduzível** — o harness registra navegador, hash do manifesto e resultados em `reports/browser/`, em particular `e2e-ux-workbench-mockup-fidelity.json`, `e2e-id-vertical.json`, `e2e-ux-phase2.json`, `anfis-capacity-correction.json` e `nyquist-<navegador>-<caso>.json`. Os relatórios Nyquist registram P/N/Z, segmentos, polos de referência, recorte e tempo até o resultado.

## 3. Checklist do Apêndice E

| # | Evidência F9 |
| --- | --- |
| 1 | Os testes consomem o RPC F1/F9 pelo worker Pyodide da bancada F8. O oráculo ANFIS executa a mesma operação RPC no CPython. A correção Nyquist herdada valida também o envelope do schema. |
| 2 | Os casos Nyquist conferem status, motivo, diagnóstico e proveniência em inconclusão. O oráculo ANFIS confronta contagens de amostras, posto e erros por saída. O navegador verifica mensagens de capacidade e o bloqueio do treino quando os dados são insuficientes. |
| 3 | As referências partem de cruzamentos e polos analíticos dados na especificação e de duas leis predefinidas para a identificação ANFIS. O pacote trabalha sobre a implementação já entregue pelas frentes produtoras. |
| 4 | Logaritmo da projeção no plano z, cruzamentos analíticos de ganho e fase, contagem orientada e regressão NumPy independente confrontam os resultados com referências calculadas fora das rotinas avaliadas. |
| 5 | Os diffs dos ensaios e da governança correspondem aos caminhos autorizados no pacote e ao ownership F9. Fixtures e referências preexistentes permanecem intactas. |
| 6 | Os mesmos contornos independentes são exercitados em CPython e na bancada Pyodide. O ANFIS usa a mesma operação nos dois ambientes, com referência numérica no CPython e fluxo CSV multi-I/O no navegador. |
| 7 | Os testes validam os contratos em vigor. A auditoria de Fase 11 opera com os schemas RPC e DTO existentes. |
| 8 | Manifesto, contagens, matriz de casos, arquivos de resultados e medições disponíveis estão registrados nas seções 1 e 2. As medições de tempo descrevem as execuções auditadas. |
| 9 | O oráculo exige a marcação Heurístico nos guias de segunda ordem e a ressalva de confirmação por simulação. A conclusão de Nyquist tem o escopo racional da §9.2.1. |
| 10 | Fronteira, atraso exato, cancelamento e impropriedade têm casos inconclusivos documentados na §9.2.1 e no dossiê da correção Nyquist. Os testes de capacidade ANFIS cobrem limites por amostra e configuração, com orientação na bancada. |

## 4. Reprodução do aceite

Instale os ambientes definidos em `scripts/requirements-ci.lock` e `scripts/requirements-browser.lock`, com os binários Playwright de Chromium e Firefox. Execute os comandos abaixo na raiz do repositório.

```sh
npm --prefix web ci
npm --prefix web run build
python scripts/build_release.py --verify
python -m pytest tests/oracles/ tests/e2e/ -q
CONTROLLAB_BROWSER=firefox python -m pytest tests/e2e/test_siso_nyquist_contour.py tests/e2e/test_fuzzy_post_acceptance.py -q
node --test tests/integration/*.test.mjs tests/oracles/*.test.mjs
python scripts/project_governance.py
```

O Job B usa ambientes isolados para `core_no_sdp` e `sdp_available`, conforme a matriz da CI. O comando pytest também invoca os cinco oráculos em Node de `phase11_frequency_geometry.test.mjs`.

## 5. Assinatura da auditoria independente

- **Veredito F9**: `accepted`
- **Revisor independente**: `f9-integration-qa`
- **Commit SHA auditado**: `ff309b5a7248c6ef9486bbbe9c561e81e971ca7b` (base do candidato, com build identificado acima)
- **Data (UTC)**: 2026-12-01
