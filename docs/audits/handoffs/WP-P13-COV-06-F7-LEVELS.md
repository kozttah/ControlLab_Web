# WP-P13-COV-06-F7-LEVELS · Handoff para F9

**Escopo:** cálculo adaptativo em caixa pelo Worker. A ponte usa `cl_transport_advance` e Howard; a montagem dos estênceis, marcação, refinamento e prolongação seguem no host. O percurso misto é registrado como híbrido. Não altera default, orçamento, teto de RAM, LQR local, VI sem malha ou rota uniforme.

- O Worker só injeta callbacks confiáveis se o binário tiver avanço e Howard. A ausência do módulo/ABI no caminho elegível é informada à rota F1, sem aceitar funções do payload. O adaptador reutiliza a representação serializada do grafo durante a mesma requisição; o Howard recebe o vetor inicial prolongado nos níveis seguintes. A ABI ainda repassa operandos/IR ao Wasm por chamada; não se alega cache do tape Rust.
- Cópias do array são observadas em cada chamada retornada. Excluem IR, metadados, buffers internos do allocator e trabalho Python. Os deltas por nível são vinculados ao progresso RPC com whitelist. O contador de warm starts registra a presença efetiva do vetor inicial, não garantia de economia de iterações.
- Falha DSL Wasm -2 é `VALIDATION_ERROR`, sem fallback. Contagem Picard é entregue à F6: no modo forçado a falha é inconclusiva sem tabela Python; Auto pode recuperar pela tabela Python e seguir com Howard Rust. Os buffers emprestados, contexto e proxies são liberados em finalização.
- Chromium com backend publicado em origem local e controles visíveis da bancada: problema 2D COV01, Rust selecionado, 49→64→120 nós, 72→102→209 células, dois refinamentos. Cada nível observou duas chamadas de avanço, um Howard e uma tabela de estênceis host; warm starts 0/1/1. Bytes lógicos de entrada/saída no avanço por nível: 5200/26712, 6384/32928, 12384/64428. Logs exibem os tempos locais sem inferir aceleração. Paridade RPC de níveis e defeitos em 1D/2D/3D com Python, tolerância absoluta 1e-8.
- Cancelamento em Chromium disparado pelo progresso do nível zero, por término/reinício do Worker (não preempção dentro do Wasm). Novo cálculo funcionou. Novo servidor de teste devolvendo 404 ao módulo: Rust forçado recusou; Auto relatou Python, `wasm_unavailable`, três tabelas e três Howard Python.
- Gate F7: typecheck, suíte e teste dedicado `node --test tests/unit/f7/rust_cov_levels.test.ts`. O teste ABI real verifica endpoints, bytes direcionais, Picard, -2, cancelamento/liberação e whitelist do progresso. Nenhuma mudança de rollout, retenção de resultados ou fila deste pacote. A auditoria independente determina o aceite.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Worker chama advance e Howard via mapas internos aprovados e conserva rotas anteriores. |
| 2 | Cada estágio distingue chamadas Rust, montagem host, bytes e tempos, sem contar ponte ociosa. |
| 3 | Pela UI 2D 49→64→120 nós; RPC com paridade Python em 1D, 2D e 3D. |
| 4 | F9 reproduziu em build independente, incluindo seletor, negativos e fallback. |
| 5 | F7 restrita a seus arquivos e ajuda F1 segregada nos três caminhos indicados na fila. |
| 6 | Typecheck, 140 testes F7, 22 F1, testes Chromium 3/3 e 404 isolado 1/1; build 48 ativos. |
| 7 | Uniforme permanece 1+1; metadata de cada nível aditiva, teto/configuração não mudados. |
| 8 | Avanços 2 e Howard 1 por nível, estêncil Python; reuso nos níveis 1 e 2. |
| 9 | Auto recupera Picard, forçado recusa; erro DSL -2 não muda de motor. Reinício após cancelamento validado. |
| 10 | Sem alegar pico RSS, ganho, Firefox ou preempção dentro do Wasm. Texto de Picard adaptativo ainda herda “uniforme”. |

## 5. Revisão independente

- Revisor independente: F9, distinto dos autores F7 e F1.
- Commit SHA auditado: ab58e5be52a33e901b74123cfa7a6df28f137985; árvore f8fdac2fc1c7ab7920ea125a159fdc408a669a97 idêntica à de 4eea59dbbb7e18ba7ae23a084caffafd7bba47fe.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a síntese adaptativa híbrida com alvo em caixa e telemetria de nível.
- Build independente: manifesto c808fd7c, wheel 8644a441, Wasm e701ede0. Paridade e diagnóstico reproduzidos em Chromium, não há nova medição de velocidade.
