# Handoff F9 — WP-P13-WG-MP02-F1-SESSION

**Parecer:** accepted somente no escopo do contrato privado de sessão MP02 CPython, sem exposição por RPC público, Worker real, hardware, qualificação de desempenho ou Automático. Pai 203420e2deb343435daa6e6bb7f06ee32eafeaa5; candidato b29301a15fa1e4d69cefbee378d29f767b19bb95, árvore 27c292d7d41850f76899e45e151bbaa82cffeb5a. F9 independente da frente F1; ADR-WG-P13-MP / CL-DIR-001 Apêndice E. O contrato trata observações FP32 como originadas de chamador privado não verificado; não atribui execução GPU.

## 1. Identidade e gate local independente

F9 verificou a comparação remota com o pai e os dois blobs exatos locais:
- control_lab/core/optimal_webgpu_mp_session.py, SHA256 957899f961f4cd33f8dd8b170980c97b55ede3adb4e662c58a3e075b6a994892, blob 03e8371d046e634a9a3e0b836e53bfcf590e5b53.
- tests/unit/f1/test_webgpu_mp_contract.py, SHA256 f9964b4fe195973ccdd57fcc5f1c5a0d3b857b2120a6077ac9df139e7b91789f, blob c7d7e0bd06ca38b8750c6f6174cc7f088bd268e3.

Gate local CPython com NumPy 2.3.5, SciPy 1.17.0, Ruff 0.11.13, mypy 1.15.0: governança 371/33/406, Ruff format 1982 blocos históricos /141 arquivos e 396 estritos, lint PASS; auditoria de exceções 33 sem novas ou modificadas. Pytest 111/111, 23 dedicados MP02 e 88 regressões de I02, MP01, I04A e oráculo de exceções; zero skip/error. Mypy sete scripts e pacote 177 arquivos sem erros. Nenhum ajuste nos critérios ou baseline. CI/Pages da integração permanece verificação posterior.

## 2. Contrato e revisão de risco

A sessão privada versionada optimal-webgpu-mp-session/1.0 é de uso único por grupo, restrita à VI harmônica critic-only, GN off, alvo caixa, custo unitário, 6×2/12×4/20×8 e topologia 14×14, com estado proprietário/token opaco, geração, estágio, bloco, snapshot do crítico e digest do descritor. A forma de observação é n×(8+nx) FP32. O mapa de linha/ordinal, IR topológico/opcodes e divisor constante finito não nulo, dimensões, dtype, finitude, contiguidade, identificação e marcadores são validados; dados e IR são copiados para descritor canônico, sem dependência de cabeçalho ndarray mutável fornecido ao chamador. O orçamento limita transporte combinado sobre a estimativa de referência, com limites por perfil e sessão única; a estimativa não é memória física medida, RSS/PSS ou prova de residência WebGPU. MP03 deve validar liberação de PyProxy, buffers e propriedade da execução após await no Worker real.

Ticket privado e identidade de chamador não substituem autenticação física; em particular submitted/readback são booleanos declarados por chamador privado e podem vir de simulador. A proveniência separa reported_gpu_submissions/readbacks de accepted_observation_readbacks/candidates, observation_origin private_caller_unverified, hardware_execution_verified false, engine_effective None se alguma observação foi admitida (Python se apenas fallback). Não há marcador de contribuição GPU efetiva ou certificação por política. O saldo líquido de trabalho f64 é assinado, incluindo trabalho duplicado no fallback. O contrato aceita apenas observações estruturais coerentes; verificações de g/w/score/endpoint, classe e concorrentes seguem MP01 inalterada, e não constituem certificado matemático. Erro da fonte, memória insuficiente, dado malformado, indisponibilidade ou perda de capacidade encerra/reexecuta a referência conforme seguro; cancelamento e identidade obsoleta não publicam resultado parcial. Nenhum importador de JSON projeto/RPC/persistência ativa o contrato; não há rota pública.

## 3. Evidência adversarial e funcional independente

