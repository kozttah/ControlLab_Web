# Parecer independente F9 · WP-P13-PERF-06-F7-TRACE

Base publicada `b2e36d5e4d01e1b9c5c9c779d3c924de2ae536b9`; candidato `6a2a8cef32af1c60d76afffb46fe5f68353b78f5`; patch SHA256 `af03768ca5febdecbe65c3a3fa275581efd43e2628d6c0fd0ec487efd94497f4`. A F9 reproduziu o build sob /preview/, verificou 48 ativos do manifesto independente `db2166d20061486793ca30d98f5ca29b8cd41d701d5c1bd03077ed34d03564ce`, e aplicou a cadeia exata de aceite: typecheck, despacho 3/3, F7 137/137 e trace 2/2, sem skips. Diferença de hash com o manifesto do produtor: comentários de caminho do esbuild devido ao diretório de chamada e o carimbo correspondente no service worker; bundles app/Worker iguais após normalizar exclusivamente esses comentários, e Wasm idêntico.

## Contraprovas e paridade

No Chromium 158 independente, via interface real e Worker Pyodide real, com arquivos de rede e respostas RPC observados sem substituição: caso 6D, 128 pontos, validação de fixture, 2 VI, refinamento D2 e horizonte 2, com e sem GN. Comparação Python/híbrido com sementes, planta, custo, pontos e parâmetros idênticos produziu pesos do crítico e do ator exatamente iguais e os mesmos pares (motivo, permanência) nos diagnósticos. Python funcionou mesmo com servidor configurado para negar o artefato; Automático conservador não solicitou Wasm nem executou contadores Rust. O cálculo forçado sem o arquivo retornou HTTP 404 real na rota do módulo e `UNSUPPORTED_MODEL / wasm_unavailable` sem publicar novo crítico. Em outra sessão, F9 cancelou após observar progresso de VI vindo do Worker, sem disponibilizar ator para o treino interrompido, e repetiu o cálculo na mesma aba com chamadas GN Rust positivas. O harness deu até 45 s para o Worker se recuperar, sem mudar o timeout do produto.

A versão anterior contou parte do pós-treino de professor como ator. O candidato corrigido reconcilia contagens nos estágios, inclusive o probe de validação após treino: 5 buscas no crítico, 2 no professor (cada estágio com os mesmos números no contador científico e de bridge), 8 forwards da MLP, 8 VJPs da rede e 2 adjuntos de trajetória no ator. GN off não produz suas chamadas; GN on registra 5 no crítico e 2 no professor, concordantes com a contabilidade da operação. Totais batem com a soma das etapas e não se atribuem chamadas de trajetória ao professor. O tempo do bridge exclui travessias aninhadas já medidas e não equivale ao tempo total do estágio.

Oráculo independente de bytes em Wasm verdadeiro: com d=6,m=1 e dois subpassos, 696 bytes em avanço retido, 652 no VJP retido. A referência conta valores f64 e máscaras i32 cruzando a fronteira ABI; exclui preenchimento local de NaN para custo não retornado, além de configuração e alocações internas. Os contadores de início, retorno escalar ou disponibilidade não foram confundidos com execução Rust. Validação aqui é funcional e de telemetria, não de ganho, qualificação automática ou cobertura Firefox/dispositivo.

## Checklist do Apêndice E

| Item | Área | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | Contrato de ponte | Adaptador interno e DTOs mantidos; ABI opcional conectada no Worker real. | CONFORME |
| 2 | Diagnósticos | Origem e fallback | Contagens positivas e reconciliadas por etapa, classificação híbrida, Python conservador e erro explícito sem Wasm. | CONFORME |
| 3 | Referências | Dados | Contabilidade de bytes calculada independentemente por tamanho ABI e verificada em execução real. | CONFORME |
| 4 | Independência | F9 | Build e servidor próprios; prova negativa responde 404 na rota do artefato, não altera o resultado de RPC. | CONFORME |
| 5 | Ownership | F7 | Apenas Worker, teste da frente e documentação de handoff; contratos e tolerâncias intactos. | CONFORME |
| 6 | Ambiente | Chromium Pyodide | Interface de produção em /preview/ e 48 hashes; sem alegação de cobertura nova do Firefox. | CONFORME |
| 7 | Compatibilidade | Schema | Nenhuma mudança de formulário/versão; medidas adicionais usam mapa de contadores existente. | CONFORME |
| 8 | Evidências | Cadeia exata | Typecheck e 3+137+2, paridade de fumaça, negativos de carregamento e rastreabilidade de cópias. | CONFORME |
| 9 | Maturidade | Prévia | Python padrão/Auto conservador não promovidos; não é certificado de velocidade. | CONFORME |
| 10 | Limites | Próximo gate | Medições pareadas e decisão por perfil competem a WP07; teste Chromium não equivale a hardware de usuário. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9, sem autoria do patch.
- Commit SHA auditado: `017fde4909788eaee56ea7cc46779a58758812cd` (árvore `6a2a8cef32af1c60d76afffb46fe5f68353b78f5`).
- Data (UTC): 2026-12-20.
- Veredito F9: accepted exclusivamente no escopo WP-P13-PERF-06-F7-TRACE.
