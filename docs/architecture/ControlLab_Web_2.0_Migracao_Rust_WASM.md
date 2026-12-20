# ControlLab Web 2.0 · Fase 13 · Migração do controle ótimo para Rust/WASM

**Fase 13 reaberta em 20/12/2026.** [Auditoria de 20/12/2026](../audits/AUDITORIA_FASE_13_RUST_WASM_2026-12-20.md). Os onze aceites originais permanecem no histórico. Nove pacotes corretivos integram esta mesma fase. A saída passa a ser `WP-AUDIT3-FIX-P13-20-F9-CLOSE`. Python permanece padrão até decisão independente por perfil.

Abertura em 19/12/2026 na main. [Documento diretor da bancada](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md) · [Fila de desenvolvimento](ControlLab_Web_2.0_Fases_WorkPackages.md) · [Registro executável](../../PROJECT_STATE.json).

## Decisão e fronteira da migração

Desenvolver um núcleo numérico comum aos dois métodos da bancada. A entrada depende dos aceites F9 das fases 11 e 12. Os onze pacotes originais seguem a ordem abaixo, cada um condicionado ao aceite do anterior. O registro executável fixa responsáveis, caminhos e comandos de aceite. As suítes novas ali nomeadas são entregas a implementar nos respectivos pacotes. A abertura mantém a cota, os aceites e o motor em uso inalterados. Outras bancadas, SDP e os limites dimensionais ficam fora do escopo.

Python conserva validação e análise de expressões, configuração, preparação do LQR terminal, contratos, persistência lógica, referência científica e verificação independente das trajetórias. TypeScript conserva interface e coordenação do Worker. Rust recebe o grafo validado e blocos numéricos, sem executar texto fornecido pelo usuário. Separar biblioteca nativa testável e interface WebAssembly versionada. Compilar no build da aplicação, sem compilador no dispositivo. Começar pelo alvo wasm32-unknown-unknown usado nos pilotos. SIMD é opcional, com execução escalar equivalente.

Manter no módulo as estruturas grandes durante a solução, com uma instância por tarefa ativa. Transferir modelo e eixos uma vez, agrupar pontos por lote e devolver política, valores, metadados e diagnósticos necessários. Separar identidade científica do problema de versão do binário. Registrar motor solicitado e efetivo em cada etapa. Conservar a possibilidade de reabrir projetos antigos sem artefatos WASM locais.

## Experimentos já implementados