F9 reproduziu contra o rascunho original a reentrada de begin através do callback de cancelamento, que registrava duas sessões; a versão final reserva abertura com try/finally, rejeita reentrada, não deixa sessão residual se callback falhar e permite retry. A revisão também identificou atribuição GPU indevida por booleanos desprovidos de atestado, clamp do saldo por grupo, MemoryError durante validação/cópia; todos corrigidos antes do candidato. Testes independentes adicionais, além do gate 111/111:
- reentrada via cancelamento de begin, apenas uma sessão ativa; callback Busy não avança sessão concorrente; uso cruzado proprietário/sessão e stale/duplicate rejeitados conforme contrato; close idempotente;
- ticket geração booleana / float, stage lista, objeto extra não serializável e digest forjado: erro tipado, capacidade fechada, nenhum resultado;
- marker inválido, flags contraditórios valid=1 finite=0 e ausência de readback: referência integral, zero observações admitidas;
- observação estruturalmente admitida com score negativo na última linha de grupo real 20D: após trabalho parcial escalar, referência integral e saldo observado **−166** (não clamp), nenhum atestado;
- MemoryError injetado na cópia externa e na validação estrutural; ambos resultam em fallback resource_limit e zero readbacks aceitos; erro alocação na exportação de descritor posterior → descriptor None/resource_limit; erro na cópia interna group.resume onde nova tentativa não é segura → ResourceLimitError tipado e sessão fechada;
- cancelamento injetado durante a primeira reavaliação f64 efetiva: CancelledError, sessão fechada e resultado não publicado.

Confronto independente de funcionalidade integral, fixture original congelada VANT 6×2, seed0, critic 1536/96, 2 atualizações, GN off, DTO SHA256 f0873d1635cb97447292dba3edfdc2ad0d4558849441907e2730fd465c09d4e1 do registro MP01. Executou continuação MP01 direta e protocolo MP02 begin/next/resume em todos os 76 grupos com observações do mesmo simulador CPU FP32. DTO final exatamente igual exceto training_seconds, nenhuma publicação de resultado/proveniência em grupos intermediários, geração crescente, sessão retirada do registro após done. Contagens idênticas às da continuação direta: propostas/observações 29.472; vencedores reavaliados f64 851; reavaliações por linha 3.238; grupo integral 24.000; 1.046 fallbacks de linha, 38 de grupo; saldo líquido 1.383 avaliações candidatas f64 dispensadas. Proveniência terminal: 76 submits/readbacks declarados, 76 observações estruturalmente admitidas / 29.472 candidatos, origem private_caller_unverified, hardware_execution_verified false, engine_effective None, nenhum fallback de transporte nessa execução. O resultado não constitui execução GPU, performance ou requalificação científica. Validação científica completa, segunda referência Rust, trajetórias e memória real MP04; benchmark físico MP05; eventual exposição por célula MP06. Rota exata I04B e dependências históricas permanecem pendentes.

## 4. Checklist Apêndice E
| Item | Requisito | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Identidade e escopo | F9 | Pai/candidato/árvore e dois blobs exatos, contrato privado MP02 | CONFORME |
| 2 | Contrato e ciência | F9 | Sessão versão, proprietário/token, geração/snapshot/digest/ordinal, guardas MP01 intactas | CONFORME |
| 3 | Testes | F9 | 23 dedicados, 88 regressões, 111/111 zero skips/errors | CONFORME |
| 4 | Adversários | F9 | Reentrada corrigida, tickets malformados, stale/owner/cancel/MemoryError; fallback sem resultado parcial | CONFORME |
| 5 | Ownership | F9 | Dois arquivos F1, nenhum DTO/RPC público, stable/EPI/MAX intocados | CONFORME |
| 6 | Funcionalidade independente | F9 | Treino real CPython VANT 76 grupos e 29.472 propostas, DTO terminal igual à continuação MP01 | CONFORME |
| 7 | Gates locais | F9 | Governança, Ruff, auditoria exceção, mypy scripts/pacote; CI/preview real pendente | CONFORME |
| 8 | Proveniência | F9 | Booleanos declarados e contagens admitidas não atestam hardware; saldo assinado | CONFORME |
| 9 | Recursos | F9 | Cap combinado estimado com referência; validação e cópia resource fallback/typed close; memória física não medida | CONFORME |
| 10 | Limitações e dependências | F9 | MP03 Worker real/capacidades; MP04 ciência e memória; MP05 desempenho; MP06 interface; sem promoção Auto | CONFORME |

## 5. Parecer independente
Veredito F9: accepted, escopo privado CPython MP02 de sessão/contrato/proveniência não verificada. Não autoriza GPU produtiva, Worker real, certificação de precisão, exposição ou Automático. 
Commit SHA auditado: b29301a15fa1e4d69cefbee378d29f767b19bb95.
Revisor independente: F9.
Data (UTC): 2026-12-24.
