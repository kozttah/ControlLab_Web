# Handoff — WP-P13-MAX-08D-F6-EXCEPTION-CLEANUP

## Escopo

Correção localizada do adaptador F6 do ator MLP após falha da CI padrão de fd6f3556685f7a4b4249838802cf847f85761509 (B/core_no_sdp e B/sdp_available) no gate normativo de broad exceptions. Removidos quatro handlers BaseException de limpeza/relançamento por controles try/finally equivalentes; auditor e baseline permanecem intocados. Preservam-se fallback de exceções específicas, propagação de erro inesperado e época científica, invalidando a geração de transporte quando necessário. Aceites científicos anteriores A/B permanecem históricos, sem revogação. Experimento OFF; MAX08C ainda exige gate Worker real e A/B de desempenho.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | F6 | Nenhuma mudança no DTO, ABI pública, snapshots ou seleção; limpeza do adaptador localizada. | CONFORME |
| 2 | Proveniência | F6 | Sem crédito/completion de operações falhas, sem alterar critérios numéricos/composição e época científica. | CONFORME |
| 3 | Oráculo | Nativo | Testes históricos do ator/Adam, referência científica e casos adversariais anteriores preservados; auditor não modificado. | CONFORME |
| 4 | Paridade | F6 | Mesmos caminhos científicos e fallback específico; exceções inesperadas propagadas, sem converter em êxito. | CONFORME |
| 5 | Ownership | F6 | Somente actor_network.py e teste de geração F6; demais fontes e baseline de broad exceptions intactos. | CONFORME |
| 6 | Gates | Nativo e auditor | Comando literal corretivo: auditor independente 3, regressões 45, geração 57, Rust 10 e build release nativo; sem skip/falha/erro. | CONFORME |
| 7 | Schema | Preservado | Identidade e geração privada; sem expansão de captura de exceções ou allowlists. | CONFORME |
| 8 | Artefatos | Local | Postimages exatos revisados F9 e rebase; CI padrão/preview nova ainda não qualificadas por este aceite localizado. | CONFORME |
| 9 | Experimental | OFF | Sem ativação Auto, desempenho, Worker real, conclusão MAX08C ou Fase 13. | CONFORME |
| 10 | Falhas e recuperação | F6 | Quatro handlers amplos eliminados; KeyboardInterrupt/SystemExit e exceção inesperada propagam-se com cleanup. Revisão F9 adicionou três variantes SystemExit, sem mudança de ciência. | CONFORME |

## Evidência

Patch F6 e781ef218ca77778c178da24ebefbd7eb02e2bd5db70a07c12b079d145d42157. Postimages actor_network.py 06559680b6d454bb24779ff6e6f18b060e4bfd7fdb0ba37ba8aa91ba8835ff7f e teste 4f7840c792ef158e94e0c48ccbd4000bef94ce7f600f5ed977c016174ed3f9e5. Rebase sobre plano cff768be177c2f6215df5777e1b8c7b94724de10, árvore científica 0bcc48f3d7d18cc1c8850e5d47afb28860dd4394. Objeto científico remoto auditado 103d1b2bd8a893ec3d4e13732d07e44476d93fc4, filho do plano ef5904643150573218f399390fd058b99837dfa9. A F9 independente conferiu o patch científico exato e verificou 3 casos do auditor, 57 casos dedicados e três variantes SystemExit adicionais; o comando literal no rebase passou integralmente.

Parecer F9: accepted exclusivamente para WP-P13-MAX-08D-F6-EXCEPTION-CLEANUP. A nova CI padrão e preview precisam passar antes de alegar integração publicada; a execução diagnóstica MAX08C deve utilizar a revisão corrigida, com todos os pinos reconstruídos.
