# Fase 13 · MAX06A · Diagnóstico pareado a frio A/B

Parecer F9 independente. Evidência diagnóstica da otimização de metadados terminais de Gauss–Newton, comparando **Rust anterior (A) e Rust otimizado (B)**. Não é uma comparação de velocidade Rust versus Python, nem aceite completo do pacote.

## Identidade e protocolo

- Run real Chromium: [51195892177](https://github.com/kozttah/ControlLab_Web/actions/runs/51195892177), primeira tentativa, conclusão success, workflow `55761198a0b6e7deb5e1d0f69e0db4c256eccbdf`. Chromium 151.0.7922.34, viewport 1100×800.
- Artefato `17606611417`, ZIP 6.883 bytes SHA256 `bd59a291cc6647372028c7a6a61c365e0a98496ba2bd2aefb91610e92dcb74e2`; único membro `summary.json`, SHA256 `67248c745ff2493be8bc2ed9e1f0a270b08625654987184603e7c33b42d13a32`. Sem RPCs brutos, identificadores de tarefa ou trajetórias publicados.
- Testemunha de build: run `51138498381`, artefato `17582315963`, ZIP SHA256 `3f59077eef55e902363412140a108c1f7af5da6cd761925f71a427b2a1213e84`, JSON SHA256 `71a7c4018279bfa7c0dfc0dad01b0329b31d20e6596fc30af5dd36771b3d6669`; 48 ativos verificados em cada build e identidade dos binários JS/WASM. Preflight de isolamento run `51141391580`.

- Build A: commit `9095d3e4110110f97b302d8e79c1005ffb4108a1`, árvore `e918f7618fb084b14bc7f5507c34caef9cba42ff`, manifesto SHA256 `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361`.
- Build B: commit `2ed0022a366c17e9b69237d659946f0c1a20e2fe`, árvore `1fa1d59ef0aeece7615b9459c6d3fca1a034361f`, manifesto SHA256 `af9164cf2225bf4354c0dda6e4e90cb14c6bfbb03e86ce46b144eabdc930d65a`.

Dois perfis GPI com Gauss–Newton, terminação quadrática ou zero. Cada perfil teve dois controles científicos Python (A e B) e cinco pares Rust A/B alternados em ordem AB, BA, AB, BA, AB. Total: 24 braços únicos, ordinais 1–24, sem aquecimento. Cada braço teve processo Chromium, grupo cgroup v2, contexto e origem independentes; testemunha de navegador verdadeira, verificação de grupo vazio na saída, nenhum encerramento forçado e zero erros de observação de propriedade. O cache do sistema operacional não foi controlado. O lote não mede RSS/PSS e não é uma campanha de qualificação automática.

## Resultados de tempo

O ganho é A/B (maior que 1 favorece B). IQR = Q3 − Q1 inclusivos dos cinco ganhos pareados. Δ = B − A, medido em segundos. As nove métricas são janelas distintas, algumas sobrepostas; não devem ser somadas. O diagnóstico completo a frio inclui inicialização, preparação e treinamento, mas o replay independente é medido separadamente.

### `point-zero-gn-1`

Configuração fixa, SHA256 `48beb1fd41c8cfb155918cf8fa6b0abc28bfaa40acc72eb9865b696f809e1eb4`.

| Componente | Mediana (×) | IQR | Mín. (×) | Máx. (×) | Δ mediana (s) | B mais rápido |
|---|---:|---:|---:|---:|---:|---:|
| Inicialização total (`boot_s`) | 0,995944 | 0,014926 | 0,983265 | 1,011558 | 0,029020 | 1/5 |
| Inicialização do navegador | 1,020403 | 0,074913 | 0,959935 | 1,049707 | -0,003727 | 3/5 |
| Fluxo a frio | 1,052384 | 0,009232 | 1,048476 | 1,071524 | -0,509425 | 5/5 |
| Contexto, montagem e inicialização Worker | 0,995303 | 0,013127 | 0,981885 | 1,012857 | 0,032746 | 1/5 |
| Preparação | 0,999928 | 0,012441 | 0,984431 | 1,022901 | 0,000029 | 2/5 |
| Replay independente | 0,993196 | 0,014037 | 0,980782 | 1,067627 | 0,001828 | 2/5 |
| Tempo de parede do supervisor | 1,042778 | 0,010571 | 1,031918 | 1,049078 | -0,490485 | 5/5 |
| Até desmontagem | 1,047701 | 0,010722 | 1,037852 | 1,057663 | -0,480183 | 5/5 |
| Treinamento | 1,323148 | 0,012105 | 1,280567 | 1,325222 | -0,605054 | 5/5 |

Avaliação terminal: 5359 → 3741 linhas e 2492 → 874 lotes; redução exata de 1618 linhas e 1618 lotes em cada um dos cinco pares. Metadados terminais em B: 2130 acertos, 121 faltas, 1271 linhas; zero retornos por capacidade. Os demais contadores não terminais permaneceram exatamente iguais nos cinco pares.

Digest científico após round-trip JSON: controles Python A/B `0a9842566402eb0f0683879920b35abbd40fee44f213a6bd0f7df31cdebe7892` (idênticos); Rust A/B nos cinco pares `0a9842566402eb0f0683879920b35abbd40fee44f213a6bd0f7df31cdebe7892` (idênticos). Os digests dos dois motores também coincidem neste perfil.

### `point-quadratic-gn-1`

Configuração fixa, SHA256 `53e8801b95065d35fe065a47f52e6a5147f619f7f812a7167481174549bb0322`.

| Componente | Mediana (×) | IQR | Mín. (×) | Máx. (×) | Δ mediana (s) | B mais rápido |
|---|---:|---:|---:|---:|---:|---:|
| Inicialização total (`boot_s`) | 1,010307 | 0,014309 | 0,991477 | 1,014424 | -0,072165 | 3/5 |
| Inicialização do navegador | 1,012708 | 0,043016 | 0,940900 | 1,066027 | -0,002260 | 3/5 |
| Fluxo a frio | 1,063055 | 0,009927 | 1,050876 | 1,075613 | -0,614268 | 5/5 |
| Contexto, montagem e inicialização Worker | 1,010040 | 0,016443 | 0,989664 | 1,015290 | -0,068647 | 3/5 |
| Preparação | 0,999331 | 0,018625 | 0,991327 | 1,015308 | 0,000263 | 2/5 |
| Replay independente | 1,002129 | 0,007942 | 0,992211 | 1,024346 | -0,000578 | 3/5 |
| Tempo de parede do supervisor | 1,052436 | 0,014239 | 1,037415 | 1,054794 | -0,597411 | 5/5 |
| Até desmontagem | 1,058082 | 0,012737 | 1,044357 | 1,061654 | -0,579973 | 5/5 |
| Treinamento | 1,279646 | 0,062240 | 1,259027 | 1,340008 | -0,564210 | 5/5 |

Avaliação terminal: 5297 → 3695 linhas e 2450 → 848 lotes; redução exata de 1602 linhas e 1602 lotes em cada um dos cinco pares. Metadados terminais em B: 2126 acertos, 170 faltas, 1252 linhas; zero retornos por capacidade. Os demais contadores não terminais permaneceram exatamente iguais nos cinco pares.

Digest científico após round-trip JSON: controles Python A/B `264ad4443d3ffdb930513f839a3493e99eb3ec4b18150051ce59e2ccdd483087` (idênticos); Rust A/B nos cinco pares `8877b4d114d31e3f256147473cc0660fce2292941ff40f78edb3700ec6ffdc7a` (idênticos). O digest Python difere do Rust neste perfil; a paridade numérica foi verificada no runner pelas tolerâncias científicas existentes, não por igualdade bit a bit entre os motores.

## Disposição e limites

A F9 recomputou, a partir dos tempos pareados sanitizados, as medianas, IQRs, mínimos, máximos, diferenças temporais, contagens de vitória e reduções terminais. Os 10 pares Rust A/B mantiveram igualdade dos digests científicos após round-trip JSON, contadores não terminais e redução terminal; os controles Python A/B permaneceram invariantes. O recibo não demonstra igualdade binária IEEE FP64 **antes** da serialização no navegador (testemunha bitwise não medida); os dados brutos foram validados dentro do runner, não inspecionados externamente.

O resultado aquecido histórico da otimização, registrado separadamente (10/10 pares, aproximadamente 1,57–1,58× em treinamento, 1,45–1,47× na janela total aquecida), não deve ser agregado a esta campanha a frio. Neste diagnóstico a frio, os ganhos medianos de treinamento foram 1,323× e 1,280×; os ganhos no fluxo completo foram 1,052× e 1,063×, ambos com cinco vitórias em cinco pares. A inicialização domina o custo de ponta a ponta. Esses ganhos são específicos dos dois perfis e da infraestrutura observada.

PASS exclusivamente para a execução diagnóstica pareada de partida fria. A memória não foi medida; não há qualificação de desempenho global, promoção do Automático, aceite integral de MAX06A/COV15, alteração de produto ou autorização de release.
