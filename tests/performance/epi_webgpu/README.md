# EPI mono-objetivo em WebGPU

Estudo independente iniciado em 22/12/2026 a partir de 5074f0caa45572e1e501f9745cee93f17014bc26. A fila local em [study.json](study.json) é a referência de progresso. Não habilita produção.

| Frente paralela | Responsabilidade | Registro |
| --- | --- | --- |
| Fuzzy | Rust/WASM, SIMD, GN, worker, roteamento | PROJECT_STATE.json e MAX |
| WebGPU de busca | RK4, crítico, VI/GPI e comparações | tests/performance/webgpu/study.json |
| EPI | População e comutação de políticas em FP32 | tests/performance/epi_webgpu/study.json |

Não há dependência de execução entre as filas. Aqui se escreve exclusivamente em tests/performance/epi_webgpu/. Os demais caminhos, inclusive o documento de coordenação após o anúncio inicial, são somente leitura. Não adicionar dependência dinâmica dos outros pilotos. Para compartilhar interfaces, documentar proposta local com SHA e impacto, aguardar coordenação antes de integrar. Sem alteração de produção, CI, stable ou fila global.

## Prompt para outro agente

> No repositório kozttah/ControlLab_Web, atue exclusivamente no estudo EXT-EPI-WEBGPU. Consulte AGENTS.md, CL-DIR-001, docs/architecture/WEBGPU_CONTROLE_OTIMO.md, tests/performance/epi_webgpu/README.md e a fila study.json desse mesmo diretório na main atual. Trabalhe em checkout isolado. Siga a fila local, sem consumir pacotes de PROJECT_STATE ou WG. Escreva somente em tests/performance/epi_webgpu/. Confira titular e dependências. Assuma apenas se livre ou com transferência explícita do titular. Reserve o pacote na main antes de implementar, registrando agente, data e SHA base em study.json. Em conflito releia a fila. Execute o primeiro pacote elegível, valide os critérios, peça revisão F9 independente e publique evidência, limites e próximo passo na fila local. Faça commit e push na main com atualização condicional, sem force. Se a ponta avançar, reaplique apenas seu delta, confira titular, repita testes e preserve as outras frentes. Se interrompido, registre o ponto de retomada, pendências e libere a reserva. Não integrar na bancada.

Um titular por vez. Se a sessão cair com reserva ativa, o coordenador pode transferi-la explicitamente após parar a sessão anterior. Não inferir abandono pelo tempo. Usar o histórico do diretório para localizar o último commit. Nenhum agente depende deste chat.

## EPI-01 · Especificação e teste do seletor

Adaptar o algoritmo 2 de [Campos et al.](https://arxiv.org/abs/2403.16859) para minimização escalar. Cada indivíduo é uma política tabulada. Inicialmente usar malha uniforme, controle limitado e custo de etapa não negativo. Avaliar separadamente cada política fixa até tolerância ou limite de varreduras. Com custo integrado g e valor harmônico interpolado v do sucessor, aplicar (v + g(1−v))/(1 + g(1−v)). Alvo absorvente vale zero. Distinguir inviabilidade de saturação em um. Monitorar resíduo, saturação e falta de convergência. Não tratar uma avaliação truncada como exata.

Em cada nó i escolher o menor valor válido entre as políticas, copiar a ação inteira da vencedora e reavaliar a política composta. Em empate FP32 prevalece a anterior na coluna zero, senão o menor índice válido. Nenhum candidato gera índice −1, nunca indexar a ação nesse caso. Valores de entrada finitos, sentinela negativa para inválidos. Registrar quase empates e erros de fronteira. Não presumir melhoria monotônica com interpolação e precisão finita. Conservar a elite anterior separada até validar a nova.

Para seleção global minimizar a média dos valores harmônicos nos mesmos nós, penalizando falhas com 1 e registrando fração viável. Preservar elite, usar torneio escalar, cruzamento por comutação ou combinação convexa para conjunto convexo, mutação gaussiana limitada e exploração por políticas constantes avaliadas. Sem NSGA-II. Manter população e valores na GPU entre gerações. JS apenas para orquestração, testes e coleta. Não criar outro solver. Referências analíticas ou f64 são permitidas em testes. Para extensão multiobjetivo separar dinâmica compartilhável de custos e valores por objetivo. Medir memória e custo antes de estimar o ganho.

### Reprodução

Na raiz executar `python3 -m http.server 8080 --bind 127.0.0.1 --directory tests/performance/epi_webgpu` e abrir http://127.0.0.1:8080/switching.html em navegador com WebGPU. Exigir PASS 9/9 e índices 1,0,2,0,1,−1,0,0,2. Os três primeiros mínimos estão em colunas distintas. Seguem empate com titular, empate sem titular, nenhuma política, arredondamento de 0,50000001 para 0,5, saturação e predecessor de 1. Falha ou indisponibilidade não contam como aprovação.

Resultado local em Chromium/SwiftShader, PASS 9/9. Teste funcional de índices com três indivíduos e valores prescritos. Não avalia ações, dinâmica, convergência, desempenho físico ou gerações. A validação de cada pacote futuro deve registrar comando reproduzível, semente, ambiente, SHA, resultado e parecer independente.
