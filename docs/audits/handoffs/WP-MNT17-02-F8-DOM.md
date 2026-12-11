# WP-MNT17-02-F8-DOM · Handoff F9

**Escopo.** F8, Fase 1 da versão 2.0. Inspeção e redução de pontos de inserção de HTML dinâmico em opções de seletores do Workspace. Base `bf9e4de39aeb2483a3640175dcb0edc732011a65`; candidato `786a23dc1f1a2510c633bdd193e750a1b7baa71d`. Objetos e revisões continuam nas mesmas operações e formatos do Worker. Nenhuma mudança em CSP, permissões, implementações numéricas ou compatibilidade de esquemas.

A auditoria F9 rodou o inventário AST no checkout candidato contra o inventário estrito da base: **213 → 205** pontos, **zero novos fingerprints** e oito remoções. Foram eliminadas escritas de HTML em comparador de experimentos (1), inspetor (1), inspeção de malha (1), interconexão no Workspace (2) e seleção de sistema/presets LMI (3). Os 205 remanescentes são escritas de `innerHTML` inventariadas individualmente: 37 em `web/app`, 168 em `web/features`. Permanecem em escopo legado porque esta rodada substitui somente seletores de alto reaproveitamento por uma pequena primitiva comum; converter outros renderizadores envolveria markup estruturado, atributos ou layout e deve ocorrer por fronteira, acompanhando regressões de jornadas. Isso não declara os pontos restantes sanitizados. Na integração, F9 retira apenas as oito entradas comprovadamente removidas da linha de base, sem introduzir exceções nem liberar mudanças futuras.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | A fachada `syncSelectOptions` recebe apenas valores e rótulos; o identificador, a revisão e o catálogo enviados ao motor permanecem inalterados. Comparação e composição foram observadas no navegador. |
| 2. | Nenhum envelope alterado. Auditoria acompanhou a escolha preservada e o fallback/ausência de item; opções vazias, desabilitação e mensagens já definidas pelos chamadores permanecem nesses chamadores. |
| 3. | Refatoração de apresentação, sem otimização científica; as referências preexistentes de composição, LMI, comparação e exportação continuam intactas. |
| 4. | Sonda F9 independente em Chromium confirmou valor e texto literais com sinais de marcação, aspas e `&`, opção com um único nó de texto, foco nativo, identidade do nó sem mudança de catálogo, revisão programática, remoção da opção e estado vazio. Nenhum evento `change` artificial. |
| 5. | Os 29 arquivos alterados estão em caminhos F8 permitidos. Os doubles ganharam `createElement`/`replaceChildren`; assertions HTML legadas de presença/ausência foram preservadas como assertions de texto observável. F9 repetiu os 34 testes focados nessas mudanças. |
| 6. | Frente produtora: três jornadas reais no Chromium/Pyodide passaram, incluindo comparação móvel de FT contínua, comparação discreta e inspeção/simulação PDC com observador. Não há alteração de CPython nem alegação de cobertura de todos os navegadores. |
| 7. | Sem schema, persistência ou política de segurança modificada. A associação de ID a revisão não é refeita pelo seletor; o controle recebe a chave existente. |
| 8. | Comando de aceite verificado: `npm --prefix web run typecheck` e `node scripts/run_web_tests.mjs --scope f8`, 184 aprovados em 33 arquivos sem skips (`CL_REQUIRE_CVXPY=1`); build 46 ativos. A guarda AST F9 conferiu 205 ocorrências atuais e os oito fingerprints retirados. |
| 9. | Nenhuma maturidade científica alterada. A guarda AST protege contra alterações em escrita de HTML, não prova ausência de riscos no restante da interface. |
| 10. | Próximo passo restrito à poda F9 dos oito registros; manter CI A–G e auditoria da linha de base para os 205 remanescentes. Não mudou CSP, links, permissões ou outras fronteiras. |

## 5. Registro de aceite

- Revisor independente: F9, revisão de integração.
- Commit SHA auditado: `786a23dc1f1a2510c633bdd193e750a1b7baa71d`.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Aceite para os seletores e suas jornadas verificadas, condicionado à poda exata na integração. Não implica aceite de fase, dispensa de CI ou confirmação de publicação.
