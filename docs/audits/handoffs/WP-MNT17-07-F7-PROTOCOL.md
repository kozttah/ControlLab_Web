# WP-MNT17-07-F7-PROTOCOL · Parecer F9 sobre protocolo da bridge

**Decisão: `accepted`**, no escopo da refatoração conservadora do transporte RPC v1.0.
**Commit SHA auditado:** `d8947d281bac34168c1844e8d33274b5fcfe7269`; base `6a50f2e6785d5f506a994a1b0fce8760c832c4a7`.
**Revisor independente:** F9. **Data (UTC):** 2026-12-11.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Escopo e ownership | 17 caminhos, todos em `web/bridge/` ou `tests/unit/f7/`. Não há alterações no Worker, armazenamento, ciência, esquemas externos, tolerâncias ou estado no diff do candidato. |
| 2. Requisito | Separados contratos, validação de RPC, tensores e transferência, estado de buffers, JSON/canonicalização e tipos por domínio. A fachada `web/bridge/protocol.ts` permanece. |
| 3. API e contratos | Comparação AST independente confirmou igualdade das 194 declarações normalizadas e dos 168 símbolos públicos. A importação em Node confirmou os mesmos 43 símbolos de execução; verificação estática cobre consumidores da bridge, Worker e UI. |
| 4. Evidência independente | Interoperabilidade bidirecional da base com o candidato: solicitações RPC v1.0 e respostas de erro passam por `structuredClone`; tensor real em ordem F e complexo com dois buffers preservam dtype, forma, ordem e valores, e os buffers originais ficam destacados após transferência. |
| 5. Teste exato | `npm --prefix web run typecheck && node scripts/run_web_tests.mjs --scope f7`: 108 passaram, sem skip; inclui packed sparse, vida útil do Worker, cancelamento, reidratação, ordenação de revisões, persistência e cache. |
| 6. Testes negativos | Rejeições independentes para versão incompatível, chave extra, Infinity no payload e buffer com forma incompatível. Casos existentes de tipo de erro estável, integridade e rejeição de cache corrompido foram preservados. |
| 7. Motor equivalente | Wheel Python, carregador Pyodide, lock e binário Wasm idênticos por SHA-256 nas duas builds. SHA-256 do wheel `386e3c716068c97902545e3fae7fce099730be1fdc1118ef9a026f51a133d3fd`. Nenhum oráculo foi recalibrado. |
| 8. Navegador, recuperação e offline | Builds de base e candidato verificaram 46 ativos; em Chromium real, 6 testes passaram na base (114,19 s) e 6 no candidato (116,49 s). Incluem cancelamento, retomada pelo snapshot confirmado, ordem das revisões, segurança e cálculo offline real após recarga. Teste independente adicional de atualização entre duas builds e preservação do IndexedDB: 1 passou em 114,11 s. |
| 9. Limitações | Sem novas hipóteses científicas, benchmark de desempenho ou declaração de equivalência para navegadores/executores não rodados nesta auditoria. |
| 10. Rastreabilidade | SHA do produtor acima, build local reproduzido e `git diff --check HEAD^ HEAD` sem apontamentos. Este é o parecer do pacote, não de fase, release ou deploy. |
