# Auditoria técnica da Fase 13 · Controle ótimo em Rust/WASM

20/12/2026 · [Revisão auditada c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0](https://github.com/kozttah/ControlLab_Web/commit/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0) · [Plano de migração](../architecture/ControlLab_Web_2.0_Migracao_Rust_WASM.md) · [Fila](../architecture/ControlLab_Web_2.0_Fases_WorkPackages.md) · [Estado](../../PROJECT_STATE.json)

**Parecer do Codex solicitado pelo coordenador. Fase 13 reaberta.** A revisão contém um núcleo Rust compilável e testes de componentes. O uso dos dois solvers completos pelo Worker e o ganho por dispositivo continuam sem comprovação. O [fechamento original](handoffs/WP-V2-P13-11-F9-CLOSE.md) registra Python como padrão e observações qualitativas de uso. Os onze aceites ficam preservados. Este parecer abre correções e não substitui o próximo aceite independente da F9.

## Evidência e alcance

Na auditoria local passaram 9 testes Rust, 21 testes selecionados via pytest e 3 testes TypeScript em Node. Compilação nativa e wasm32-unknown-unknown concluídas. O ensaio Chromium executou WASM real para a fita de expressões. Não executamos a CI completa nem medimos o treino acelerado no aparelho do mantenedor. A navegação bem-sucedida por si só não identifica o motor.

Com as dependências do projeto, Chromium do Playwright e alvo Rust instalados, reproduzir na raiz da revisão auditada em Linux, antes de aplicar correções.

~~~bash
export PYTHONPATH="$PWD"
manifest=control_lab/optimization/optimal_control/rust/Cargo.toml
cargo test --locked --manifest-path "$manifest"
cargo build --locked --release --manifest-path "$manifest"
cargo build --locked --release --target wasm32-unknown-unknown --manifest-path "$manifest"
python -m pytest -q tests/unit/f6/test_optimal_rust*.py tests/unit/f1/test_optimal_rust*.py tests/wasm/test_optimal_rust*.py tests/performance/test_optimal_rust*.py tests/oracles/test_optimal_rust*.py
node --test tests/unit/f7/optimal_wasm_runtime.test.ts tests/unit/f8/optimal_engine_status.test.ts
~~~

## Achados por objetivo

### P13-1 · Paridade científica de Howard

No [Python](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/control_lab/optimization/optimal_control/policy.py#L340-L354) a última solução parcial contém a política avaliada. O [Rust](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/control_lab/optimization/optimal_control/rust/src/howard.rs#L408-L438) avança a política e faz outra avaliação após esgotar o limite externo. Também usa a média dos limites inferior e superior e um teste de parada diferente. A estabilidade sozinha não comprova o critério de Bellman exigido no Python. Conferir os resíduos sobre a mesma política, com a mesma definição.

| Limite externo | Estado em ambos | Erro absoluto máximo no valor harmônico | Índices de ação distintos |
|---:|---|---:|---:|
| 1 | policy_iteration_limit | 0,3189731794 | 32/81 |
| 2 | policy_iteration_limit | 0,0986863034 | 7/81 |
| 100 | converged em 4 iterações | 3,98 × 10⁻⁹ | 0/81 |

Contagens brutas de índices distintos, sem descontar empates. Não estimam perda de desempenho em malha fechada. Para isolar Howard foi fornecido o mesmo transporte Python aos dois motores. Execute o bloco como script Python após o build nativo. As últimas colunas são respectivamente resíduo de Bellman Python e campo residual Rust, que podem ter definições diferentes.

~~~python
from dataclasses import replace
import numpy as np
from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.rust_bridge import solve_howard_native
from control_lab.optimization.optimal_control.transport import build_transport
from control_lab.optimization.optimal_control.policy import solve_policy
p=OptimalControlProblem.from_dict(dict(states=[dict(name=x,lower=-1,upper=1) for x in ["x","v"]],actions=[dict(name='u',lower=-1,upper=1)],dynamics=["v","-x-0.5*v+u"],target=dict(lower=[-.25]*2,upper=[.25]*2),dt=.125,cost="1+x^2+0.1*u^2",grid=dict(points=[9,9],action_points=[3])))
t=build_transport(p)
for i in [1,2,100]:
 a=solve_policy(replace(p,max_policy_iterations=i),t)
 b=solve_howard_native(t,max_pi=i,max_vi=p.max_value_iterations)
 print(i,a.status,b['status'],len(a.history),b['policy_iterations'],np.max(abs(a.values-b['values'])),np.count_nonzero(a.policy!=b['policy']),a.history[-1].bellman_residual,b['residual'])
~~~

### P13-2 · Worker e recarga

A [biblioteca](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/control_lab/optimization/optimal_control/rust/src/lib.rs) exporta fita, VI em lote, adjunto RK4, Howard e transporte. O [adaptador](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/web/worker/optimal_wasm_runtime.ts#L77-L146) expõe a avaliação da fita e usa disponibilidade para informar motor efetivo. Reproduzimos sucesso seguido de HTTP 404 na mesma instância. O segundo relatório manteve rust_wasm e motivo nulo. Invalidar a seleção anterior ou indicar explicitamente a retenção da versão anterior e a falha da nova carga. A instalação do módulo não comprova execução de uma tarefa.

~~~bash
node --input-type=module <<'JS'
import {OptimalWasmRuntime} from './web/worker/optimal_wasm_runtime.ts'
import fs from 'node:fs'
const r = new OptimalWasmRuntime()
console.log(await r.load({wasmBytes:fs.readFileSync('control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm')}))
console.log(await r.load({wasmUrl:'mock',fetchImpl:async()=>new Response(null,{status:404})}))
JS
~~~

### P13-3 · Treino sem malha

A [ponte nativa](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/control_lab/optimization/optimal_control/rust_bridge.py) testa componentes por ctypes. Os testes de [VI](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/tests/unit/f6/test_optimal_rust_vi.py) e [ator](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/tests/unit/f6/test_optimal_rust_actor.py) validam passos e derivadas. O treino chama a rotina Python. Falta demonstrar que a VI e o retorno multietapa do ator usam os cálculos acelerados durante a jornada real.

### P13-4 · Transporte e refinamento

O [teste de transporte](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/tests/unit/f6/test_optimal_rust_transport.py#L72-L123) chama solve_howard_native com py_tr após construir rs_tr. O caso adaptativo chama solve_adaptive. Esses testes não estabelecem a integração da tabela Rust ao solver e ao refinamento.

### P13-5 · Escolha e identificação

O [teste E2E](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/tests/e2e/test_optimal_rust.py) verifica recuperação e reabertura no Python. Falta vincular a seleção da interface ao motor observado nos resultados de cada etapa, inclusive no uso misto.

### P13-6 · Medição

O [benchmark](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/tests/performance/test_optimal_rust.py#L44-L85) cronometra fita nativa e Python com teto de um segundo. Em Howard confere valores e estado sem cronometrar a cadeia. O [teste Chromium](https://github.com/kozttah/ControlLab_Web/blob/c8d36d9433ac6c2e5fe9f01fcbdf7f37245a51f0/tests/wasm/test_optimal_rust_parity.py) chama cl_tape_eval_vjp. Nenhum deles mede o ganho fim a fim do treino ou da solução com malha.

### P13-7 · Decisão independente

O [parecer anterior](handoffs/WP-V2-P13-10-F9-PARITY.md) manteve Python como padrão. Preservar essa escolha até uma revisão separada da implementação. A experiência com redes menores no celular precisa de par com a mesma arquitetura e orçamento.

## Fila corretiva e critérios de aceite

Cada pacote depende do aceite F9 do anterior. Os novos arquivos de teste indicados nos comandos do estado são entregas dos pacotes. Cada handoff deve identificar revisão, comando, resultados e limitações. Os números dos objetivos permanecem estáveis mesmo quando o contrato precede a integração.

### WP-AUDIT3-FIX-P13-12-F6-HOWARD · P13-1 · Corrigir avaliação e parada de Howard

Reproduzir o oscilador abaixo antes da mudança. Igualar à referência a política devolvida com seus valores, a inicialização, empates, limites inferior e superior, contadores e histórico. Não avaliar outra política ao esgotar o orçamento. Exigir estabilidade e resíduo de Bellman dentro da tolerância. Comparar também limite interno, ciclo, nós inalcançáveis e início adaptativo. Distinguir resíduo da avaliação e de Bellman.

### WP-AUDIT3-FIX-P13-13-F1-CONTRACT · P13-5 · Definir seleção e proveniência por etapa no contrato e nos projetos

Definir python, rust_wasm e auto no RPC, com Python padrão para projetos legados. Registrar motor solicitado e usado, capacidade, versão, identificador da tarefa, contadores por operação e motivo de recuperação. Separar disponibilidade de execução comprovada e identificar caminhos mistos. Verificar ida e volta .ctrlab e identidade do crítico. Submeter alterações de schema à F9.

### WP-AUDIT3-FIX-P13-14-F7-ABI · P13-2 · Ligar as exportações WASM ao Worker e corrigir recarga

Cobrir fita, VI em lote, adjuntos, transporte e Howard com o binário real. Conferir ABI e exportações por capacidade, tamanhos, vistas após crescimento e liberação. Invalidar estado antigo em erro HTTP, versão ou exportação ausente. Exercitar sucesso seguido de falha na mesma instância. Testar cancelamento e proibir resultados tardios.

### WP-AUDIT3-FIX-P13-15-F6-TRAIN · P13-3 · Executar VI do crítico e refinamento do ator em lotes acelerados

Conectar os pontos de chamada do treinador aos cálculos acelerados. Comparar alvos congelados, busca com e sem Gauss–Newton, custos unitário e quadrático, derivadas RK4, cada perda e retorno multietapa. Exercitar crítico isolado e ator com o mesmo snapshot. Verificar gradientes, pesos, decisões e trajetórias. Demonstrar chamadas reais em ambas as etapas. Identificar operações mantidas no Python.

### WP-AUDIT3-FIX-P13-16-F6-GRID · P13-4 · Encadear transporte Rust, Howard e refinamento adaptativo

Usar a tabela produzida pelo Rust como entrada de Howard e testar a cadeia em malha uniforme e em cada nível adaptativo. Comparar máscaras, índices ativos, pesos, custo, LQR, controles múltiplos, política e histórico de refinamento. Verificar que perturbar a tabela de teste altera o resultado esperado. Exercitar falha de Picard e recuperação explícita em Python.

### WP-AUDIT3-FIX-P13-17-F7-ROUTE · P13-2 · Executar os dois métodos pelo Worker de produção

Ligar os RPCs reais aos dois fluxos, incluindo retomada por snapshot. Entregar contagens observadas por etapa. Testar instância nova, caminhos relativos da prévia, orçamento, progresso, cancelamento e reinício. A execução forçada de teste deve falhar se o cálculo esperado não passar pelo WASM. Registrar recuperação explícita sem repetir tarefas canceladas.

### WP-AUDIT3-FIX-P13-18-F8-UI · P13-5 · Oferecer seleção do motor e diagnóstico por etapa

Exibir Python, Rust/WASM e Automático conforme capacidades e perfil habilitado. Indicar motor efetivo, etapas híbridas e motivo de indisponibilidade ou recuperação. Verificar persistência, exportação, acesso por teclado, telas móveis e resultado sem ator. Manter automático conservador até a qualificação.

### WP-AUDIT3-FIX-P13-19-F9-BENCH · P13-6 · Medir paridade e desempenho de ponta a ponta

Executar a matriz da auditoria no Worker publicado ou candidato equivalente identificado. Anexar dados brutos, comandos, hash e decisão por perfil. Exigir falha do teste quando o WASM for removido em modo forçado. Distinguir medição nativa, WASM isolado e jornada completa. Não reutilizar os tempos do piloto como evidência de produção.

### WP-AUDIT3-FIX-P13-20-F9-CLOSE · P13-7 · Reauditar independentemente e decidir ativação por perfil

Revisor independente dos autores deve repetir os contraexemplos e a jornada real, conferir versões, dados, CI A–G, manifesto e reversão para Python. Registrar decisão fundamentada por perfil, atualizar README, índice, guias, Wiki e manuais/PDF afetados com links ou justificativas. Manter a fase aberta se faltar evidência obrigatória. Aceite não publica automaticamente.

## Condições para novo fechamento

Aplicar integralmente a matriz do plano de migração. Cobrir os seis casos em malha, refinamento adaptativo, LQR, múltiplos controles, rigidez, térmico, VANT, 12D, 20D e planta inédita. Usar sementes 0, 1 e 2, custos de tempo e quadrático e Gauss–Newton ligado e desligado onde aplicável. Manter iguais tolerâncias, pontos e orçamentos. Registrar decisões com empates pelo custo, resíduos, chegada, permanência, saídas e custos por partida.

Medir Python, híbrido e Rust em Chromium e Firefox, com computador antigo e celular real identificados. Registrar versão e hash do binário, carga fria, cinco pares quentes alternados, mediana, dispersão, tempos por etapa e total, transferências, pico de memória quando mensurável e cancelamento. Separar perfis sem evidência e manter Python nesses casos. Exigir execução comprovada, paridade e ganho além da variação para habilitar aceleração automática. O encerramento requer evidência obrigatória, decisão por perfil e reversão demonstrada.
