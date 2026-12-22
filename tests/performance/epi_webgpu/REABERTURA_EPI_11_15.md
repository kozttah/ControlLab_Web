# EPI-11 a EPI-15 · Reabertura científica

22/12/2026 · EXT-EPI-WEBGPU · referência auditada b8cc26b7fcbcb6afe753d7c29c79194dc3706c5d. Último commit da EPI antes da reabertura cde94d0cce0d36671438f72a872690710869384d. Os aceites até EPI-10 continuam válidos no escopo dos ensaios originais. A fila [study.json](study.json) governa o novo ciclo. Produção desabilitada.

## Retomada pelo Neon

Seguir o protocolo de reserva do [README](README.md) na main atual. Trabalhar apenas neste diretório. Processar em sequência os pacotes elegíveis até EPI-15. Para cada pacote, publicar SHA de referência, comandos reproduzíveis, sementes, amostras, ambiente, resultados legíveis por máquina, limitações, código e parecer F9 independente. Só registrar ACCEPTED_BY_F9 após a revisão. Se indisponível, deixar explícita a revisão pendente. Atualizar reserva e fila no mesmo ciclo. Em conflito, conferir a titularidade e reaplicar apenas as mudanças da EPI, sem force. Não consumir filas paralelas nem alterar produção, CI ou stable.

Preservar os casos antigos e acrescentar testes de regressão. Congelar critérios e tolerâncias antes da comparação. Separar dados de treino, seleção e teste. Relatar falhas e resultados negativos. A aprovação de um experimento reproduzível não constitui evidência de superioridade. Se faltar ganho, registrar o limite e o que impede recomendar o método. Não habilitar a bancada. Para novas medições físicas, manter uma página portátil com exportação de JSON único, sem editar os arquivos de origem da busca WG.

## Evidência da revisão

Chromium/SwiftShader, sem inferência de tempo em hardware físico. Os ensaios originais adaptive.html e meshfree.html passaram. O modo avançado da suíte 3 exportou os dois casos adaptativos e quatro sem malha. [Dados adicionais da auditoria](audit-reopening.json) são observações de referência, não valores obrigatórios para todos os dispositivos.

Para reproduzir, usar o servidor local do README na revisão auditada. Em cópia de teste do runComparison de adaptive.html, manter as 64 sondas e a semente 12345. Na malha uniforme 19 × 19, alterar generationsPerLevel de 8 para 24 em static_flow e 30 em double_integrator. Os custos médios foram 0,48281 e 1,82656, frente a 0,48906 e 1,49375 na adaptativa. Isso iguala gerações, mas ainda não iguala trabalho. Com static_flow uniforme 19 × 19, uma geração e maxSweeps=1, o retorno uniform_single_level omitiu a não convergência. A diferença máxima absoluta entre vetores retornado e do oráculo foi 0,83228. Separar a máscara dos erros de valor na regressão.

Em meshfree.html, repetir os seis casos principais de runCase com os parâmetros originais. Comparar finalTheta com a primeira coluna inicial de buildInitialTheta (exposta em cópia de teste) na mesma base. Para cada caso usar sampleStates(d, 2048, 456789, 0.80, targetRadius) e evaluateTestSetF64 com quatro subpassos RK4. A média de J entre chegadas aumentou em quatro casos, diminuiu em um e permaneceu igual em um. A média de J/(1+J), com falhas valendo 1, melhorou em cinco. Em undamped_6x3, as oito propostas foram rejeitadas e ambas as políticas chegaram em 2030/2048. Usar esta amostra já observada para regressão e reservar outra amostra inédita para a conclusão.

## EPI-11

- Validar dimensões, divisibilidade d/m quando exigida, capacidade dos vetores WGSL, parâmetros, limites de memória e tamanho inicial antes de alocar. Cobrir os limites m=8, H=96 para TS e entradas acima da capacidade. Corrigir estimativas incluindo sobreposição de buffers no refino, cópias temporárias e risco de overflow da redução.
- Propagar convergência, resíduo, varreduras e motivo de parada das avaliações inicial, dos pais, da elite e do retorno alternativo. Não apresentar truncamento como sucesso ou usá-lo para promover política. Distinguir varreduras fixas aproximadas de convergência demonstrada.
- Aceite com testes de orçamento insuficiente e limítrofe, maxSweeps=1, falhas de domínio, término normal, máscara e valores contra oráculo f64. Mostrar liberação de recursos em falha.

## EPI-12

- Comparar uniforme grossa, fina e adaptativa nos quatro cenários originais. Manter sondas, sementes e inicialização comparáveis. Separar comparação por gerações totais e comparação por trabalho equivalente, contabilizando nós × políticas × varreduras, auditorias e prolongamentos. Registrar tempo aquecido e pico lógico de memória.
- Medir chegadas, permanência, violações, custos J e harmônico, erro, defeito por nível, transferências e motivo de parada. Distinguir orçamento esgotado de tolerância atingida. Reproduzir os controles de 24 e 30 gerações. Aceite exige resultados pareados, inclusive quando a uniforme vence.

## EPI-13

- Preservar a transformação harmônica na avaliação. Estudar separadamente os critérios de aceitação em custo físico e transformado. A ordem pontual é preservada, a ordem das médias pode inverter. Incluir teste determinístico com custos [2,2] e [0,6], que têm médias físicas 2 e 3 e médias transformadas 2/3 e 3/7.
- Comparar titular, comutação antes da projeção, projeção direta, amortecida e política retida. Medir erro de projeção fora do treino e tratar explicitamente estados no alvo. Revisar escala de mutação por d em vez de 3m. Registrar critérios de viabilidade, empates, quase empates, rejeição e restauração da titular.
- Aceite exige caso de piora proposital com rejeição e preservação comprovada, caso de melhoria e histórico por geração dos dois custos e das falhas. Não selecionar pelo conjunto de teste.

## EPI-14

- Repetir a comparação de 2048 estados acima e adicionar teste independente com múltiplas sementes de treino e avaliação. Incluir controle nulo, titular sem evolução, titular evoluída e inicialização alternativa. Abranger 6D, 12D e 20D, ELM e TS-RBF, incluindo o caso sem amortecimento.
- Medir diferenças pareadas, dispersão, chegadas, custos entre sucessos comuns, falhas, violações, permanência, aceites e trajetórias em RK4 f64. Separar o efeito da inicialização do efeito da evolução. Não atribuir à evolução os ganhos de uma titular inalterada.
- Aceite exige conclusão explícita por cenário sobre ganho efetivo, ausência de ganho ou regressão. Se não houver ganho, investigar projeção, exploração e seleção, publicar ablações e manter a limitação na recomendação final.

## EPI-15

- Conferir o [artigo de referência](https://arxiv.org/abs/2403.16859), especialmente o Algoritmo 2. Reproduzir casos representativos 2D e 3D com dinâmica acoplada, documentando equações, condições iniciais, alvos, restrições, horizonte, discretização e escolha mono-objetivo. Identificar adaptações e lacunas. Não contar o terceiro estado de contagem regressiva como reprodução da dinâmica acoplada.
- Comparar trajetórias e custos com referências independentes. Verificar chegada e permanência com RK4 f64 quando aplicável. Reexecutar regressões anteriores, empacotar o coletor e conferir o JSON exportado.
- Entregar auditoria F9 independente, matriz de evidências por requisito, riscos e decisão sobre prontidão para integração. Atualizar a proposta INT-01 a INT-03 sem executar integração. Caso uma reprodução esteja bloqueada, explicitar o que falta e deixar esse aceite pendente.
