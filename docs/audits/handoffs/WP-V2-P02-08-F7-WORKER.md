# Handoff F9 — WP-V2-P02-08-F7-WORKER

Parecer restrito à ponte pública e ao Worker Pyodide, não ao aceite final da bancada, dos navegadores suportados, de offline ou de deploy.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Seis arquivos dentro de web/bridge, web/worker e testes unitários F7, nenhuma alteração nos algoritmos, estado ou deploy. |
| 2. | O caminho efetivo carrega a distribuição local do Pyodide 0.27.5 e a wheel Python do release. O teste usou Chromium e servidor HTTP local, com Chromium 158.0.8127.0, bloqueio de Service Worker de cache e sem requisição HTTP fora da origem. Hashes de todos os 47 ativos do manifesto conferidos. Não há Numba, segundo motor ou módulo Wasm da bancada. |
| 3. | O integrador publicamente preparado e sintetizado reaproveitou o mesmo token para observar até 0,25 s (x=0,25, simulação termina no horizonte) ou até 0,75 s (chega em t=0,50 s, x=0, custo 0,50 e ação u=-1). Prefixo idêntico e número de ações igual ao de amostras menos um. |
| 4. | Rejeitados o token de outro projeto, de outra revisão, o antigo token após importação e a simulação do snapshot sem recálculo. Snapshot portátil não inclui token nem política nodal. |
| 5. | Progresso real de política tem DTO finito no request certo; a malha adaptativa realmente sinaliza também progresso de nível e preserva aviso/status parcial ao atingir limite de refinamentos. Não houve progresso de outras operações, nem depois do cancelamento. |
| 6. | 51³ nós foram rejeitados pelo orçamento na preparação. Enquanto a síntese real de 29.791 nós estava em andamento, a thread principal do navegador continuou a executar timers. |
| 7. | Ambiente sem SharedArrayBuffer: cancelar encerrou o Worker e recuperou uma nova instância. A planta StateSpace confirmada foi reidratada e produziu o mesmo ganho LQR. Nova síntese e rollout devolveram os mesmos resultados. |
| 8. | Estes testes verificam também ausência de PyProxies ativos, contabilidade criados/destruídos, nenhuma solicitação residual e deadline real de 125 ms (retornou em cerca de 133 ms nesta amostra) como RESOURCE_LIMIT, distinto de CANCELLED. |
| 9. | 112 testes F7 passaram, sem falhas ou skips. Comandos exatos `npm --prefix web run typecheck && npm --prefix web run test:unit:f7`, build estático e `git diff --check HEAD^ HEAD`. |
| 10. | F8 deve consumir o DTO de progresso e manter revisão/configuração da solução ao mudar o horizonte de observação. Aceite de fase ainda exige fluxo visual, arquivos portáteis, navegadores, offline e memória no escopo dos WPs finais. |

## 5. Registro da revisão

- Revisor independente: F9 (ponte e Worker).
- Commit SHA auditado: 2d79d514e4239428e7d302b4d82111b0d2ba9324.
- Base: 961979a.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Manifesto SHA-256: `21bbf45155e684fa7ce80e6dd7839bba2e3842c426b58d56cbc1bd8e679839c6`. A recuperação no Chromium nesta execução, incluindo inicialização fria, levou cerca de 7,3 s; isso não é uma meta de latência. Foram registrados quatro eventos reais aceitos, incluindo o adaptativo, e 10 proxies criados/10 destruídos, zero ativos.
