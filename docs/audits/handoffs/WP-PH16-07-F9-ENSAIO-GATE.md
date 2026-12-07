# Handoff F9 — WP-PH16-07-F9-ENSAIO-GATE

## 1. Escopo

Fechamento da Fase 16 no perfil LTI SISO discreto de taxa única. O ensaio A/B compara duas revisões explícitas, gera séries e métricas no Worker e arquiva a evidência sem substituir o resultado anterior. Não adiciona simulação genérica nem ativa automaticamente a Fase 17.

## 2. Aceite científico, navegação e passividade

| Critério | Evidência |
| --- | --- |
| T-PH16-01 | Schemas e cotas verificadas; revisão exata na ida/volta .ctrlab. Arquivo incompatível ou resultado incoerente é rejeitado antes da troca da sessão. |
| T-PH16-02 | Oito casos racionais; três trajetórias calculadas à mão; IAE sem amostra terminal, comando diferente da atuação, carga após saturação e janela de acomodação. |
| T-PH16-03 | Worker Wasm e CPython: seis células, quatro trajetórias com erro absoluto ≤ 10⁻¹⁰ e duas falhas numéricas isoladas; cancelamento não persiste e não impede nova execução. Navegador provisionado sem rede externa no teste. |
| T-PH16-04 | Playwright em largura 390 px: teclado abre o comparador, exporta CSV com grade/revisões/unidades; novo resultado de replay mantém a revisão antiga e os dois resultados reabrem numa nova sessão. |
| T-PH16-05 | Galeria com confirmação → treino/holdout separados → ARX validado sem refit → dois PIs → ensaio → relatório HTML passivo. Verificado em Chromium e Firefox. |

- `tests/e2e/test_phase16_experiments.py`: paridade com os números da referência escalar, replay e roteiro do usuário. `tests/wasm/test_phase16_experiment_wasm.py`: todas as séries/métricas, cancelamento, falha parcial e restauração.
- [Execução CI A–G do candidato](https://github.com/kozttah/ControlLab_Web/actions/runs/47845623646): A–G aprovados, inclusive ambos os perfis B. Conferir ambos os perfis B. Resultado de publicação do site é independente do resultado científico.
- Ruff (`ruff check control_lab tests`) aprovado no job A; oráculos nos dois perfis B, segurança no F, e todos os testes E2E, Wasm, segurança, desempenho e metamórficos no G. O job E passou nos cenários provisionados e na regressão entre versões em Firefox. Localmente, o build do candidato passou 5/5 casos focados em Chromium, inclusive as duas exportações PathView, os dois fluxos de ensaio e a paridade Wasm. O registro de fechamento passou por `python3 scripts/project_governance.py`.

## 3. Revisão documental de fechamento

- [README](../../../README.md) e [índice documental](../../README.md): destaque da comparação e links ao roteiro canônico.
- [Manual Markdown](../../manual/Manual_de_Uso_ControlLab_Web.md#13-fase-16--comparar-controladores-em-um-ensaio-reproduzível) e [PDF A4](../../manual/Manual_de_Uso_ControlLab_Web.pdf): jornada validada, figura capturada no Chromium real, referências analíticas, limites e distinção entre CSV, relatório e replay.
- Wiki: [Home](https://github.com/kozttah/ControlLab_Web/wiki), [Manual didático](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico) e [Documentos diretores](https://github.com/kozttah/ControlLab_Web/wiki/Documentos-diretores), conferidos na revisão `15a942090eade5176680abf5181ae804f3a8f6cf`; README e manuais publicados em `42683fe18e333a2b67696f9bf16159b14d501855`. Não declarar o aceite enquanto faltar atualização necessária.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | Layout e serialização identificam planta, controladores, cenários e configuração por revisão. |
| 2. Diagnósticos | Falha parcial e cancelamento preservam os resultados anteriores; requisito ou cálculo sem resultado não vira êxito. |
| 3. Caso analítico | Oráculos exatos por frações; três trajetórias publicadas no manual. |
| 4. Independência | F9 confere a base de validação e a execução Worker/CPython sem circularidade. |
| 5. Ownership | Testes/oráculos, manual, pareceres e exemplos auditados; nenhuma alteração de workflow. |
| 6. Runtimes | Chromium/Firefox e CPython independentes com evidências de paridade e reexecução. |
| 7. Versões | Definição, critérios e métricas mantêm versão explícita; novo resultado não suplanta o anterior. |
| 8. Evidência | CI A–G, casos de referência, links/documentos e capturas auditáveis. |
| 9. Maturidade | Interface beta para o perfil; traço finito não certifica estabilidade nem desempenho robusto. |
| 10. Limites | Sem multidomínio, MIMO, TS ou anti-windup; períodos e portas incompatíveis não são convertidos. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `4f175b48c26dfd48eed2343810d944c9db51fb78`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
- Escopo: T-PH16-01 a T-PH16-05 e conferência documental das três superfícies. Não autoriza a Fase 17.
