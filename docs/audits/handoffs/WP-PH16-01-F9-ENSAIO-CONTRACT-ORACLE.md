# Handoff F9 — WP-PH16-01-F9-ENSAIO-CONTRACT-ORACLE

Contrato passivo versionado de definição e resultado para a comparação A/B SISO discreta. Schemas em `contracts/schemas/experiment_{definition,result}.schema.json`; DTOs de exemplo em `contracts/examples/`; casos escalares e checksum em `contracts/fixtures/phase16/`. A interface do motor é `build_experiment_pi(kp, ki, dt)` e `run_experiment(definition, plants, controllers, *, progress=None, cancelled=None)` em `control_lab.statespace.experiment`. Os RPCs de consumo são `statespace.build_experiment_pi` e `statespace.run_experiment`. Referências são por tipo, ID e revisão; a validação semântica de referências, finitude e alinhamento da grade compete aos pacotes produtores.

O oráculo racional independente não importa código de produção. A tolerância é 10⁻¹⁰ absoluta, sem tolerância relativa. Foram congelados oito casos, incluindo P de 0,25 e 0,5 sem limite, teto de 0,25, PI por Euler, variante, carga após o limitador, ausência de acomodação, referência constante e degrau negativo. Verificaram-se limites de dois candidatos, até três cenários, 10.001 amostras, limites de requisitos e estados e nulidade de resultados em falha.

`ruff check tests/oracles` passou (Ruff 0.11.13). `python -m pytest tests/oracles/test_phase16_experiment_reference.py -q` passou (12 testes, CPython 3.12 e jsonschema 4.26.0). `python scripts/project_governance.py` e `git diff --check` passaram. A aprovação não implica suporte ao executor ainda não agregado.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Contrato | DTOs versionados e exemplos validados com Draft 2020-12. |
| 2. Diagnósticos | Falha exige diagnóstico, séries e métricas nulas e requisitos sem resultado. |
| 3. Caso analítico | Oito casos de referência, três com saídas trabalhadas diretamente. |
| 4. Independência | Recorrência por frações exatas, checksum e revisão independente do código produtor. |
| 5. Ownership | Fixtures da F9, sem alteração de valores esperados legados. |
| 6. Runtimes | Este WP congela contrato e oráculo em CPython; paridade Wasm será verificada em 04/07. |
| 7. Versões | Schema e métricas têm versão explícita 1.0.0. |
| 8. Evidência | 12 testes, exemplos e arquivos de referência armazenados no repositório. |
| 9. Maturidade | O contrato não declara executor, interface ou estabilidade aprovados. |
| 10. Limites | Perfil discreto SISO; resolução, revisão, finitude, períodos, grade e cotas conferidos nos pacotes seguintes. |

## 5. Registro de aceite

- Revisor independente: F9; conferência independente de integração do Maestro.
- Commit SHA auditado: `b0b3b069d1c487a7304517041dbd87ae188a14ae`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
- Escopo: definição passiva, exemplos e referências independentes T-PH16-01/02; não fecha as verificações de runtime da fase.
