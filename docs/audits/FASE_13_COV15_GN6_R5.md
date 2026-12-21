# COV15: nova comparação pareada nos seis perfis com Gauss–Newton

Em Chromium 158.0.8127.0, os seis perfis suplementares da [matriz COV15 histórica](FASE_13_COV15_RUST.md) passaram nas verificações de paridade e despacho: **30/30 pares quentes**. Quatro perfis atingiram mediana de pelo menos 3×; os dois 6D ficaram abaixo. Este recorte não fecha COV15 nem promove motores.

| Perfil GN ligado | Mediana Python/Rust | IQR | Mínimo | Rust mais rápido |
|---|---:|---:|---:|---:|
| GPI 6D | 1,884× | 0,207 | 1,734× | 5/5 |
| VI 6D | 2,959× | 0,490 | 2,492× | 5/5 |
| GPI 12D | 4,149× | 0,222 | 3,036× | 5/5 |
| VI 12D | 6,985× | 0,320 | 6,513× | 5/5 |
| GPI 20D | 4,926× | 0,669 | 4,332× | 5/5 |
| VI 20D | 12,960× | 0,542 | 12,743× | 5/5 |

Os cinco quocientes de cada perfil usam ordem pareada e quartis inclusivos; não é razão de medianas. A medida soma as etapas RPC da matriz curta, incluindo diagnóstico obrigatório e diagnóstico separado. Cada perfil conservou DTO, semente 9 e ordem alternada. Uma única sessão de módulo usou stock MAX04 do commit 772d565, cujos insumos de execução equivalem à main 91976 (não um novo build da main). Os 48 arquivos servidos e o manifesto foram verificados na sessão; registrou-se HTTP 200 do Wasm via service worker e nenhuma recusa. A verificação independente cobriu 78 braços e 195 RPCs de estágio, incluindo braços fora do cálculo quente.

Em GPI convencional, os contadores vinculam a propagação física RK4 de candidatos/stencils ao estágio GPI: formação do sistema, solve e aceitação continuam no host. A VI tem sua própria trilha de operações. Nem desempenho acima de 1,5× nem os quatro resultados acima de 3× autorizam alterar o Automático.

Esta é uma comparação **pareada instrumentada**, não comparação temporal direta com a coleta histórica. A captura dentro do envio e a validação de arquivos fazem parte do aparato comum, sem substituir o workload. A eventual sobreposição com o job E no início não foi quantificada; não se atribui efeito nem se alega isolamento histórico equivalente. Não há resultados inferíveis de partida fria de processo, RSS/PSS, SAB ou outro hardware. O recorte base de 18 perfis e as obrigações pontuais continuam separados.

[Tempos e proveniência sanitizados](evidence/FASE_13_COV15_GN6_R5.json). O JSON contém apenas ordem, tempos agregados dos pares, identificadores de artefatos por hash e contagens permitidas, sem DTO, pesos, IDs de requisição, leases ou envelopes. Permite conferir os quocientes, não republica a evidência científica privada.
