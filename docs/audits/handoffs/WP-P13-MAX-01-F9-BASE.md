# Handoff — WP-P13-MAX-01-F9-BASE

## Escopo
Baseline do Gauss–Newton **convencional** antes de portar as avaliações em lote. Dez perfis caixa ou alvo por ponto com LQR, GN ligado/desligado quando aplicável. O GN executa no host nesta linha de base; este aceite não muda código de produto, Automático ou COV15.

## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | A F9 reaplicou o R5 na base `104c6664` e confirmou a árvore `2f042402574be41a2a22efe4b0ae86702ae4a3cc`. |
| 2 | Build da fonte medida `05311c6` com 48 ativos e manifesto registrado. Bundle da auditoria com ZIP SHA-256 `5c65e333ad475d602a9bd027076678626afb4f287fdf01eecbac6560eabe73d6`. |
| 3 | Corpus: 10 perfis, 50 pares aquecidos AB/BA e 20 braços em partida fria. Metadados e integridade por perfil. |
| 4 | Recálculo independente das medianas e IQR; 12D caixa GN desligado em 2,99973× não equivale a 3×. |
| 5 | Gates independentes: governança, formato, 19 testes amplos, quatro oráculos analíticos e validação fail-closed do corpus. |
| 6 | O gate reprova sem ZIP e em mutações que retiram contadores de execução exigidos. |
| 7 | No alvo por ponto, o mesmo estágio GPI comprova RK4, terminal e MLP forward/VJP; diagnóstico separado não credita treino. |
| 8 | GN permanece Python e o baseline point não favorece Rust. Nada neste aceite qualifica a otimização em lote, a nova proposta nativa ou o Automático. |
| 9 | R5 só ajusta a receita de reprodução (worktree da fonte medida e retorno ao checkout do gate); sintaxe e caminhos confirmados. Não se repetiram as medições. |
| 10 | Os identificadores efêmeros foram anonimizados de forma consistente; tempos, grandezas científicas e paridade foram preservados. |

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F9 do corpus.
- Commit SHA auditado: e0aa294e7de3857d4e44dd773e2f6a5aa8bc927c
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a linha de base R5 e a árvore acima.

Junto ao registro, seis gates Node de pacotes **pendentes** foram tornados fail-closed na leitura TAP. Validação independente: 35/35 canários de sucesso, filtro vazio, falha, SKIP e TODO, além de testemunho MAX03 real. Sem alteração de aceites anteriores.
