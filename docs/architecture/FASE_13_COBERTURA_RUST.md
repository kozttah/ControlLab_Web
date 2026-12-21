# Fase 13 · Cobertura numérica Rust/WASM

## Retomada pelo Fuzzy como Maestro

Base 7e09d5c na main de kozttah/ControlLab_Web. Os sete pacotes PERF têm aceite histórico. Esta extensão reúne dez objetivos funcionais em pacotes separados por proprietário. A fila executável está em PROJECT_STATE.json. Não alterar stable, SDP, cotas nem aceites históricos.

Sincronizar main e seguir AGENTS.md, CL-DIR-001 e o arquivo de cada frente em .agents/agents. Selecionar o primeiro WP-P13-COV pendente com dependências aceitas. Invocar a frente proprietária e a F9 independente. Para entregas F9 separar autor e revisor. Criar o novo teste de cada acceptance_cmd no respectivo pacote e executar também as regressões aplicáveis. Registrar handoff, evidências e parecer. Após aceite, publicar atomicamente na main, conferir SHA remoto e retomar pelo estado remoto. Ao esgotar a cota, deixar explícito o próximo pacote. A abertura da fila não executa agentes.

## Critério de cobertura

O objetivo é acelerar o trabalho numérico de todos os métodos suportados. Python conserva validação, preparação do LQR, referência científica e verificação independente. TypeScript coordena a interface e o Worker. Manter Adam e amostragem em Python se o perfil justificar. Documentar etapas híbridas. Não aceitar simples presença do binário, testes ctypes ou seleção visual como prova de execução. Nenhum perfil pode ser anunciado como acelerado sem medição.

## Pacotes em ordem de execução

### WP-P13-COV-01-F9-BASE · Fixar oráculos, casos e linha de base

Congelar antes dos portes as sementes, tolerâncias, resultados analíticos ou independentes e tempos Python. Capturar na prévia local o caso em que a escolha de Rust para malha não chega ao Worker. Registrar limites atuais e regressões de VI.

### WP-P13-COV-02-F1-RPC · Contratar o despacho por operação e etapa

Em rpc_optimal_control e rpc_meshless, definir injeção interna de kernels, capacidades e proveniência para prepare, solve, train, rollout e diagnose. Não aceitar callbacks do payload. Com adaptadores falsos testar chamadas, indisponibilidade, modo forçado, histórico e restauração. Ativar só capacidades comprovadas.

### WP-P13-COV-03-F6-GRID · Preparar transporte uniforme e Howard para o navegador

Permitir injeção em build_transport e solve_policy sem ctypes no navegador. Preservar trapézio implícito, Picard, simplex, desempates e ações múltiplas. Validar políticas e resíduos contra a base.

### WP-P13-COV-04-F7-UNIFORM · Conectar malha uniforme ao Worker de produção

Usar o despacho existente de transporte e Howard em pyodide_worker. Medir as duas chamadas no binário publicado, testar ausência do módulo, cancelamento e memória. Entregar à F9 prova por RPC real.

### WP-P13-COV-05-F6-ADAPT · Acelerar o ciclo adaptativo completo

Em solve_adaptive encaminhar os kernels a cada nível. Usar cl_transport_advance e Howard. Medir e portar as partes custosas dos indicadores, marcação, estênceis, interpolação e transferência de valores. Cobrir malha tensorial e demais variantes suportadas. Comparar nós, defeitos, contato, política, orçamento e parada por nível.

### WP-P13-COV-06-F7-LEVELS · Integrar refinamentos e registrar execução por nível

Conectar a ABI adaptativa ao Worker com contadores por nível, cópias e progresso. Demonstrar pelo menos dois refinamentos reais, cancelamento entre níveis, reuso seguro e recuperação de falha de Picard.

### WP-P13-COV-07-F6-LQR · Avaliar a região e o custo terminal em Rust

Receber trim, P, K, rho, estados ativos e limites preparados em Python. Testar fronteira da elipse, saturação, custo e transição de controle em malha e sem malha. Conferir contato e permanência com verificador independente.

### WP-P13-COV-08-F6-GPI · Acelerar GPI convencional

Reusar RK4, busca, redes e avaliação de política em lotes de meshless_gpi. Manter agenda de atualização e sementes. Comparar alvos, ações, parâmetros e trajetórias.

### WP-P13-COV-09-F6-DIRECT · Acelerar GPI direto e adjuntos

