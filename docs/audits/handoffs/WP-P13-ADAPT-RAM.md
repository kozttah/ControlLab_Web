# Parecer F9 · WP-P13-ADAPT-RAM

Entrega adicional solicitada pelo coordenador, fora dos quinze pacotes COV. Em um novo ensaio adaptativo, deixe **Limite de refinamentos** em branco para usar o orçamento da bancada. Um número explícito continua sendo respeitado e pode ultrapassar oito. Projetos antigos preservam o número salvo ou o comportamento padrão histórico quando o campo estava ausente.

Antes de criar a próxima malha, o solver estima o pico de memória da etapa considerando estruturas coexistentes. Continuam valendo as guardas de nós, pares e ações, a tolerância, ausência de progresso e cancelamento. O cálculo indica qual guarda impediu o avanço. Ao parar por recurso, devolve a última política utilizável com status externo parcial se a tolerância não foi atingida. Não é medição de RSS do navegador nem promessa de ausência de OOM.

A mesma integração corrige a regressão detectada pelo gate histórico do navegador na síntese de uma planta estacionária com ação ineficaz: Howard pode concluir sem varredura se a política não tiver suporte transitório. A validação mantém a checagem de suporte, saturação, resíduo e política, sem converter falso retorno em convergência.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Limite opcional no contrato do RPC, schema, persistência, solver e UI. |
| 2 | Motivo de parada específico mais estimativa/limite quando aplicáveis; diagnóstico limitado e contagens preservadas. |
| 3 | Teste de orçamento impede a alocação da malha seguinte e preserva nós, política e rollout do último nível, em comparação com limite manual igual. |
| 4 | Revisão F9 separada dos cinco autores e reprodução do build combinado no Chromium. |
| 5 | F1 cuida de core e persistência; F6 do solver; F7 do protocolo; F8 da bancada; F9 de schema/oráculos/E2E. |
| 6 | 64/64 testes Python e 3/3 Chromium no build final; manifesto db58be6c, wheel 93855bb1, WASM dd8fd53d. |
| 7 | Guarda de número de nós/pares, timeout, arquivo antigo e comportamento uniforme preservados. |
| 8 | Sem teto, o painel ultrapassou o oitavo refinamento; modo 9 explícito retornou 21 nós com simulação. |
| 9 | Dois testes históricos intactos, em 1180 e 390 px, passaram após a correção Howard saturado, incluindo o caso que falhava no CI. |
| 10 | Teto artificial do teste valida a estimativa pré-alocação, não memória física real; sem claim de Firefox ou de tempo de cálculo. |

## 5. Revisão independente

- Revisor independente: F9, distinto dos autores do núcleo, protocolo, interface e evidências.
- Commit SHA auditado: 9e1c374e01bd4ecd67add5996cc0696007f8df25; árvore 151f27cf238d1083860ecac6d4d8fa7cce3545db idêntica à de 967b95b9ea2d27163758382d0e65fcd445517c93.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para o novo limite e a correção Howard, com evidência local de paridade. O deploy depende dos gates remotos.
