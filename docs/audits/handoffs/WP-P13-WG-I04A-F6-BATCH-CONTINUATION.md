# Handoff F9 — WP-P13-WG-I04A-F6-BATCH-CONTINUATION

**Parecer:** accepted, exclusivamente continuação privada Python f64 da VI harmônica em lote, crítico inicial, alvo caixa, custo unitário, GN desligado. Base 2d6968eb30c64aa9e8a402161fbdb7bf0f045d79, candidato 84c66dc45eccd1e146487ca5fb8e69946b27e8d9, árvore 52aadeff3ec3726208da5b258ce6b2df0393983b. ADR-WG-P13, I04A, CL-DIR-001 Apêndice E. F9 independente da frente produtora F6.

## Identidade exata e gate

F9 conferiu os cinco arquivos da comparação remota com o pai, modo e hashes locais:
- control_lab/optimization/optimal_control/harmonic_batch.py SHA256 aaee11fa170dcb7c1ab1fac9354f7523e449ae4a608fc6ff7142928e4e7e1961, blob f9cfee805ff9219394e5399d5981721f83f1c961.
- control_lab/optimization/optimal_control/harmonic_vi.py SHA256 6124a149a414bb3a25094049484c46746804da142aaf316ba7f3e82a9a544dd4, blob 2d1a0451170ff81773a57cac50655450e9bdc398.
- control_lab/optimization/optimal_control/actor_loss_train.py SHA256 ad782b0498ef105534f0e264a62fbf3e6f35fb7fce8e1e645203544b07a16f22, blob 9a6157cbe0b321a9a4cb53641db421bc252c639a.
- control_lab/optimization/optimal_control/webgpu_batch_continuation.py SHA256 4e721fa384951addb970b50c8c9d2a901e95ae111a78dbacd3dc943beb6f6b40, blob a7057322a59a51ed85defaaaf554f639d8cf63b0.
- tests/unit/f6/test_webgpu_batch_continuation.py SHA256 c1164cd3b6ad1d79cf0eb24b632730572feb7242515441ab5436e39cb4247af9, blob 5db0786677de82234e515e0b2a22dedf6ec3ac4c.

Gate literal executado independentemente com a versão Ruff 0.11.13 fixada: project_governance.py 369 aceitos/33 corretivos/400 WPs; check_python_format.py PASS, 1982 blocos históricos em 141 arquivos e 392 arquivos estritos. pytest 53/53 (14 dedicados +39 regressões de actor_loss_vi, harmonic_batch, I03); sem skips ou erros. F6 também informou 14 dedicados +47 regressões. Avisos de depreciação de teste NumPy 2.5 relativos à tentativa deliberada de alterar shape não são falhas. V1 não aceito: embora dados readonly, descritor ndarray shape mutável permitia modificar objeto memoizado. V2 mantém bytes/dtype/shape canônicos e retorna novo cabeçalho ndarray readonly por leitura. Não trocou a operação científica.

## Evidência independente

Antes da candidata, F9 congelou as implementações do pai harmonic_batch.py (SHA256 7b4fcc4452961b2592e2f2684322362b9b33f23c3699ef74e73bb551da98d301), harmonic_vi.py (ae52e7d6052e61e3b793fd9ca8b8075d3f1c576739cbe78e3e7914dd42b11a65) e actor_loss_train.py. Usou referência original, não o helper refatorado, para os seguintes confrontos CPython:

- 12 confrontos de busca em dinâmica acoplada 6/2, 12/3 e 20/4, 8 origens, largura 3 (último bloco menor), nominal com componente no extremo inferior, origem terminal misturada, origem fora do domínio, exceção injetada em uma linha do slot, replay com e sem acesso em ordem inversa. Igualdade byte a byte de valores, ações, derivadas, admissibilidade, hash, contagem/limite, formas e sequência de todos os argumentos dos slots originais e chamadas escalares fallback. Contagens candidato/slots/fallback escalar com exceção: 38/18/23, 57/24/39, 79/33/52. Sem exceção: 38/18/20, 57/24/30, 79/33/40. Não há repack da referência.
- Seis confrontos reais com regressão e Adam (três dimensões, limite de três épocas ou tolerância antecipada): parâmetros, histórico, arrays, hash, argumentos da regressão, momentos m/v, passo t e estado RNG idênticos. Parada por tolerância: 4 chamadas ao professor (treino/validação em duas épocas), 1 regressão, 3 atualizações Adam; por limite: 7 chamadas (inclui treino final recalculado), 3 regressões, 9 atualizações Adam. Mesma ordem e decisão.
- Três execuções do caminho real de treinamento inicial do crítico, harmônica VI de caixa em anel acoplado 6/2, 12/4, 20/8, custo unitário, 128 pontos, 16 validação, 2 épocas, seed 63, batch 32, redes [3]. Comparação com função produtiva anterior congelada e professor anterior, igualdade do DTO integral exceto training_seconds, incluindo pesos/vieses, histórico, contagens e progresso. Avaliações 3010, 4806, 8089; dois eventos de progresso cada. Não são ensaios de qualidade de política ou de velocidade.
- Oráculo analítico: empate exato dos nominais/extremos com gradientes distintos preservou o primeiro; descida de passo 0.25 melhora incumbente e inverte gradiente, mas candidatos 0.5/1 seguem base/direção inicialmente congeladas. Resultado calculado independente u=[1,0.25], score=0.1, dx=1, confirmado exatamente.
- Intercâmbio de slot/grupo entre sessões e respostas obsoletas recusados sem avaliações novas; descarte fecha grupo; cancelamento antes/depois de replay das duas barreiras fecha grupo sem novo slot. Alterar estados, caixa, nominal e parâmetros do caller após prepare não mudou traço/resultado. Arrays próprios bytes-backed não permitem setflags(write=True). Em 24 slots de 12D3 alterou-se shape/dtype/strides dos arrays de índices, estados, comandos e cada array dos Scores retornados; novas leituras recuperaram integralmente forma/tipo/bytes originais; replay não repetiu avaliação e sequência original e resultado permaneceram exatos. O grupo é capacidade privada in-process, não autenticação de RPC.

