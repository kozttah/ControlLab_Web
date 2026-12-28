# RVB06 — Registro do Maestro, tentativa A3 (ND)

**Parecer F9: ND; WP-P13-WG-RVB06-F9-RB-SHORT permanece PENDING.** Esta síntese preserva o parecer comunicado pela F9 e a revisão estática F7. O arquivo integral do parecer independente não pôde ser recuperado após a reinicialização do ambiente de trabalho; não se apresenta esta síntese como cópia byte a byte daquele documento.

## Identidade e resultado

- Candidato `cb211c5f64a1a9ffdbd9efd731eee11f64f8ec3f`, árvore `ec2d2cabbda4b3c54eef95486b7cb0eb257b0cf7`, manifesto SHA256 `467c7b095ecee1032f26980f1febfb5c6aea0bfd33952e95113d975c0118a9a9`, 273 caminhos. F9 verificou checkout remoto destacado limpo, 11 blobs exatos e reversões históricas (18, A1 8, A2 10).
- Única execução autorizada: [run 52344749076](https://github.com/kozttah/ControlLab_Web/actions/runs/52344749076), tentativa 1, job 161896860742; falhou no gate literal, artefato enviado. Artefato 18071056932, ZIP 5245 B, SHA256 `30455706b1741e0b9cdfe9d61ed5150a65cb20b2b81abd0e7d82fb6779fd30d4`, metadados remotos reconferidos.
- F9 executou o checker congelado, resultado ND (exit 1), e verificou separadamente `check_compile_preflight` e `check_canaries`, ambos aprovados.
- Pré-compilação real no Chromium151: 18/18 módulos, 38 eventos, sem execução numérica ou alocação de buffers. A correção da sintaxe WGSL de A2 foi efetiva.
- Canários nativos: 3/3; 12 linhas, 33 despachos reais, 6 maps/copies/submits, 54 buffers criados e encerrados, 21 writes, 22.440 B upload, 69.672 B download. Caso zero preservou exatamente p/m/v e relógio 3; casos B e RB não unitários relógio 4. Máximos de discrepância raw64 reportados F9: q 1,287e−7; du 2,831e−8; gradiente combinado 4,561e−8; gB 4,135e−9; gR 3,867e−8; pós-atualização 2,452e−8; y 5,644e−8; diferenças finitas 2,348e−11.
- Primeiro perfil integrado 0-B-lean: `stage=compose, check=rb_success_state, reason=gate_failure, label=worker_result`. As verificações precedentes de crítico/fonte chegaram a 41 observações, 40 atualizações e 960 relógios, com contadores e limpeza conferidos pela F9. Nenhum dos oito perfis de ator ou minibatch positivo foi certificado. A ausência de recibo de ator não permite afirmar se o treino propriamente dito começou ou terminou.

## Diagnóstico e decisão

A causa da falha de integração permanece indeterminada. O teste `rb_success_state` agrega sete condições e oculta a razão original do resultado. A inspeção estática F7 não demonstrou divergência causal entre bindings, alocações e ordem de pipelines/dispatches da produção e do observador F9; descritor, reserva, progress_layout e witnessSize conferem com os contratos. Não se atribui a falha à matemática das perdas.

Proposta prospectiva (não executada): primeiro diagnóstico isolado e curto de composição, sem repetir o roster completo. Preservar status, razão enumerada, estado/commit do ator, épocas, contagens de handoff e callback, e etiqueta de callback; se necessário, marcar etapas fechadas na composição (lease, admissão, reserva, preseal, begin, descritor, hashes, transfer, init, ordenação, treino, commit, status, callback, postseal, finish, cleanup). Nenhuma mensagem arbitrária ou dado cru. Preservar integralmente a matemática, tolerâncias, rosters, fixtures e critérios científicos para futura qualificação. A3 é ND definitivo; nenhum retry automático nem aceite.

Registro restrito à evidência de CI/software e código público, sem resultado de dispositivo pessoal, sem benchmark físico, sem alegação de qualidade R80, desempenho, promoção do Automático ou alteração da stable.
