# WP-V2-P01-02-F1-CLEAN · Handoff F9

**Escopo.** F1, Fase 1 da 2.0. Base PVM aceita 2857b2fae618c33d959825f0baae76cdf5ca6cb0; candidato c10041368d30cebf2bec38095733d27452e2eb4c. Consolidação privada de validação e IO; nenhum novo solver, schema, contrato RPC ou formato de persistência.

**Mapa de chamadas e substituições.** O decodificador UTF-8 estrito compartilhado mantém o contexto para PVM, manifesto, membros e exportações. As entradas PVM por texto e bytes continuam codificadas da mesma forma. O guard inteiro sem bool preserva o reexport interno RPC; não substitui validação PVM que admite tipos inteiros NumPy antes da normalização. Os dez métodos evolve encaminham para as validações with_revision das respectivas classes. Os dois callbacks privados uniformes do fallback manual no observador foram unificados; pesos explícitos e interpolação mantêm precedência, sem alterar o caminho automático. A busca de chamadas não encontrou os nomes privados removidos fora da documentação. Nenhuma API, migração, caminho legado suportado, fixture ou cobertura foi retirado.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | As assinaturas e a superfície pública de modelos, RPC, PVM e ZIP .ctrlab não mudam. Revisão implícita e explícita continuam validadas pelo tipo de domínio. |
| 2. | Sonda F9 antes/depois conferiu diagnósticos de UTF-8 inválido, chaves duplicadas e NaN; status, códigos, mensagens e contexto de arquivo coincidiram. Revisões inválidas mantêm a falha tipada. |
| 3. | Sem nova otimização ou tolerância. As regressões de revisão, cargas passivas e premissas se somam às referências existentes e não as substituem. |
| 4. | Oráculo F9 independente: vértices escalares −1 e −3 produzem exponenciais previstas com pesos uniformes e pesos explícitos desiguais normalizados; pesos negativos ou soma zero são rejeitados. Corpus F9 antes/depois idêntico: SHA-256 fc906af311237cf0085f214554e70defeaa08ede4c8031154e11fd0fbf906a7b. |
| 5. | 14 caminhos no escopo permitido. Sem alteração de mocks, fixtures, oráculos ou tolerâncias. git diff --check passou. |
| 6. | F9 repetiu 307 testes F1/fixtures ouro em CPython. A frente registrou 5 testes Wasm em Chromium real. F9 comparou os 12 arquivos de código no wheel com os bytes do candidato. Isso não é homologação de todos os navegadores. |
| 7. | As quatro cargas .ctrlab legadas seguem cobertas. F9 embalou um PVM real dos manuais com ambos os tipos de entrada e verificou ZIP determinístico, com bytes idênticos dentro e entre base e candidato. Importação manteve code_executed: false. |
| 8. | Frente: 295 F1, mypy 109 fontes e build 46 ativos. O corpus anterior de 90 respostas e quatro projetos mantém SHA-256 f7fec6c53795b93b8235549a475e620c02c774c6ad27c983cac4da6871553ff4; só os timestamps de proveniência foram excluídos. |
| 9. | O fallback uniforme já fazia parte do escopo manual e não foi promovido a método novo. Sem alegação de melhoria numérica, maturidade ou ganho de desempenho. |
| 10. | Fronteira passiva, perfis externos e mensagens permanecem em vigor. Podar apenas dívidas antigas realmente removidas no Ruff integrado e manter CI A–G antes de publicar. |

## 5. Registro de aceite

- Revisor independente: F9, revisão de integração.
- Commit SHA auditado: c10041368d30cebf2bec38095733d27452e2eb4c.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Aceite restrito à refatoração F1 verificada. Não equivale a fechamento de fase ou confirmação de deploy.
