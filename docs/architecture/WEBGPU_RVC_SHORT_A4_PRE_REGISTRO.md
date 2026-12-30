# RVC07 A4 — novo candidato de verificação curta C/R+B+C

**Pendente, não executado e não qualificado.** O A3 (commit
`a2d0473e1c96ae523661c4ee7af32c0d9eb8005f`, run 52787077288)
não passou na etapa de formatação global, antes de executar treinamento.
Os dois reparos de formatação EPI e os 13 reparos dos diagnósticos
foram publicados separadamente, sem alterações semânticas, em
`e16667a4592f5fed4c5b30f08fae4321e0547c19` e
`10eff5ae36dcb4ff8affe595a51dba8ea45728dc`. O A3 e os aceites
anteriores são preservados nos commits originais.

A base imutável do A4 é `10eff5ae36dcb4ff8affe595a51dba8ea45728dc`
(árvore `62e0c7076e813351d1e55817a5c1b9d4c9293467`). Os
arquivos do candidato são apenas adições F9. O gate usa a receita
histórica aceita de `c5c8ef612675ebf36d61ac2dc58b4cbd7eddb614`,
SHA256 `7e6c64b859395ef0e4d49411819d6adb4a92d7ed3c969a8e102eda83b38d00f4`,
nunca a versão corrente reformatada; os dois overlays temporários de
43 bytes têm os hashes originais aprovados. Nada é aplicado à bancada publicada.

A fonte, o manifesto e a árvore do candidato serão verificados literalmente.
O manifesto anterior (376 caminhos) e os 11 pins de bundles são imutáveis.
O novo manifesto inclui esses caminhos, com somente a receita reformatada
diferente, os dois commits de formatação de 15 arquivos, o manifesto A3
e os novos arquivos. O adaptador troca apenas a função de verificação de origem;
runner, checker, fixture e ciência A3 permanecem byte a byte. O gate global
de formatação segue obrigatório. Os testes offline A3 e novos testes negativos
de provenance são executados. A suíte Node histórica completa é executada
sobre a fonte original, então novamente, integralmente, sob os dois overlays.
Dois testes históricos de identidade byte a byte (reversão do seam A1/D1
e reversão do score RVC04) requerem reverter também a guarda adicional.
Somente cópias temporárias desses dois testes são derivadas por âncoras e
hashes exatos, com prova de reversibilidade; a suíte original executa
inalterada, nenhum teste é excluído, nenhum arquivo rastreado de teste
é modificado, e as demais asserções são idênticas. O source stock e os
overlays são verificados pelos pins históricos antes/depois das suítes. Os nomes do workflow e do artefato distinguem A4.

Critérios científicos e de engenharia: ver pré-registro A3
[`WEBGPU_RVC_SHORT_SHARED_PRE_REGISTRO.md`](WEBGPU_RVC_SHORT_SHARED_PRE_REGISTRO.md).
Mantidos 8 perfis, 3 falhas, 2 épocas, 384 tentativas (192 auditadas),
sementes, comparadores, contadores, orçamento, prazos e limpeza. Nenhuma
redução de trabalho ou mudança da matemática. Execução única somente mediante
autorização do coordenador com commit/árvore/manifesto fixados; sem promoção
de Auto, sem aceite de treinamento longo, sem desempenho físico. Não publicar
dados de hardware pessoal. A aprovação do componente numérico completo é
preservada e não é aceite deste treinamento.
