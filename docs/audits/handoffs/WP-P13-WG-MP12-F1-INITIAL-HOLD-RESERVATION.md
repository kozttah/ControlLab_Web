# Handoff F9 — WP-P13-WG-MP12-F1-INITIAL-HOLD-RESERVATION

**Parecer:** accepted, exclusivamente reserva CPython privada modelada para cache inicial MP11, default off, preservando transporte, algoritmo e rota pública. MP13 Worker ainda PENDING; MP04 PENDING/inconclusivo. Sem qualificação de GPU física, tempo, memória física ou Automático.

## 1. Identidade e escopo

Candidato isolado `f7ef829db0e2d5888a9ba6644134969ab4b3c795`, árvore `af48ca04db167ca58e728beff4cf776cdacd7270`, parent main `b89c0753791ed2136970de36fabbdb727ad75882` (MP11 já aceito, árvore `5de2ef3087bbab9207034f51102c3e3f12ae32a6`). F9 verificou API commit com exatamente dois caminhos, blob de cada arquivo em ref imutável:

| Arquivo | Blob |
|---|---|
| `control_lab/core/optimal_webgpu_mp_session.py` | `955d06452d2b19b81fd9d7e99e4a3b78ad886142` |
| `tests/unit/f1/test_webgpu_mp_initial_hold_reservation.py` | `55d97dbc773a3b392f26d72cb95252f469a4a53f` |

SHA-256 respectivos `74d58bb9247fe694026d6360be3219a44ae7146008c2557eecfd04a1f402b8bd`, `d6c80fe8d628b673eb48c95ac481e433c7405b0c1cc4132c54c2ab75706fc41c`. F1 produtora, F9 independente; MP11 V3 composição exata preservada, sem alteração F6/F7/EPI/MAX/stable. Gate literal no estado corrente: governança 378/413 e Ruff 0.11.13 strict 419, pytest 58/58 em 8,08s. F9 repetiu 58/58 em 8,03s com `-s -p no:cacheprovider` apenas devido ao executor somente leitura; nenhum teste substituído.

## 2. Modelo, invariantes e limitações

Capacidade privada por sessão, keyword-only `begin_mp_vi(... initial_hold_cache_bytes=0)`; nenhuma alteração de DTO/UI/RPC pública. Default chama literalmente driver anterior sem keyword adicional. Admitir apenas desktop6D2, unit cost, caixa, substep1 e dt≤1 elegíveis, arquitetura14×14 original; perfis não suportados ou sem margem têm cap=0. O transporte original continua `min(B,max(0,L−R))` independentemente de C. A reserva conservadora é `C=min(requested,max(0,floor((L−R−2B−2D−S−J−T)/2)))`, L=256MiB do desktop, R orçamento original de referência critic-only; B margem original antes de clipping; D estimativa estrutural do pior descritor pelo mesmo cálculo original, respeitando width≤512, até5 slots iniciais/3 descida, grafo validado e parâmetros14×14. Reservar 2B e 2D para coexistência anterior/nova e export pré-guard. S=32*w*(5+3)*(nx+nu+8)*8, scratch dos estágios e cópias; J=min(100000*512,floor(B/4)+512) do ledger original incluindo uma entrada; T=2MiB exato, constante versionada e preflight do MP11 para chaves e transientes; segunda C para admissão/resize coexistentes. O próprio MP11 verifica estrutura efetiva antes de alocação e retorna caminho original se não couber. C=0 quando preflight indisponível/inválido/versão divergente, falha de estimador ou residual insuficiente; não reduzir transporte, capacidade original ou alterar fallback/algoritmo para obter cache. A reserva é modelo conservador de bytes, não pico medido de GPU/heap/RSS nem promessa de alocador. Trabalho do crítico, seleção, precisão e guardas originais intactos. Sessão isolada por owner e encerramento/cancelamento/erro devem liberar cache.

Testes incluem derivação independente da fórmula e fronteiras de um byte, recusas de tipos/versão/transiente/modelo, perfil mobile/unsupported, B pequeno/grande, retenção positiva e cap0, contrato DTO sem campo público, cancelamento/owner e fallback; rotina MP11 real com dependência exata e testes F1 históricos. F9 confirma comparação default/off e reserva sem shrink; n=12/20 permanecem explícitos cap0 nesta implementação, não são êxito de ganho. A avaliação física e combinação no Worker serão MP13, sem inventar capacidade não implementada.

## 3. Sessão CPython independente

F9 executou adicionalmente duas sessões privadas completas, caso VANT 6D seed0/u2 congelado (1.536 treino/96 validação), transporte B=67.108.864 B, R=12.520.576 B, pedido0 vs268.435.456 B, fallback `adapter_unavailable` original em todos os grupos; sem GPU, mesmo workload. Ambos 76 grupos, digest/stage/estimated bytes/fallback idênticos, resultado e proveniência iguais excluindo somente training_seconds. Token de sessão é identidade privada distinta, não científico.

| Métrica | Off | On |
|---|---:|---:|
| Transporte efetivo (B) | 67.108.864 | 67.108.864 |
| Cap retenção autorizado (C) | 0 | 40.349.864 |
| Grupos | 76 | 76 |
| Hits/misses | 0/0 | 125/65 |
| Linhas hold evitadas | 0 | 15.840 |
| Pico modelado retenção (B) | 0 | 25.916.170 |
| Retido após fechamento (B) | 0 | 0 |

Cache on fechado, sessão removida em ambos, conservação científica lógica exata. Resultados não são medição física/temporal. O parecer MP11 independente já demonstrou trace/Adam bitwise de simulação CPU; não reclassificar como Worker. MP13 exigirá observação real, par positivo com cap autorizado e caso cap0/recusado, comparador MP04 inalterado e sete adversários. Default público e Auto continuam intocados.

## 4B. Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F1/F9 | Keyword-only privado, default off, DTO intacto | CONFORME |
| 2 | Status/diagnóstico/proveniência | F1/F9 | Reserva C+T+segunda C; ledger e transporte original | CONFORME |
| 3 | Testes prévios | F1/F9 | 58/58 tests, fronteira de um byte, recusas e cancelamento | CONFORME |
| 4 | Confronto independente | F9 | Duas sessões CPython completas, 76 grupos, saída e contadores exatos | CONFORME |
| 5 | Ownership | F1/F9 | Dois blobs F1, MP11 V3 intacto; EPI/MAX/stable intocados | CONFORME |
| 6 | CPython/Pyodide | F1/F9 | CPython privado; Worker defere MP13 | CONFORME |
| 7 | Schema/migração | F1/F9 | Sem DTO/schema ou rota pública nova | CONFORME |
| 8 | Evidências | F9 | C40.349.864, pico modelado25.916.170, 125 hits, cleanup | CONFORME |
| 9 | Experimental | F1/F9 | Cap0 default, nenhuma promoção ou velocidade | CONFORME |
| 10 | Limitações | F9 | 6D2 desktop suportado; memória modelada, MP04/MP13 PENDING | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Commit SHA auditado: f7ef829db0e2d5888a9ba6644134969ab4b3c795.
Revisor independente: F9, distinto da frente produtora F1.
Data (UTC): 2026-12-24.

Integrar somente os dois blobs F1 e handoff/estado, sem ativação pública, sem alterar MP04 ou priorizar Rust/MP no Automático. MP13 diagnóstica privada real permanece pendente.
