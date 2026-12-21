# WP-P13-COV-12-F7-BRIDGE · Handoff F7 à F9

Base `ec13b62`. **Sem ativar** novos perfis no RPC, novos endpoints ou alterar a seleção Auto/manual. Os grupos de callbacks são internos; COV13 decide as rotas com evidência. Não há alteração Python, schema, defaults, orçamento ou fila.

- O adaptador científico usa `cl_sim_rk4_batch_v1` (modos grade e sem malha) e `cl_terminal_lqr_batch`, cada qual detectado separadamente. Mantém máscaras/status, os quatro estágios da grade e estágio vazio sem malha; sem editar validação, custos ou retorno do host. LQR acelera só a avaliação em lote de região, custo/gradiente e ação a partir de controlador já construído; não substitui projeto/verificação LQR.
- `STAGE_KERNELS_PYTHON_ADAPTER` agrupa `rust_gpi_kernels`, `rust_direct_gpi_kernels`, `rust_kernels` (VI/perdas, E em lotes quando MLP e transições estão disponíveis), `sim_kernels` e `terminal_kernel`, apenas quando os exports necessários existem. Sem VJP dinâmico, a sessão privada pode preservar forward/GPI convencional; a admissão pública anterior permanece intacta. RNG, retornos/pesos de REINFORCE, custo, seleção da política e Adam continuam em Python conforme as rotas F6.
- Os buffers NumPy são emprestados e liberados em `finally`. Slots Wasm tipados são reaproveitados por sessão e liberados no fecho; novas views são criadas após alocação/crescimento. O cache de IR é por grafo e dimensões. Contagens/timers da ponte registram trabalho concluído e bytes lógicos escritos/lidos, não pico de memória nem prova de ganho. Cancelamento antes/depois da chamada não conta saída cancelada; não se afirma preempção dentro de um kernel síncrono.
- Worker privado em Chromium com wheel e binário do build oficial, sem service worker para o fixture fora do manifesto: contato pontual em grade e quadratura, janela positiva de 1e-13 depois do contato sem malha, fronteira de domínio a 1 ULP (máscara 0/0/1), avaliação e diagnóstico LQR, GPI convencional/direto, E com crítico congelado. Primeiro Worker foi terminado no handshake privado; um segundo frio passou, sem alegar interrupção dentro do Wasm. No cenário medido: simulação 14 chamadas/16 linhas (15 aceitas), 4644/776 B; terminal 9 chamadas/10 linhas, 3908/800 B. São contagens dos casos, não benchmark. E: 10 lotes RK4 de 264 linhas e 10 lotes VJP de rede no caso congelado.
- Testes F7 com binário real também exercitam substituição de modelo, crescimento de memória, cancelamento e supressão independente de export, além das regressões oficiais uniforme/adaptativa/VI. Nenhum resultado científico é gerado pelo Worker privado em produção.
- A atualização do cache de IR é atômica: grafo novo rejeitado não modifica a sessão nem incrementa cópias/chamadas; o mesmo grafo válido anterior volta a funcionar sem reiniciar.

## Reproduzir smoke privado

Depois de `npm --prefix web run build` num checkout descartável, bundle **somente no servidor local de teste**, sem refazer o manifesto nem publicar:

```sh
web/node_modules/.bin/esbuild tests/unit/f7/rust_cov_bridge_smoke.ts --bundle --format=esm --platform=browser --outfile=web/dist/cov12-private-worker.js
PYTHONPATH=. python -m pytest -q tests/unit/f7/rust_cov_bridge_browser.py
```

O fixture lança Chromium (pode escolher o executável com `CONTROLLAB_CHROMIUM`); carrega o mesmo arquivo Wasm e wheel do release. O pacote não modifica o manifesto, Workflow ou as páginas públicas. A F9 deve reproduzir e emitir parecer independente.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Adaptadores confiáveis e versionados para LQR, GPI convencional/direta, perdas e simulação; sem rota pública nova. |
| 2 | Contadores só de chamadas concluídas, bytes reais de arrays separados de etapas Python. |
| 3 | Worker privado com Wasm e wheel de produção reproduziu contato a um ULP, janela 1e−13 e valores/ações. |
| 4 | Independência F9: três classes inválidas rejeitadas preservam cache e chamada válida subsequente. |
| 5 | Fontes e testes F7, mais handoff; nenhum roteamento F1 ou UI alterado. |
| 6 | Typecheck, 143 testes F7, 2 ABI Node e teste privado Chromium independente. |
| 7 | ABI preserva operações existentes, sem símbolos novos exigidos por quem não depende deles. |
| 8 | Memória crescida, troca de modelo, rejeições, reinício e contadores cobertos. |
| 9 | Sem argumento de ganho, RSS, ou preempção dentro de chamada síncrona. |
| 10 | Promoção de perfis e Auto só após a validação do roteamento no próximo pacote. |

## 5. Revisão independente

- Revisor independente: F9, separado da autoria F7.
- Commit SHA auditado: 481c710cb7a9f36eb76716769b557f14ef1b246b, árvore 529cfae59a7b0345831a298352f2e038775a5f5e idêntica ao candidato 530a23e4af99b990c4b698a0748ef322f1f29e58.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a ponte privada com cache transacional e binário real, sem promoção em produção.
