# MAX06A: calibração diagnóstica de variabilidade A/A

A conclusão da [auditoria MAX06A publicada](FASE_13_MAX06A_GPI_LQR_METADATA.md) permanece: não foi demonstrada ausência de regressão de memória. Este adendo não reabre o gate estrito, não testa A/B e não promove código ou Automático.

O R2 teve **0/4 pares cientificamente válidos** e não entra na tabela. O R3 obteve quatro pares diagnósticos, dois por contorno, com o **mesmo A** nos dois braços, em processos separados e sequência alternada por contorno. Compara picos absolutos **observados pelo amostrador** da árvore do navegador, não picos físicos garantidos da janela inteira de solve; a cobertura de suas bordas foi não determinada. A ordem abaixo é cronológica; o sinal é sempre A1 menos A0, não segunda execução menos primeira.

| Par | Contorno | Ordem | Δ RSS (MiB) | Δ PSS (MiB) |
|---|---|---|---:|---:|
| 1 | Zero | A0 → A1 | +5,38 | +6,94 |
| 2 | Quadrático | A0 → A1 | −1,35 | −0,02 |
| 3 | Quadrático | A1 → A0 | −3,25 | −0,90 |
| 4 | Zero | A1 → A0 | +22,72 | +19,67 |

Sete das oito diferenças absolutas de pico excedem 168.960 B; esse **7/8 é só descritivo**, não teste estatístico: RSS e PSS vêm do mesmo par e não são oito replicações independentes. Os 168.960 B são uma **reserva incremental do modelo de admissão** para cache do candidato B no perfil original, não RSS/PSS medidos nem margem para relaxar o gate. Na sondagem A/B original, um par quadrático indicou aproximadamente **+5,35 MiB RSS e +3,93 MiB PSS**; as sondagens adicionais da auditoria ficaram inconclusivas nesses indicadores. Ver diferenças da mesma ordem, ou maiores, em alguns pares A/A mostra que essa medição é sensível à variabilidade entre processos. Não demonstra que o aumento A/B original era ruído, que A e B sejam equivalentes, ou que a reserva explique o pico; B não foi executado nesta calibração.

[Dados diagnósticos sanitizados](evidence/FASE_13_MAX06A_AA_R3.json): ordem, contorno, baseline/pico por métrica e delta em bytes. Os SHA-256 identificam os quatro originais privados; não foram incluídos logs, identificadores, tokens ou amostras de processo.
