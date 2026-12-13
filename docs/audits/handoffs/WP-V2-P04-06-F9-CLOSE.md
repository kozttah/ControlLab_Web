# WP-V2-P04-06-F9-CLOSE · Bancada MIMO, Wiki e prévia 2.0

Escopo: fechar a fase 4 da prévia; a edição 1.x não foi promovida nem alterada.

- Produto auditado: [PR #6](https://github.com/kozttah/ControlLab_Web/pull/6), revisão `3076da864f8cffca10bd23face03d1935740db87`, árvore `fd0c5776d366f914cd684348d4000d29f2111993`. A primeira tentativa do [CI do PR](https://github.com/kozttah/ControlLab_Web/actions/runs/49151400334) falhou em dois testes anteriores de Controle Ótimo (amostragem de memória em 390 px e segundo download no Firefox). A [segunda tentativa](https://github.com/kozttah/ControlLab_Web/actions/runs/49151400334/attempts/2) passou sem alterar código, limiares ou asserções.
- A mesma árvore integrou a [main](https://github.com/kozttah/ControlLab_Web/commit/c3bb90f5b2200f4f719ce188deb15439e1c9b5d4); o [CI pós-integração](https://github.com/kozttah/ControlLab_Web/actions/runs/49159784206) passou nos oito jobs A–G, incluindo Firefox MIMO; [publicação Pages](https://github.com/kozttah/ControlLab_Web/actions/runs/49161901270) concluída.
- [Índice público de canais](https://kozttah.github.io/ControlLab_Web/pages-channels.json): manifestos baixados e conferidos por SHA-256. Prévia `55ede0ce49a01e65e361cd71db638c70e9adab7d81309f09a5461d670a8951d5`, fonte `c3bb90f5b2200f4f719ce188deb15439e1c9b5d4`; estável `2bc6a2f928f16cf415c0e199dc6795f98f42a57850e3e0d138eea0eef2991f4d`, fonte `42a0811792c3f160f73b42e14dbf6de52f88e591`. Distribuição estável preservada.
- [Prévia pública](https://kozttah.github.io/ControlLab_Web/preview/#mimo_frequency): o exemplo MIMO 2×2 com K=I e blocos independentes certificou cota de estabilidade 0,300005; com D dinâmico e teto 2, a escala constante foi mantida após testar ordem 1. Nyquist nominal produziu P=N=Z=0 e explicitou que não certifica robustez. O ensaio em Worker com escala de ordem 2, distinto do exemplo público, passou em Chromium e Firefox; não se atribui à grade uma prova de faixa inteira.
- [Roteiro no repositório](../../manual/Nyquist_MIMO_Estabilidade_Desempenho.md), [oráculo independente](../../manual/assets/reproduzir_nyquist_mu.py), [suplemento em Markdown](../../manual/Suplemento_Robustez_MIMO_2.0.md) e [PDF A4](../../manual/Suplemento_Robustez_MIMO_2.0.pdf) ligados via README e índice. Wiki pública na revisão `19c88e3bf7135a6471f79543244c2cf5bf871f02`: [roteiro de Nyquist MIMO](https://github.com/kozttah/ControlLab_Web/wiki/Nyquist-MIMO,-estabilidade-e-desempenho-robusto), [Home](https://github.com/kozttah/ControlLab_Web/wiki), [Manual didático](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico) e [Documentos diretores](https://github.com/kozttah/ControlLab_Web/wiki/Documentos-diretores).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | [Contrato MIMO v1](../../../contracts/operations/mimo.uncertainty.v1.md) com topologias, pesos por canal e limites de ordem; apenas blocos dinâmicos complexos LTI para o perfil escalado. |
| 2. | RPC, proveniência restaurável, validação tipada, redução opcional recertificada e reanálise após reabertura do projeto. |
| 3. | Síntese nominal e robusta por realimentação dinâmica de saída via LMI com recuperação e verificação independente do certificado. |
| 4. | Critério de Nyquist distingue realização interna nominal, garantia do pequeno ganho e desempenho robusto estruturado. |
| 5. | Oráculo analítico do roteiro e contraexemplo admissível para a meta 0,55; meta 0,59 certificável com o mesmo K escalado. |
| 6. | CI A–G exato no PR e na main, com Worker Pyodide real em Chromium e Firefox e viewport 390/1180 px; jornada pública confirmada. |
| 7. | Ponderações dinâmicas por canal, canais com peso zero, plantas retangulares e ação integral nas saídas escolhidas; guiado por contrato e testes. |
| 8. | Cascata D biprópria de ordem adaptativa, inversa da mesma parametrização e caso em que ordem 1 não certifica, mas ordem 2 certifica. |
| 9. | Busca amostrada só propõe candidatos; cota de faixa inteira decide aceitação e o controlador original sobrevive à redução não certificada. |
| 10. | README, índice, manual e Wiki sincronizados; o manifesto e a interface pública foram conferidos sem alteração do canal estável. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado e verificado no canal prévia: c3bb90f5b2200f4f719ce188deb15439e1c9b5d4.
- Data (UTC): 2026-12-13.
- Veredito F9: accepted, escopo prévia 2.0.
- F9 confirmou por inspeção independente os manifestos, o bundle público, a Wiki e o oráculo racional. O contraexemplo para meta 0,55 tem ganho 0,574278607. Na reprodução da coordenação em Pages, a meta 0,55 não certificou (cota 1,038633), enquanto 0,59 certificou (0,976690 com escala; 1,018009 sem escala), com o mesmo K e estabilidade robusta em ambas.