## Fronteira, impactos e limitações

A continuação somente aceita o BatchObjective Python de custo unitário sem GN. A entrada real de treinamento exige crítico inicial, caixa sem LQR terminal, sem kernels Rust, ator ou crítico reaproveitado. Slots originais deduplicados, identidade do grupo, snapshot do crítico, block_start, ordinal e estágio. Barreira dos candidatos iniciais e dos candidatos de descida por bloco. Todas as avaliações são por BatchObjective.evaluate integral em ordem original, inclusive fallback escalar do slot todo, sem mudar o caso de origem terminal/limites/gradientes finitos. A referência síncrona reutiliza dedup e aplicação de slot extraídos sem trocar fórmula ou desempate; teacher e regressão compartilham a máquina de épocas. Cancelamento/erro fechado descarta estado de treino privado (otimizador pertence à sessão), sem retorno de pesos/histórico parcial. Geração cruzada rejeitada por identidade; a futura fronteira F1 deve validar descritores externos e F7 deve cuidar das cópias, recursos e await no Worker. Não há execução Rust ou GPU, slots dispensados, comparação física, alegação de aceleração, integração no Worker produtivo, mudança de DTO público, opção de interface ou mudança do Automático. A prova de kernel intensivo e trabalho efetivamente evitado I04B, sessão I04C, Worker I04D e gate I04E continuam obrigatórios antes de I05. CI geral da aplicação não inferido deste gate CPython.

## Checklist (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | F6/F9 | Continuação privada critic-only sem expor contrato RPC. | CONFORME |
| 2 | Status/diagnóstico/proveniência | F6/F9 | Snapshot, estágio, identidade, ordinal, contagens e rejeições tipadas; nenhuma GPU creditada. | CONFORME |
| 3 | Testes prévios à otimização | F6/F9 | 14 dedicados e 39 históricos, 53/53, mais testemunhos independentes. | CONFORME |
| 4 | Confronto independente | F6/F9 | Referência do pai congelada, traços e pesos exatos, oráculo empate/descida, Adam/RNG e treinamento real. | CONFORME |
| 5 | Ownership | F6/F9 | Cinco arquivos da frente F6, comparação e hashes exatos; EPI/MAX preservados. | CONFORME |
| 6 | CPython/Pyodide | F6/F9 | CPython validado; Worker e Pyodide produtivo obrigatórios no I04D/E, não alegados aqui. | CONFORME |
| 7 | Schema/migração | F6/F9 | Nenhuma alteração de DTO público, persistência, migração ou rota. | CONFORME |
| 8 | Artefatos | F6/F9 | Candidato e árvore auditados, blobs, gate literal e confrontos identificados. | CONFORME |
| 9 | Experimental | F6/F9 | Somente fronteira cooperativa privada Python, nenhuma promoção ou medição de desempenho. | CONFORME |
| 10 | Limitações | F6/F9 | Todos os slots são refeitos, sem prova de kernel intensivo; I04B–E bloqueiam UI I05. | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Revisor independente: F9, distinto da frente produtora F6.
Commit SHA auditado: 84c66dc45eccd1e146487ca5fb8e69946b27e8d9.
Data (UTC): 2026-12-24.

**Decisão:** aceitar exclusivamente a continuação privada de referência Python f64. Não liberar seleção WebGPU, não qualificar execução de GPU, Rust, hardware, desempenho ou Automático. Atualização do estado e orçamento cabe ao Maestro.
