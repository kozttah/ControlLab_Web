# Handoff — WP-P13-COV15-ADAPT-01-F6-TIE

## Escopo

Correção localizada da marcação em malhas tensoriais adaptativas. No caso de orçamento móvel, os dois motores chegavam à mesma malha e aos mesmos eixos preferidos antes do segundo refinamento. Uma inversão de pontuações por aproximadamente 15 ULPs escolhia nós simétricos diferentes quando cabia somente um deles. O erro de valor interpolado fora dos nós era 1,8768688e-4, acima da tolerância 1e-8. A regra nova agrupa empates numéricos com âncora na pontuação máxima do grupo, banda relativa 128ε de binary64 e desempate por eixo/nó; fora da banda preserva a ordem. É uma convenção de desempate, não um teorema global de identidade das malhas nem preservação bitwise da geometria anterior. O total original na ordem descendente, os escores, a massa 0,6, as tolerâncias científicas, os limites, o cancelamento e a retenção da última política válida permanecem inalterados.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | F6 | Sem mudanças de DTO, ABI, seleção de motor, orçamento ou controle. | CONFORME |
| 2 | Proveniência | Nativo | Comparação Python/Rust em CPython; não se credita execução Worker. | CONFORME |
| 3 | Oráculo | F6/F9 | Reposição da ordenação original em memória reproduziu a falha; agrupamento ancorado, não encadeado e ordem fora da banda testados. | CONFORME |
| 4 | Paridade | Nativo | Geometria e política coincidentes nos quatro braços null/cap2; valores nodais max Δ1,0697e-13 e fora dos nós ± max Δ2,498e-15, tolerância original 1e-8. | CONFORME |
| 5 | Ownership | F6 | Somente adaptive_tensor.py, teste unitário F6 e este handoff. | CONFORME |
| 6 | Gates | F6/F9 | Comando literal sobre o plano vigente: governança 356/33/385, formatação, Rust 10/10 e build release, roster Python exato 23/23 sem skip/failure/error, 26,390 s. | CONFORME |
| 7 | Schema | Preservado | Nenhuma alteração de schema ou de critério de chegada/parada. | CONFORME |
| 8 | Artefatos | Nativo | Dois postimages e objeto remoto exatos verificados pela F9; JUnit estrito auditado. | CONFORME |
| 9 | Desempenho | N/A | Sem benchmark de aceleração, promoção do Automático ou publicação Worker qualificada por este aceite. | N/A |
| 10 | Falhas/recuperação | Nativo | 1331→2535→4080 nós e shape 17×15×16 em ambos motores; retorno por recurso retém a última política; capped2 difere somente no motivo de parada. | CONFORME |

## Evidência e parecer

Patch f652e9acc5c14bcbfe569faabcc8d2d829bc472d29a272fc2bbdc636d3ce9499. Postimages, SHA-256: adaptive_tensor.py 2738517e6f77722219be40b850397f204224561b72cb9e287f727ccf3b1b65ed; test_optimal_control_adaptive_tensor.py 8cdc068ef2914617910e996184700365c0cc9df611bd1914ec899de8fd9a0d61. Plano publicado em 70d982f312c2fe42ca2a7cc836a97d587ff793e3, objeto científico 6999e0e83b527c4d381ebe29f53e0a428e4aba08 tree ebf18ad076ba14c0b22d5bd15df3410253907904. A F9 conferiu o delta remoto exato de dois arquivos, a igualdade com os postimages, a ausência de alteração de produto durante a integração do plano, a execução independente das 23 testemunhas nativas no candidato congelado e a reprodução da falha original. No rebase, comando de aceite SHA256 8496f9230585fa9b5752c6477bc2ee59fa0e2847f48077a11e2c3b08ee1e1e9a (script com newline 184df35ed7e0e9d1d68953342a1972109055f4c2ca034792726dca9c527b4c85), JUnit 3726 bytes SHA256 4ac1ef3b4775e8d4aceff1673428dc98579a44de6bf9a2814e2d23fc05923770, 23 identidades exatas. A F9 verificou independentemente o mesmo predicado do JUnit. Nenhum dado bruto ou política incluído na documentação.

Parecer F9: accepted exclusivamente para ADAPT-01 no escopo científico CPython/Rust nativo, 2026-12-22 UTC. ADAPT-02 permanece PENDING e exige revisão independente no Worker real, sem efeito na stable, no Automático ou na aceitação COV15/MAX20.
