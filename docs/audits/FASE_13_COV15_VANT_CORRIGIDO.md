# Fase 13 · COV15 · VANT completo no Worker real (campanha corrigida)

Parecer F9 independente, 22/12/2026. Evidência de paridade e desempenho aquecido para o **perfil longitudinal 6D histórico**, não aceite do COV15 inteiro, decisão sobre Automático ou publicação de produto.

## Protocolo e identidade

Usou-se a configuração pública de [`FASE_13_PERF_RUST.md`](FASE_13_PERF_RUST.md), com alvo em caixa, custo unitário, VI harmônica, crítico treinado antes do ator, 1.536 pontos de treinamento, 96 de validação, 40 atualizações, semente 0, ator 14×14 em seu treino, pré-treino de 80 épocas, refinamento de 100 épocas e horizonte 16. Preset D16: coeficientes R=1, B=0,5, C=0, E=0 nas duas fases; D=0 no pré-treino e D=0,5 no refinamento, sigma=0,12. Bateria original de quatro condições iniciais. Para cada estado de Gauss–Newton (desligado/ligado), cinco pares após aquecimento individual, em ordem Python/Rust, Rust/Python, Python/Rust, Rust/Python, Python/Rust. Chromium 151.0.7922.34, Worker real da aplicação. Janela medida: RPC do crítico + RPC do ator incluindo diagnóstico automático; preparação e diagnóstico independente excluídos. Sem medição de partida fria do processo, RSS ou PSS.

- Produto de referência: `5223f290a2a78944405c8a00132de406ae41ac83`.
- Candidata somente de teste: `64c9f756deba6513d38dcbe6b22365e788e2fd01`, árvore `c51e75ac5b836772ea5db7a0a05698ef383cfd17`, pai `b924dfb9cde494d597084d3faf3453b68893af2e`; alteração exclusiva em `tests/performance/cov15_close_receipt.py` (SHA256 `6defadd09a396f29c11bcc8713d0fac188e0804539fbdf365d67aa3557fd5a8a`).
- Manifesto oficial (48 ativos verificados): SHA256 `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361`.
- Pré-requisito funcional: run `51132373958`, artefato `17580011944`, resumo SHA256 `175da0a93c60cfb2e7f24531aea34c73299c723c5d4b793c7a62f51415dd3e48`.
- Campanha corrigida: [run 51165464167](https://github.com/kozttah/ControlLab_Web/actions/runs/51165464167), artefato `17596343128`, ZIP sanitizado 6.882 bytes, SHA256 `01d5418bc6abb250656c515a4cc7bda87cea5db6c5cc2435c856eb1ca82c5010`.
- `vant-receipt.json` SHA256 `cb68a83cb5aafd7b7755319215e4f6f44ab3968f77a7a3479d7e04d2769cd903`; coletor bruto SHA256 `2ba9c9391d7f7cff9c1c2cd89c9150b723c7add16913fccf49dbf25de49cf79b`. O material bruto permanece privado e sua validação científica ocorreu no runner; a F9 verificou o recibo sanitizado, identidade, proveniência e recomputou as estatísticas, sem acesso externo aos pesos/trajetórias brutos.

## Resultados

Todos os 20 braços e os 10 pares foram aceitos pelas verificações científicas. Os quatro estágios (preparação, crítico, ator e diagnóstico independente) retornaram estados válidos em todos os braços. As 40 observações diagnósticas (embutidas e independentes) registraram 4/4 partidas solicitadas, executadas, chegadas, janelas completas e permanências ininterruptas. Os braços Python não executaram kernels Rust. Os braços Rust efetivamente híbridos apresentaram contagens positivas nos estágios principais de VI/busca gulosa, professor do ator, MLP VJP e trajetórias, além dos diagnósticos. O validador no runner verificou paridade numérica, identidade do crítico congelado, pesos, históricos e trajetórias conforme o contrato original.

Ganho por par = tempo Python / tempo Rust. IQR = Q3 − Q1 dos cinco ganhos pareados, quantis inclusivos. Tempos abaixo são medianas por motor (não o quociente das medianas para o ganho).

| Gauss–Newton | Pares válidos | Python (s) | Rust (s) | Mediana (×) | IQR | Mín. (×) | Máx. (×) | Pares >1,5× | Pares ≥3× | Pares ≥10× |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Desligado | 5/5 | 231,197 | 62,010 | 3,768050 | 0,092267 | 3,666611 | 3,783320 | 5/5 | 5/5 | 0/5 |
| Ligado | 5/5 | 249,620 | 65,418 | 3,800740 | 0,025010 | 3,783332 | 3,871227 | 5/5 | 5/5 | 0/5 |

Ganhos em ordem de execução, sem GN: 3,666611; 3,783320; 3,676923; 3,768050; 3,769190. Com GN: 3,790758; 3,815768; 3,800740; 3,871227; 3,783332. A mediana de ambas as configurações supera 3× nesta campanha. Não implica o mesmo ganho em outro navegador, hardware, alvo ou variante do algoritmo.

## Histórico e correção exclusivamente do validador

Não se substitui nem se agrega a campanha inicialmente rejeitada, [run 51145973921](https://github.com/kozttah/ControlLab_Web/actions/runs/51145973921), artefato `17587576226`, ZIP SHA256 `7084e294a1a5f46afbd871b0ae001d8de3636a537178fb1977b11919e7441b87`, com **0/10 pares aceitos**, apesar de 20 braços completos. Sem estimativas de ganho para essa campanha. O diagnóstico limitado [run 51162878623](https://github.com/kozttah/ControlLab_Web/actions/runs/51162878623), artefato `17593255660`, ZIP SHA256 `306e30a57b8682163f9fd23a29705eed6fa59b76e9ea2bcdb758de3e4ee0a2c8`, concluiu os quatro braços, mas ambos os pares foram rejeitados no checkpoint `dto_exact`, motor Python, etapa `prepare`. O diagnóstico não mede ganho qualificado.

O código de interface `view.ts` e `network_architecture.ts` envia deliberadamente uma arquitetura provisória de ator `[1]` na preparação e no treinamento exclusivo do crítico, que não usa o ator. O `critic_config_hash` exclui a topologia do ator. O validador original comparava o DTO completo com a configuração `[14,14]` do ator real, inclusive nesses dois estágios. A reprodução offline com o parser e a fixture original isolou a diferença, sem alterar o hash do crítico, nos dois estados de GN. A correção exige `[1]` **exclusivamente** na preparação/crítico e `[14,14]` no refinamento e no diagnóstico, preservando igualdade canônica integral nas demais informações e as exclusões históricas de revisão gráfica/preset (o preset continua verificado separadamente no treino do ator e diagnóstico). Os 52 testes offline da correção passaram, incluindo falsificadores de topologia, dinâmica, alvo, amostragem, semente, GN, duração e bateria. O número de pares, trabalho numérico, sementes, tolerâncias e algoritmo não foram alterados. A campanha corrigida é nova e independente; não se recalcula retroativamente a campanha rejeitada.

## Disposição F9

PASS exclusivamente para a campanha aquecida VANT descrita. Os resultados de cobertura/tempo e a composição com LQR terminal não devem ser inferidos de um perfil de alvo em caixa. Memória, partida fria e qualificação por perfil permanecem separadas. Não constitui aceite global do COV15, promoção de Rust no Automático, alteração da stable ou autorização de release.