A branch [experimental/meshless-rust-wasm](https://github.com/kozttah/ControlLab_Web/tree/experimental/meshless-rust-wasm/experiments) contém dois pilotos isolados. Os links abaixo fixam a revisão a712b092a56b2761056b7881b6afb7e6d65f9992 para reprodução. Consultar em checkout separado. Seguir os comandos dos respectivos README, sem importar os adaptadores experimentais na aplicação.

- [Sem malha e instruções](https://github.com/kozttah/ControlLab_Web/tree/a712b092a56b2761056b7881b6afb7e6d65f9992/experiments/meshless_rust_wasm). Estudar build.py para a fita de expressões, kernel.rs para RK4, produtos adjuntos, busca e perdas, adapter.py para lotes e probe.py para comparações com pesos congelados. No Chromium, térmico 6D de 357,29 para 8,13 s e VANT 6D de 117,17 para 2,26 s, com contatos preservados. Referência longa única e código especializado por planta. Os fatores de 44× e 51,9× precisam ser reavaliados no interpretador genérico. Os treinos longos 12D e 20D não tiveram pares Python completos. No 20D houve permanência em 4/6 partidas.
- [Com malha e instruções](https://github.com/kozttah/ControlLab_Web/tree/a712b092a56b2761056b7881b6afb7e6d65f9992/experiments/grid_rust_wasm). Estudar graph em bench.py, Graph e Table em solver.rs, a ponte em worker.js, edges.py e verify.py. O mesmo módulo de 54.555 bytes resolveu seis configurações. [Dados do navegador](https://github.com/kozttah/ControlLab_Web/blob/a712b092a56b2761056b7881b6afb7e6d65f9992/experiments/grid_rust_wasm/browser.json). Em 59.049 nós e três ações, medianas de 4,991 s no Python, 1,724 s com transporte Python e Howard Rust e 1,327 s com ambos em Rust. Nenhuma decisão nodal divergente nos seis casos. O piloto cobre malha uniforme, uma entrada, caixa e passagem direta. Seus limites internos, asserts e buffers de diagnóstico não definem o contrato público.

## Invariantes científicos

Usar H(J)=J/(1+J). Para valor harmônico interpolado z e custo acumulado g, a composição é (z+g(1−z))/(1+g(1−z)). Verificar z próximo de 1 sem inversão instável. Respeitar primeiro contato, ação mantida, admissibilidade, custo de tempo mínimo ou quadrático com parcela temporal positiva, região terminal e lei local selecionadas. Distinguir interpolação espacial em malha de avaliação neural. Preservar no modo sem malha a VI com crítico anterior congelado e o ajuste posterior do ator. Verificar separadamente regressão, violação de Bellman e retorno por trajetória, incluindo horizonte, máscaras e normalizações. Não inferir convergência neural a partir de resultados tabulares.

## Etapa 1 · Modelo genérico e diferenciação reversa

### WP-V2-P13-01-F9-ORACLES · Fixar oráculos e protocolo de comparação Python, Rust nativo e WASM

Congelar entradas, sementes e perfis antes do porte. Usar integrador com solução analítica, derivadas manuais e casos de domínio, empate, alvo, inalcançabilidade e limites. Registrar referência vetorizada, tempos frios e quentes, resíduos, ações e trajetórias. F9 justifica tolerâncias por grandeza antes de verificar o candidato.

### WP-V2-P13-02-F1-CONTRACT · Definir contrato versionado do modelo e das capacidades do motor

Reaproveitar o parser, validar símbolos, tipos, ordem topológica, dimensões, custos, controles, domínio e terminal. Projetar formato com versão, operações permitidas, tamanhos e erros estruturados. Verificar round-trip de projetos legados, opcodes inválidos, ciclos, NaN e estouro de tamanho antes de alocar. F9 aprova mudanças em contracts/.

### WP-V2-P13-03-F6-TAPE · Implementar interpretador genérico e diferenciação reversa

Construir biblioteca Rust e cdylib wasm32-unknown-unknown em control_lab/optimization/optimal_control/rust/ com Cargo.lock e receita de build. Um binário para modelos distintos. Reutilizar buffers, executar em f64, acumular adjuntos em subexpressões compartilhadas e retornar produtos vetor-jacobiano de estados e controles. Verificar derivadas analíticas, direcionais e pontos não diferenciáveis. Declarar operações sem suporte.

## Etapa 2 · Treino sem malha de 6 a 20 estados

### WP-V2-P13-04-F6-VI · Portar VI harmônica em lote e busca gulosa do crítico

Preservar inicialização, ordem de amostras e alvos pelo crítico anterior congelado, sem ator. Comparar sucessores RK4, custos por trapézios, máscaras, composição harmônica, saturação, nominal e empates. Testar Gauss–Newton amortecido ligado e desligado e custo quadrático com termo temporal. A simplificação de posto um do piloto exige a hipótese de custo unitário fixo.

### WP-V2-P13-05-F6-ACTOR · Portar refinamento do ator e gradientes de trajetória

Consumir o crítico congelado com identidade verificada. Conferir cada componente da perda configurável e suas combinações, pesos nulos, gradientes e atualização com lotes idênticos. Retropropagar pelo RK4 e retorno harmônico com horizonte configurável e parada por contato. Validar critic-only sem comando e treino em duas etapas. Manter Adam em Python inicialmente e medir a transferência de pesos.

## Etapa 3 · Método semi-lagrangiano com malha de 1 a 5 estados

### WP-V2-P13-06-F6-HOWARD · Resolver a política em Rust a partir do transporte Python

Importar custos, máscara, índices e pesos uma vez por tabela. Reproduzir busca reversa, política testemunha, avaliação inferior e superior, melhoria, empates e detecção de ciclo. Conferir histórico, resíduo, amplitude e motivos de parada. Exercitar estados inalcançáveis e limites de ambas as iterações.

### WP-V2-P13-07-F6-TRANSPORT · Construir transporte uniforme e adaptativo com terminal local

Preservar trapézio implícito com comando constante, integral trapezoidal, simplex, saídas do domínio, múltiplos atuadores e refinamento adaptativo. Conferir índices ativos, positividade e soma dos pesos, decisões fora dos nós e histórico por refinamento. Receber ganho e região LQR do Python. Exercitar a dinâmica rígida do piloto e recuperar via caminho Python verificado quando Picard falhar.

## Etapa 4 · Worker e interface da bancada

### WP-V2-P13-08-F7-WORKER · Integrar WASM ao Worker com cancelamento e recuperação

Carregar sob demanda no caminho relativo da prévia, negociar versão e capacidades, conferir comprimentos e vida útil das vistas após crescimento da memória. Processar blocos interrompíveis, emitir progresso e liberar buffers. Testar falha de carga, módulo incompatível, reinício, mensagens antigas e cancelamento sem reexecução. Preservar RPCs, limites, persistência e isolamento por tarefa.

### WP-V2-P13-09-F8-UI · Exibir motor efetivo, andamento e motivo de recuperação

Manter seleção científica e etapas da bancada. Exibir execução efetiva, fallback e motivo, sem termos internos na jornada padrão. Testar cancelamento, recarga, retomada pelo crítico, estado sem política, acessibilidade e layouts móveis. Documentar o diagnóstico exportado.

## Etapa 5 · Validação em dispositivos e fechamento

### WP-V2-P13-10-F9-PARITY · Auditar paridade, recursos e desempenho em dispositivos reais

Comparar caminho Python, híbrido e Rust no Worker real. Auditar casos fora do catálogo, cargas corrompidas, memória, montagem, cópias, progresso e cancelamento. Anexar medições por aparelho, navegador e revisão, inclusive falhas. Executar a matriz abaixo antes de recomendar ativação por perfil.

### WP-V2-P13-11-F9-CLOSE · Fechar a migração com evidências, documentação e reversão

Revalidar CI A–G, artefato WASM, manifesto e jornada em prévia autorizada. Demonstrar retorno ao Python sem migração do projeto. Revisar README, índice, guias da bancada, Wiki, manuais e PDFs afetados. Anexar links, versões, justificativas e limitações no handoff. Pendência necessária impede fechamento. Sem promoção automática para stable.

## Matriz de qualificação e ativação

1. F9 fixa versões, casos e limites de erro antes do porte. Repetir seis malhas do piloto e acrescentar malha adaptativa, dois controles, terminal LQR e planta rígida. Na VI neural repetir térmico, VANT, anéis 12D e 20D, sementes 0, 1 e 2 e pelo menos uma planta inédita recebida em tempo de execução. Cobrir ambos os custos e busca com e sem refinamento. Separar ensaios curtos pareados de treinos completos.
2. Comparar estados, custos, gradientes e valores por etapa. Para empates usar diferença de custo de ação sob a mesma referência e tolerância pré-fixada. Registrar primeira divergência, resíduo, contatos, permanência, saídas e custo em malha fechada por partida. Falha de prazo ou suporte conta no relatório. O Python sozinho não estabelece correção matemática.
3. Executar em Chromium e Firefox, computador antigo e celular físico, incluindo navegador móvel identificado. Registrar hardware, revisão, versões, carga fria, cinco medições quentes pareadas em ordem alternada, mediana e dispersão, cópias, memória linear e pico total quando observável. Separar preparação, solução, diagnóstico e tempo total. Informar indisponibilidade de instrumentação. Testar cancelamento durante cada estágio e recuperação com o mesmo projeto.
4. Manter Python por padrão até o aceite do perfil. Habilitar Rust somente onde a mediana total melhorar além da variação observada, com paridade, limites de memória e tempo, cancelamento e documentação verificados. Se inconclusivo, manter o perfil em Python e registrar a lacuna. Não trocar silenciosamente método, resolução, precisão, sementes ou horizonte.
5. Prever chave reversível por capacidade. Em erro recuperável, descartar estado parcial, respeitar orçamento restante e reiniciar somente uma etapa compatível a partir de entrada íntegra. Se inviável, reportar erro explícito. Cancelamento e entrada inválida nunca disparam repetição. A F9 registra a decisão por perfil e comprova restauração do caminho Python com projetos salvos.
