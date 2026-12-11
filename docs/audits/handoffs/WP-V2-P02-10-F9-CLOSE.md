# Handoff F9 — WP-V2-P02-10-F9-CLOSE

Escopo: bancada de controle ótimo da prévia 2.0, sem promover ou alterar a edição estável. Candidato integrado 8500e5cdd3521db98ef74e40facd18f4fb56aaa3, árvore 56aae3ff2f031b65fbb935d9ab874fe9c0192c09. Aceite final só depois do CI A–G exato, das duas rotas públicas e dos testes na prévia servida.

## Evidência

- Normativo local: oráculo matemático, Pyodide real, interface Chromium a 1180/390 px e memória; 13 passaram (44,37 s), sem skips, em Linux. Exemplo 1D de tempo mínimo: 17 nós; uma síntese, valor harmônico 1/3; observação de 0,25 s termina em x=0,25 por horizonte; observação pedida de 0,75 s termina no alvo em 0,50 s, custo 0,50 s. Todos os comandos observados vêm do catálogo discreto.
- Oráculo 2D congelado: média do erro absoluto nas sondas fora dos nós, 0,05816 a 0,01651 com 9 a 43 nós na corrida comparada ao valor analítico. Parada por limite de refinamento, não limite de erro certificado; malha uniforme fina é mais precisa nesse caso.
- Ensaio 5D: 3.125 nós, 3 ações, 9.375 pares, estêncil de 6, residual Bellman final 6,35e−10. Chromium 158.0.8127.0, host Linux x86-64, amostragem aproximada de 75 ms de RSS/PSS pela árvore de processos do navegador, incluindo Workers e overhead do navegador. RSS total amostrada: 1.026.977.792 B desktop e 1.022.275.584 B perfil móvel 390 px no mesmo host. PSS: 798.824.448 B e 793.778.176 B. PSS de base: 789.882.880 B / 792.332.288 B; diferença observada 8.941.568 B / 1.445.888 B. São amostras de um caso, não medição em Android real, promessa para toda grade/CPU, nem tamanho de heap Wasm. Limites pré-alocação: desktop 100.000 nós, 125 ações, 1.000.000 pares, 384 MiB estimados; móvel 25.000 nós, 49 ações, 200.000 pares, 96 MiB; limites simultâneos, orçamento estimado não é pico.
- [CI A–G](https://github.com/kozttah/ControlLab_Web/actions/runs/48699698124): oito jobs verdes (A–G com as duas matrizes de B). No job E, 85 casos Chromium, um ciclo de atualização Firefox e dois percursos da bancada em Firefox (1180/390 px) passaram; G executou 126 casos. O candidato anterior falhou exclusivamente na asserção de teclado que ainda esperava sete abas; a checagem passou a exigir as oito, foco/conteúdo no End e a mesma sequência anterior com ArrowLeft. Alteração apenas no teste/ratchet..
- [Prévia pública](https://kozttah.github.io/ControlLab_Web/preview/): o [publicador](https://github.com/kozttah/ControlLab_Web/actions/runs/48701885570) passou e as duas rotas retornaram HTTP 200. SHA-256 do manifesto da prévia f761798ca14f2a982480ddf7d78a4c6faf4f49981aaae2db5940e85577e5f9c8; estável 2bc6a2f928f16cf415c0e199dc6795f98f42a57850e3e0d138eea0eef2991f4d, ambos iguais ao índice. Chromium 158 real no domínio público: 1180 e 390 px com os dois horizontes, arquivo completo e leve passivo, recusa de orçamento e saturação, cancelamento com Worker reiniciado e nova síntese convergida. Em contexto separado, recarga servida pelo Service Worker sem rede e nova síntese 1D convergida..
- Documentação: README, índice, [suplemento Markdown](../../manual/Suplemento_Controle_Otimo_2.0.md) e [PDF A4](../../manual/Suplemento_Controle_Otimo_2.0.pdf), duas páginas renderizadas e verificadas; manual histórico 1.x preservado. Revisão da Wiki: edd3702690d561cfe2cddc0651d3d8419d44ea38; [Home](https://github.com/kozttah/ControlLab_Web/wiki) e [Manual didático](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico) incluem os links e preservaram o conteúdo anterior..
- Limitações: malha uniforme até 5 estados, adaptativa somente 2D, custo livre validado por sintaxe/amostragem sem prova global de hipóteses, resíduo e amplitude discretos não certificam chegada contínua. Detecção de alvo na simulação avalia subpassos amostrados RK4; pode perder cruzamentos estreitos entre amostras. Reabrir .ctrlab não torna resultados confiáveis para execução: recálculo necessário. A limitação PNG preexistente foi registrada separadamente; SVG permanece alternativa.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Escopo científico conforme proposta v0.3, horizonte infinito e valor estacionário; perfis estável/preview separados. |
| 2. | Entradas declarativas e recusas tipadas do domínio, custo, alvo e orçamento verificadas; sem execução de código do usuário. |
| 3. | Trapezoide implícito no estado e custo não constante testados separadamente com referência algébrica independente. |
| 4. | Integrador com solução analítica, duas observações com uma síntese e diagnóstico de falsos positivos de convergência protegidos. |
| 5. | Casos negativos, oráculos congelados e gates antigos preservados; sem suavizar tolerâncias ou remover asserções de largura. |
| 6. | Pyodide em Chromium e Firefox, perfis desktop e móvel, e verificação pública conforme quadros acima. |
| 7. | Fonte no produto Python; .ctrlab completo ou apenas configuração, importado passivamente sem token e com recálculo. |
| 8. | Ensaio 5D medido abaixo da meta apenas no cenário indicado; recusa de orçamento antes de alocar, com limites operacionais explícitos. |
| 9. | Cancelamento e recuperação por reinício sem memória compartilhada; resultados tardios não viram solução e a próxima síntese funciona. |
| 10. | Manuais e Wiki conferidos; sem promoção estável; rastreabilidade SHA, navegador e testes neste parecer. |

## 5. Registro de aceite

- Revisor independente: F9 (oráculos, navegador, auditoria da publicação).
- Commit SHA auditado: 8500e5cdd3521db98ef74e40facd18f4fb56aaa3.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
