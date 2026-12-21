# Fase 13 — Piloto de leitura de PSS no Worker

**Disposição da F9:** evidência de disponibilidade de PSS em marcos definidos de um processo novo, sem qualificação do perfil, alteração em Automático ou encerramento do COV15.

## Escopo e resultado funcional

Uma execução com Rust selecionado explicitamente na malha adaptativa local 2D, em um processo e perfil novos do Chromium. Versão medida: `772d565a89b91e2937e9ac4e0a292b5c5bd5b9b3`, manifesto `5925cfaaa7cd2b3bb981785777613c7cdaa9841c1f3d4138155cc0b6938c404d`. A F9 verificou 11 ativos do manifesto, incluindo o binário WASM do solver, distinto do runtime do Pyodide.

O Worker retornou uma política convergida de 128 nós, com parada por `refinement_limit` (não por tolerância de refinamento). A F9 conferiu a resposta tipada do solve e o replay com a mesma autorização de execução da política. Não restaram processos pertencentes à execução, e o servidor local encerrou as requisições.

## Observações de memória

PSS (proportional set size) atribui a cada processo uma fração das páginas residentes compartilhadas. Somou-se o PSS observado na árvore Chromium pertencente à execução, com leituras sequenciais. Não é uma fotografia atômica da memória.

| Marco observado | PSS (KiB) |
|---|---:|
| Chromium e página de teste já abertos; criação do Worker e carregamento de pacotes ainda bloqueados | 156.139 |
| Worker inicializado, antes de enviar o solve | 522.971 |
| Depois da resposta aceita do solve | 579.038 |
| Depois da resposta aceita do replay | 579.426 |

Uma leitura válida por marco e duas lacunas entre observações: classificação **`partial_ND`**. A leitura de PSS foi demonstrada, mas não houve amostragem periódica durante o solve. As leituras depois das respostas não representam pico de memória nem cobrem as etapas inteiras.

## O que ainda falta medir

- Comparação pareada de Python e Rust: cinco pares alternados para o mesmo perfil, ambos com processos novos, validação científica e cobertura da amostragem verificadas. As amostras atribuídas ao solve devem ser ligadas à requisição real e ter lacunas explicitadas.
- Efeito do observador sobre a execução: comparação separada da medição principal. Latência natural de processo novo: ensaio distinto, sem as barreiras de coleta. Processo novo não significa cache frio do sistema operacional.

O piloto não demonstra economia de memória, desempenho, consumo de pico nem equivalência entre dispositivos. Não muda a implementação, os aceites anteriores ou a seleção de motor.
