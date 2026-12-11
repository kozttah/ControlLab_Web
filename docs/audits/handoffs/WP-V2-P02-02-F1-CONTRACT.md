# Handoff F9 — WP-V2-P02-02-F1-CONTRACT

Parecer restrito ao contrato declarativo e à persistência passiva, não à convergência matemática do motor, execução em Worker ou UI. Verificação independente no commit candidato, árvore limpa.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Quatro arquivos no escopo da F1: novo schema, núcleo declarativo, extensão .ctrlab e testes. Sem mudança de contrato legado, produto de outra frente ou estado de governança. |
| 2. | Erros tipados do projeto reportam campo. Provas independentes: alvo sem nó, nomes/formas fora da gramática, custo zero/não numérico/não convexo e malha 101^5 recusados. |
| 3. | Integrador independente: custo vazio vira taxa unitária; alvo pontual e entrada por contrato preservam resultado analítico esperado, sem afirmar que este pacote resolve a HJB. Custo estruturado usa constante positiva, pesos não negativos e matriz simétrica PSD; custo livre checa amostras, mas não ganha certificado. |
| 4. | Decimal 0,3 em [-1,1], 21 nós, canonicalizado para um único nó, com tolerância só de arredondamento; 0,05 fora dos 17 nós é rejeitado, sem ampliar o alvo físico. Grade de ação unitária dá o ponto médio. |
| 5. | Oráculos congelados, tolerâncias, segurança e workflows não alterados no diff. Gramática reutiliza parser aritmético fechado; não despacha comandos do arquivo; testes de forma verificam atributo, símbolo desconhecido e outras formas não aceitas. |
| 6. | Worker/preview seguem em pacotes próprios. A aceitação daqui é CPython da implementação compartilhada, não GPU nem navegador. |
| 7. | .ctrlab usa membro adicional com hash e loader existente; arquivos sem membro e metadados malformados não são aceitos como resultados. Testei 0,25 s e 0,75 s fora da síntese e reinseri snapshot uniforme anunciado como convergido, sem autoridade de execução: sempre requer recálculo. |
| 8. | Comando normativo python -m pytest -q tests/unit/f1/test_optimal_control_contract.py: 27 passaram, nenhum omitido. Sondagem independente em scratch passou, Ruff check/format e git diff check limpos. |
| 9. | Perfis desktop/móvel limitam antes de alocar. Estimativa numérica usa largura n+1 declarada para estrutura simplex; F6 deve respeitá-la ou ampliar orçamento antes do aceite de transporte. Pico da página+Worker fica para medição em execução. |
| 10. | A validação global de hipóteses do custo livre não é prometida; F6 deve manter custo trapezoidal integrado finito e positivo mesmo na transição ao alvo. Snapshot persistido é histórico, não certificado. |

## 5. Registro da revisão

- Revisor independente: F9 (contrato e persistência passiva).
- Commit SHA auditado: a028c39866c4f2b7426bf6ca2fa82a28d2b47a78.
- Base: bfd6b3b86c2813696c7bbf9fe8139912f64f7dfc.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
