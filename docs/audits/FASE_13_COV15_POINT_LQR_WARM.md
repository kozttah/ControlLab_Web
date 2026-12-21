# Fase 13 — alvo pontual com LQR no Worker: composição e desempenho

Este relatório mede **nove perfis pontuais específicos** da bancada, com o mesmo produto de referência `772d565a89b91e2937e9ac4e0a292b5c5bd5b9b3`, no Chromium 158.0.8127.0. É evidência para a Fase 13, não aceite de pacote, alteração de código ou decisão do Automático.

## Protocolo

Por perfil, um braço Python e um Rust/WASM aqueceram o mesmo Worker com o DTO daquela configuração antes dos cinco pares cronometrados. Requisições, leases e resultados do aquecimento não foram reutilizados. Os cinco pares alternaram Python→Rust e Rust→Python, iniciando com Python. No R+B, o crítico congelado do bloco cronometrado foi obtido separadamente e compartilhado entre os dois braços, sem usar o snapshot do aquecimento.

O tempo é o intervalo hospedeiro do envio ao retorno da operação principal: `solve` na malha, `meshless_train` nas rotas sem malha. Inclui o diagnóstico embutido quando previsto naquela rota. Não inclui aquecimento, criação separada do snapshot congelado ou replay externo da malha. Não é a métrica de treino completo do VANT nem partida fria de processo. O IQR é Q3−Q1, usando o segundo e o quarto valores dos cinco ordenados. A razão é tempo Python dividido pelo tempo Rust/WASM no mesmo par: abaixo de 1, o Python foi mais rápido.

A sondagem funcional e de armazenamento anterior foi separada e não gerou tempos de desempenho. Uma tentativa cronometrada anterior parou por falha do observador; seu prefixo ficou excluído integralmente. A presente sessão é um novo lote prospectivo completo. A correção limitou-se à observação do espaço, sem alterar parâmetros, trabalho numérico, relógio, tolerâncias ou ordem. Nenhum braço desta sessão foi excluído.

## Desempenho por perfil

| Perfil com alvo pontual | Mediana Python/Rust | IQR | Mín.–máx. | Pares >1,5× |
|---|---:|---:|---:|---:|
| Malha uniforme 1D | 0,849× | 0,037 | 0,485–0,898× | 0/5 |
| Malha adaptativa local 2D | 0,841× | 0,182 | 0,805–1,032× | 0/5 |
| VI, crítico sem GN | 6,516× | 1,568 | 5,761–8,273× | 5/5 |
| VI, crítico com GN | 1,562× | 0,147 | 1,414–1,786× | 3/5 |
| Refinamento R+B, crítico congelado | 1,443× | 0,031 | 1,365–1,576× | 1/5 |
| GPI convencional, terminal zero / ator / sem GN | 0,880× | 0,029 | 0,853–0,935× | 0/5 |
| GPI convencional, terminal quadrático / enumeração / com GN | 0,835× | 0,056 | 0,741–0,897× | 0/5 |
| GPI direto, B1 | 1,571× | 0,291 | 1,390–1,790× | 3/5 |
| GPI direto, B5 | 2,995× | 0,246 | 2,792–3,222× | 5/5 |

A F9 refez a verificação dos 45 pares, dos 156 registros cronometrados e auxiliares e dos 23 registros de aquecimento. Não houve ativo negado. A malha adaptativa teve 2/5 pares favoráveis a Rust; nas outras três configurações com mediana abaixo de 1× não houve vitória de Rust.

O GPI convencional sem/com GN também muda o terminal e a forma de selecionar ações, portanto **não é uma ablação isolada de GN**. B1 e B5 também não são uma ablação isolada de um termo da perda. O B5 fica abaixo de 3× sem arredondamento. Nessas configurações, Rust foi mais lento nas duas malhas e nas duas variantes de GPI convencional. A execução de kernels em Rust não assegura aceleração no tempo total.

## Composição comprovada, sem crédito para um kernel isolado

Nas malhas, transporte e Howard executaram Rust na mesma resposta de solução que a avaliação terminal, com estênceis ainda no hospedeiro. Na VI, o trabalho de domínio e RK4 do crítico e a avaliação LQR apareceram na mesma fase, não como crédito do professor. No refinamento R+B, o professor e o ator computaram ações e avaliações terminais; no ator também houve VJP nativo da MLP e o diagnóstico permaneceu Python. No GPI convencional, avanço e terminal foram efetivos no estágio do método; não se atribui a Rust a resolução completa do subproblema GN. No GPI direto, o crítico fixo e a fase do ator tiveram execução nativa e terminal; não se atribui adjunto ao crítico fixo. A evidência é de rotas híbridas e só das configurações explicitamente ensaiadas.

Variações de ações, pesos e trajetórias são verificadas nos comparadores aplicáveis ao perfil, na tolerância original. O vínculo do snapshot é exato dentro do fluxo, não um requisito de igualdade bit a bit dos pesos entre motores. Não há dados de RSS/PSS, pico real de memória do navegador, cold-start de processo, dispositivos móveis ou execução C/D/E de produto neste relatório. A configuração do Automático permanece inalterada.

## Rastreabilidade

- Manifesto do produto stock: `5925cfaaa7cd2b3bb981785777613c7cdaa9841c1f3d4138155cc0b6938c404d`.
- Recibo final de ativos da execução: `760ffbc3d283ead0a5012377e4e0296fe3a33ee041c344009aa35e6fa1c62f87`. Recibo do supervisor: `227f88ba11e99948575be9b1d2fb6e570f7f66ac3299f7af55d6d21d7e3d6e89`.
- SHA-256 do conjunto dos 179 registros privados, no formato `caminho relativo + espaço + SHA-256 + LF` ordenado por caminho: `1a6e735e8a286c5f05e0e22774239e763f4419e597863a8422eeb0222229b94d`.
- Arquivo acompanhante publica somente perfil, ordem e tempos de cada par. Os corpos das operações, estados, snapshots e leases não são publicados.
