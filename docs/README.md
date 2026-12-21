# Documentação do ControlLab Web

[Publicação: estável e prévia](./architecture/PAGES_CANAIS.md)


**Edição 1.0:** [Preparação original](./release/ControlLab_Web_1.0.0_Preparacao.md) · [Parecer F9 da pré-release](./release/ControlLab_Web_1.0.0_Parecer_F9.md) · [Candidato à edição estável](./release/ControlLab_Web_Edicao_Estavel_Candidata.md).

**Linha 2.0:** [Plano de evolução](./architecture/ControlLab_Web_2.0_Documento_Diretor.md) · [Fases e WorkPackages](./architecture/ControlLab_Web_2.0_Fases_WorkPackages.md) · [Proposta técnica da bancada de controle ótimo](./architecture/ControlLab_Web_2.0_Controle_Otimo_Harmonico.md) · [Estudo de motores](./architecture/ControlLab_Web_2.0_Benchmark_Motores.md) · [Compatibilidade da Fase 1](./audits/ControlLab_Web_2.0_Fase1_Compatibilidade.md) · [Fechamento F9 da Fase 2](./audits/handoffs/WP-V2-P02-10-F9-CLOSE.md).

A prévia permite [informar um ponto e comparar o LQR local](./manual/Suplemento_Controle_Otimo_2.0.md#informar-um-ponto-e-comparar-a-estabilização-local), sem alterar a opção de caixa manual.

[Abrir a versão estável](https://kozttah.github.io/ControlLab_Web/) · [Abrir a prévia 2.0](https://kozttah.github.io/ControlLab_Web/preview/) · [Manual de uso ilustrado](./manual/Manual_de_Uso_ControlLab_Web.md) · [Manual em PDF A4](./manual/Manual_de_Uso_ControlLab_Web.pdf)

## Manual didático

Abra o laboratório e aguarde **Motor: ready**. O Workspace reúne os modelos, os dados e os controladores usados nas sete bancadas.

**Entrada numérica em português:** use vírgula decimal (`0,05`) e espaços entre os elementos de vetores (`0 0 0,05 0`). Em matrizes digitadas como texto, separe colunas com espaços e linhas com quebra de linha ou ponto e vírgula (`0 1; -2 -0,5`). Os campos numéricos também aceitam ponto decimal ao colar valores. Campos identificados como JSON e editores de código mantêm a sintaxe do formato; arquivos importados ou exportados não mudam.

| Roteiro | O que exercitar | Material |
| --- | --- | --- |
| Identificação ARX e Subespaços | Estime modelos `ARX`, `OE` e `MOESP`/`N4SID` com critérios `AIC`/`AICc`/`BIC`/`FPE`, persistência de excitação (`PE`) e teste de Ljung-Box na Aba 1 consolidada. | [Seção 10.2](./manual/Manual_de_Uso_ControlLab_Web.md#102-bancada-de-identificação-consolidada-aba-1--status-estável) · [Projeto `.ctrlab`](./manual/assets/identificacao_arx_subespacos.ctrlab) |
| Frequência e projeto SISO | Confira Nyquist e Lugar das Raízes, projete PI/PID no domínio nativo da planta (`s` ou `z`) e veja as hipóteses das regras contínuas, da otimização e da síntese direta. | [Aba 2](./manual/Manual_de_Uso_ControlLab_Web.md#3-aba-2--frequência-siso-e-critério-de-nyquist) |
| Projeto H∞ nominal na bancada MIMO | Sintetize e inspecione as quatro matrizes de $K_\infty$. Registre o controlador no Workspace para reutilizá-lo. | [Roteiro de síntese](./manual/Manual_de_Uso_ControlLab_Web.md#ler-o-controlador-sintetizado) · [Projeto `.ctrlab`](./manual/assets/mimo_hinf_2x2.ctrlab) |
| ANFIS com duas saídas | Mapeie colunas do CSV, escolha pertinências por entrada e compare o erro de treino e validação. | [Roteiro ANFIS](./manual/Manual_de_Uso_ControlLab_Web.md#treinar-anfis-com-duas-saídas-a-partir-de-csv) · [CSV de exemplo](./manual/assets/anfis_multi_saida.csv) · [Projeto `.ctrlab`](./manual/assets/anfis_multi_saida.ctrlab) |
| Modelagem TS e controle PDC | Derive o modelo na Aba 6, projete na Aba 7 e simule a malha fechada no PathSim. | [Roteiro ilustrado](./manual/Manual_de_Uso_ControlLab_Web.md#passo-71--definir-a-planta-qlpv-e-comparar-as-3-vias-na-aba-6-6-obtenção-de-modelos-ts) |
| Regulação TS/PDC setorial | Reproduza o pêndulo amortecido, inspecione o Python e compare estados, atuação e saída no PathView. | [Roteiro da Fase 12](./manual/Manual_de_Uso_ControlLab_Web.md#9-regulação-tspdc-setorial-no-pathview) · [Projeto](./manual/assets/pendulo_pdc_setor.ctrlab) · [Diagrama](./manual/assets/pendulo_pdc_setor.pvm) |
| Expansão Fase 14 (TPMT/FEMT, Galeria e Relatório) | Exporte malhas `.pvm` para TPMT, FEMT, rastreamento e tempo discreto (`SampleHold`), carregue exemplos em 1 clique e gere o Relatório Técnico da Sessão. | [Seção 10 — Fase 14](./manual/Manual_de_Uso_ControlLab_Web.md#10-fase-14--expansão-tspdc-para-pathview-identificação-consolidada-galeria-de-exemplos-e-relatório-da-sessão) |
| Paridade motor–interface (Fase 15) | Da escolha da ordem e síntese ao observador TS, à DSL quantificada e à composição nominal PDC + observador. | [Seção 12 — Roteiros da Fase 15](./manual/Manual_de_Uso_ControlLab_Web.md#12-fase-15--roteiros-de-paridade-entre-motor-e-interface) |
| Ensaios comparáveis e reproduzíveis (Fase 16) | Compare dois controladores P/PI numa planta LTI SISO discreta de taxa única em cenários compartilhados, arquive as revisões e reexecute sem substituir a evidência. | [Roteiro ARX → ensaio → relatório](./manual/Manual_de_Uso_ControlLab_Web.md#13-fase-16--comparar-controladores-em-um-ensaio-reproduzível) |
| Inspeção e projeto SISO (Fase 17) | Inspecione uma malha nominal e compare controladores LTI em SISO contínuo com grade explícita, sem saturação. Confira os métodos de sintonia em `s`/`z` e os limites de simulação e exportação. | [Roteiro da Fase 17](./manual/Manual_de_Uso_ControlLab_Web.md#14-fase-17--inspecionar-a-malha-sintonizar-e-comparar) |
| Controle ótimo (bancada beta da prévia 2.0) | Reproduza o tempo mínimo do integrador 1D e observe a mesma política com dois tempos de simulação. Conheça os limites da versão adaptativa 2D. | [Suplemento em Markdown](./manual/Suplemento_Controle_Otimo_2.0.md) · [Suplemento em PDF A4](./manual/Suplemento_Controle_Otimo_2.0.pdf) |
| Controle ótimo sem malha (Fase 5, prévia 2.0) | Entenda as duas redes, compare Gauss–Newton desligado e ligado, e leia a bateria obrigatória antes de interpretar a política. | [Roteiro sem malha](./manual/Suplemento_Controle_Otimo_2.0.md#6-modo-experimental-sem-malha) · [Suplemento em PDF A4](./manual/Suplemento_Controle_Otimo_2.0.pdf) |
| GPI direto experimental (Fase 9 da bancada de controle ótimo) | Compare B1 e B5, confira o orçamento da diferenciação reversa e interprete a bateria. | [Roteiro do GPI direto](./manual/Suplemento_Controle_Otimo_2.0.md#testar-o-gpi-direto-com-diferenciação-reversa) |
| VI harmônica + refinamento do ator (Fase 12 da bancada de controle ótimo) | Treine primeiro o crítico, depois selecione os termos da perda do ator, com orçamento separado por etapa. | [Roteiro da VI e perda do ator](./manual/Suplemento_Controle_Otimo_2.0.md#configurar-a-vi-harmônica-e-a-perda-do-ator) |

A bancada de controle ótimo também permite inspecionar o motor solicitado e o efetivo por operação. Veja a [auditoria de cobertura e desempenho Rust/WASM](./audits/FASE_13_COV15_RUST.md), que inclui os casos abaixo da meta.

## Documentos diretores

| Documento | Versão | O que estabelece |
| --- | --- | --- |
| [CL-DIR-001](../ControlLab_Web_Documento_Diretor_v1.0.md) | 1.0.0 | Requisitos do produto, contratos científicos, responsabilidades F1–F9, gates e critérios de aceite. |
| [CL-UX-DIR-001](./architecture/ControlLab_Web_Design_Diretor_v1.0.md) | 1.1.0 | Arquitetura da interface, Workspace, acessibilidade e revisão das sete bancadas na Fase 11. |
| [CL-TS-MOD-DIR-001](./architecture/ControlLab_Web_Modelagem_TS_qLPV_Diretor_v1.0.md) | 1.3.0 | Derivação de modelos Takagi–Sugeno a partir de plantas LPV/qLPV por setor, TPMT e FEMT. |
| [CL-LMI-DSL-DIR-001](./architecture/ControlLab_Web_LMI_DSL_Design_Diretor_v1.0.md) | 1.0.0 | Bancada de LMIs, gramática DSL v2.0, compilação, recuperação de variáveis e integração com o Workspace. |
| [CL-ENS-DIR-001](./architecture/Phase16-Comparable-Reproducible-Experiments.md) | 1.0.0 | Fase 16: comparação A/B por cenários e requisitos, reexecução de ensaios e roteiro guiado. |

As [decisões de arquitetura (ADR-009 a ADR-015)](./architecture/) documentam a governança, o solver SDP, a licença, a síntese H∞, a interoperabilidade e o Workspace. O [AGENTS.md](../AGENTS.md) e o [CODEOWNERS](../CODEOWNERS) descrevem a execução e as responsabilidades das frentes.

## Estado e evidências

O [PROJECT_STATE.json](../PROJECT_STATE.json) registra o estado dos gates e dos WorkPackages. O [parecer de encerramento da Fase 11](./audits/handoffs/WP-UX11-06-F9-PHASE11-UX-MULTIIO-AUDIT.md) reúne os critérios auditados e os ensaios reproduzíveis.

A [Fase 12](./architecture/Phase12-TS-PDC-PathView.md) registra o escopo e os ensaios da exportação TS/PDC para o PathView. A política vigente de geração de código e importação está na [ADR-013 revisada](./architecture/ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md).

As entregas recentes estão registradas na [Fase 13 — Higiene Estática e Endurecimento Numérico](./architecture/Phase13-Code-Hygiene-And-Static-Quality.md) e na [Fase 14 — Expansão TS/PDC, Consolidação da Identificação e Ergonomia Didática](./architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md). A [Fase 15 — Paridade Motor → Interface](./architecture/Phase15-Engine-To-UI-Feature-Parity.md) tem [parecer de fechamento](./audits/handoffs/WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E.md). O [parecer da Fase 16](./audits/handoffs/WP-PH16-07-F9-ENSAIO-GATE.md) registra a validação dos ensaios comparáveis e reproduzíveis.

A **Fase 17 está encerrada**: [escopo e limites de inspeção, simulação e sintonia](./architecture/Phase17-Closed-Loop-Inspection-Proposal.md) · [parecer de encerramento](./audits/handoffs/WP-PH17-09-F9-GATE.md) · [CI do commit de encerramento](https://github.com/kozttah/ControlLab_Web/actions/runs/47878353843) · [CI do corretivo pós-Fase 17](https://github.com/kozttah/ControlLab_Web/actions/runs/47915620589). O CI registra a revisão testada; não identifica por si só a versão servida pelo GitHub Pages.

## Histórico e planejamento

- [Fila herdada de manutenção pós-Fase 17](./audits/MAINTENANCE-QUEUE-POST-PHASE17.md) e [parecer F9 do conjunto herdado](./audits/handoffs/WP-MNT17-13-F9-CLOSE.md): registros da origem e da auditoria, não a fila ativa.
- [Fases da 2.0](./architecture/ControlLab_Web_2.0_Fases_WorkPackages.md) e [PROJECT_STATE.json](../PROJECT_STATE.json): dependências e estado de aceite. A bancada beta de controle ótimo tem [aceite de interface F9](./audits/handoffs/WP-V2-P02-09-F8-BENCH.md) para a revisão auditada. O fechamento da fase e a publicação são registros separados. Consulte também [como configurar ator e crítico](./manual/Suplemento_Controle_Otimo_2.0.md#configurar-as-redes). O mesmo suplemento explica como repetir a bateria com a outra regra de ação.
- [Documento Diretor do primeiro release](./architecture/ControlLab_Web_Release_Inicial_Diretor_Proposta.md): proposta histórica para a linha inicial.

## Bancada MIMO: extensão de robustez da 2.0

- [Proposta técnica, modelos e aceite](architecture/ControlLab_Web_2.0_Robustez_MIMO.md)
- [Projeto por LMI, escalas dinâmicas e Nyquist MIMO](architecture/ControlLab_Web_2.0_MIMO_LMI_Nyquist.md).
- [Roteiro prático: Nyquist MIMO, estabilidade e desempenho robustos](manual/Nyquist_MIMO_Estabilidade_Desempenho.md).
- [Suplemento da fase candidata: análise e síntese robusta MIMO](manual/Suplemento_Robustez_MIMO_2.0.md) · [PDF A4](manual/Suplemento_Robustez_MIMO_2.0.pdf)