Cobrir direct_gpi com fita reversa, subpassos e horizontes. Verificar gradientes por diferenças finitas longe de descontinuidades e com referência Python. Testar parada no alvo e fora do domínio.

### WP-P13-COV-10-F6-LOSS · Completar perdas do ator e REINFORCE

Inventariar as perdas existentes, medir cada uma e acelerar rollouts ainda escalares. Fixar amostras de ruído para comparar perdas e gradientes isolados e combinados. Preservar crítico congelado, pesos nulos, snapshots e retomada.

### WP-P13-COV-11-F6-SIM · Acelerar simulação e diagnóstico em lote

Portar as trajetórias de rollout_policy e diagnósticos sem malha, preservando sinais, integração, primeira chegada, permanência, saída e custo. Manter auditoria independente em Python.

### WP-P13-COV-12-F7-BRIDGE · Ligar LQR, GPI, perdas e simulação ao WASM

Expor as novas funções via ABI versionada e adaptador de lotes. Incluir todos os métodos e operações. Medir tráfego e tempo por etapa. Testar crescimento de memória, troca de modelo, interrupção, reinício e ausência de exportações.

### WP-P13-COV-13-F1-ROUTE · Habilitar as rotas comprovadas e o retorno seguro ao Python

Substituir a restrição harmonic_vi sem terminal_lqr por capacidades reais por perfil. Testar os dois GPIs, VI em duas etapas, LQR, solve e diagnósticos. Forçado incompatível falha explicitamente. Em automático só repetir etapa recuperável com entrada íntegra e orçamento restante. Nunca repetir cancelamento ou erro de entrada.

### WP-P13-COV-14-F8-UI · Mostrar motor solicitado e efetivo na bancada

Atualizar view e engine_status. Mostrar automático, Python e Rust, perfil compatível, execução híbrida, motivo de retorno e tempos por etapa ou nível. Restaurar projetos antigos. Conferir desktop e celular.

### WP-P13-COV-15-F9-CLOSE · Auditar cobertura, desempenho e documentação

Executar a matriz abaixo na compilação candidata e confirmar os artefatos da prévia. Publicar dados brutos, relatório por perfil e limites. Atualizar README, guia, índice, Wiki e manuais afetados com evidências. Se houver lacunas, devolver à frente responsável antes do fechamento.

## Matriz de aceite da F9

- Worker real da aplicação com manifesto, SHA, navegador e dispositivo registrados. Medir modos Python, automático e Rust forçado. Verificar operações efetivas e contadores por etapa, inclusive quando parte do cálculo permanece em Python.
- Malha uniforme e adaptativa nos perfis suportados de 1 a 5 estados. Incluir planta rígida, ações múltiplas, refinamento efetivo, empates e interpolação fora dos nós. Sem malha em 6D, 12D e 20D com GPI, GPI direto e VI. Cobrir VANT, sistemas acoplados e uma planta inédita. Incluir GN ligado e desligado quando aplicável, caixa e LQR, custos unitário e quadrático, treino, simulação e diagnóstico. Justificar combinações sem suporte matemático. Não excluir falhas do relatório.
- Fixar tolerâncias antes dos portes. Confrontar valores, controles, gradientes, resíduos, trajetórias, chegada e permanência. Testar projetos salvos, memória, cancelamento e falhas de carga. Entrada, sementes, precisão, resolução, método e horizontes idênticos entre motores.
- Separar partida fria e cinco pares quentes alternados por perfil de desempenho. Medir mediana da razão Python/Rust, IQR, tempos por etapa, cópias e memória. Meta mínima de 3× no fluxo computacional do perfil e objetivo de 10×. Preservar ganhos da VI já aceita. Registrar perfis abaixo da meta, investigar e devolver lacunas à frente responsável. Não promover automaticamente perfis sem paridade e ganho demonstrado. Relatar exceções ao coordenador sem declarar cobertura plena.
- Referências históricas em [migração](ControlLab_Web_2.0_Migracao_Rust_WASM.md) e [medições anteriores](../audits/FASE_13_PERF_RUST_BENCH.md). O modo automático da base já prioriza Rust na VI compatível. As decisões antigas de padrão Python registram o estado da época.

A [auditoria COV15 por perfil](../audits/FASE_13_COV15_RUST.md) registra o que foi efetivamente executado, os tempos, os limites e as lacunas. A presença de um caminho Rust ou uma etapa híbrida não é evidência de ganho nem altera, por si só, a política do Automático.
