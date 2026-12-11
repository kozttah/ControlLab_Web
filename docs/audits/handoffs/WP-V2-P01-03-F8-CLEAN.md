# Handoff F9 — WP-V2-P01-03-F8-CLEAN

A manutenção consolida comportamentos idênticos de DOM e construção de tensores na interface e elimina apenas vínculos sem uso. A base contém a aceitação de `WP-MNT17-10-F8-CHARTS`.

## Checklist do Apêndice E

| Item | Evidência independente |
| --- | --- |
| 1. | Comparação AST preserva os 135 nomes públicos dos módulos existentes alterados, inclusive reexports de `makeFloat64Tensor` e `makeFloat64TensorHelper`; identidade de ambos com o helper novo testada no consumo. |
| 2. | O estado visível SISO (`lastStatus`, mensagem, eventos `notify()`, erro e blocos `finally`) permanece. O campo `SisoWorkspace.isEvaluating` só aparecia na inicialização e em seis escritas, sem leituras; busca sobre toda a árvore versionada não encontrou acesso direto ou por literal fora dessas ocorrências. |
| 3. | Sem método numérico alterado. Testes focados verificam no-op, atributo booleano e ordem dos tokens; o tensor mantém referências, dtype float64 e layout C. |
| 4. | Comparação AST com impressão normalizada do TypeScript confirma 8 cópias de `setElHidden`, 3 de `toggleElCssClass` e 5 construtores antigos idênticos às substituições. SHA-256 dos corpos, na ordem: `f3c44342dbb0319cc2dcd6029902f207e0c7a0fbbb12dc1c3abc6977417916b5`, `c3e690a2b32a8e2f4e02c348c23cd40b7687e09d54c57008a5d34134c29ad68c`, `10004c5288a0593541c2ef6a209cc8243b8eb4fa1ddf583d4b582d63d41928db`. A variante LMI distinta permanece. |
| 5. | 23 caminhos permitidos. Nenhum teste de regressão, âncora, exemplo, resultado de referência ou asserção retirado. Comparação AST de testes antigos confirma apenas imports sem uso e a remoção de uma consulta a um nó falso não lido. Guarda exata dos 205 pontos de HTML dinâmico. |
| 6. | 2 testes reais Chromium/Pyodide: teclado e dimensões na vista móvel, mudança de aba, fluxo guiado no Workspace e inspetor. Conferidos ainda três relatórios do mesmo manifesto (MIMO/Fuzzy/LMI responsivo, Workspace e comparação SISO/restauração). Sem alteração no Python ou na fronteira RPC. |
| 7. | Sem schema, migração, mudança de contrato ou de formato decimal. Os helpers mantêm a validação de números no motor, sem coerção adicional. |
| 8. | Gate geral `npm --prefix web run typecheck && npm --prefix web test`: 302 testes em 53 arquivos, 0 skips. Dois testes focados também passaram isoladamente. Build auditada: 47 ativos validados e manifesto SHA-256 `6c707b27d63d5b89fc88d641fcf537a0e6631b804b27cf55d474648b68013940`. |
| 9. | Sem nova maturidade, risco científico ou alteração em política de exportação/CSP. Não se promete correção do PNG legado. |
| 10. | Os demais removidos eram bindings sem referências, leituras puras ou uma função local de rótulo com retornos constantes. Sondagem de bindings não usados mantém quatro diagnósticos preexistentes fora do escopo F8 e não muda as flags oficiais. CI de integração continua obrigatório. |

## 5. Registro de aceite

- Revisor independente: F9, checkout isolado e comparação dos artefatos.
- Commit SHA auditado: `ed674ab5bb7d08d4ba835cae6b5c709fe05f8401`.
- Base: `d01cdf64ee004151227795d580d6c3a933038b29`.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
