# COV15: nova comparação pareada na matriz base de 18 perfis

A verificação independente confirmou **90/90 pares quentes**, com 234 braços e 416 RPCs de estágio ao incluir as verificações fora da comparação quente. Rust foi mais rápido em todos os pares desta sessão. Doze perfis tiveram mediana de pelo menos 3×; três alcançaram 10×. Os seis abaixo de 3× foram:

| Perfil | Mediana Python/Rust |
|---|---:|
| Uniforme 1D | 1,912× |
| Uniforme 2D | 2,506× |
| Adaptativa tensorial 1D | 2,436× |
| Adaptativa local 2D | 1,983× |
| GPI convencional 6D, GN desligado | 1,519× |
| VI harmônica curta 6D, GN desligado | 2,586× |

A sessão em Chromium 158.0.8127.0 preservou os 18 perfis e cinco pares alternados por perfil da [matriz base histórica](FASE_13_COV15_RUST.md). A ordem inclui o novo caso de VI quadrática 12D com GN no final, separado das seis variantes suplementares. Usou o stock MAX04 do commit 772d565, equivalente nos insumos de produto à main ecca727, não um build novo da main. A paridade incluiu pesos e trajetórias aplicáveis, com a atribuição de estágios nativos e híbridos conferida em cada perfil. Os arquivos servidos e o manifesto foram verificados na própria sessão. A comparação mede a soma das RPCs históricas do perfil, incluindo o diagnóstico separado quando aplicável, não apenas os kernels.

[Dados pareados sanitizados](evidence/FASE_13_COV15_BASE18.json) registram os tempos agregados dos 90 pares por braço, ordem, medianas, intervalos interquartis inclusivos, mínimos, vitórias e hashes de proveniência. Não distribuem a evidência bruta. Os quocientes são calculados por par, não por razão de medianas.

Junto dos [seis perfis GN suplementares](FASE_13_COV15_GN6_R5.md), o inventário prospectivo cobre **120/120 pares**, com 16 de 24 perfis em pelo menos 3×, 24 acima de 1,5× e quatro em pelo menos 10×. São duas sessões independentes com o mesmo aparato instrumentado; essa contagem é descritiva, não uma comparação temporal direta com os resultados históricos, nem autoriza mudar o Automático. Os oito perfis abaixo do limiar não foram aprovados por agregação.

O ensaio não estabelece desempenho de processo frio, RSS/PSS, capacidade de dispositivo, resultados de alvo pontual, ou preservação do ganho no VANT completo. Não muda produto, prévia, eleição de motor, critérios de aceite ou estado do pacote COV15.
