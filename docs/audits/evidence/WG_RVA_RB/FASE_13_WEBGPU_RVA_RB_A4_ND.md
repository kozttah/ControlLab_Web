# Fase 13 — RVB06 A4: auditoria independente (ND)

**Parecer F9:** `ND` para o gate integral de `WP-P13-WG-RVB06-F9-RB-SHORT` (permanece `PENDING`). O diagnóstico interno registra `changes_requested`, pois a exceção veio da verificação numérica/estrutural do host; não há aceite parcial do pacote. Uma única execução autorizada, sem repetição. O resultado anterior da isolação local permanece apenas diagnóstico; A1–A3 e aceites históricos preservados.

## Identidade e cadeia de custódia

- Run GitHub Actions `52382616924`, tentativa 1, job `software` `162026755988`, falha no passo 5 (`literal-browser`, código 1), upload de artefato concluído. O log do passo confirma checkout e ambiente exatos. O checker independente literal posterior não foi alcançado no CI.
- Candidato `2cd883066ff36c8b6addf8dcb587c341d6737f12`, árvore `54eb63ccf8b03934ad3c671396c2a6070e3f53ea`, manifesto SHA256 `b1056ccac74ed1d5f1a25d1256c259eec25f80f8d0dc3fdf5ea4aab59cadff2f`.
- Artefato `18087222152`, ZIP 7708 bytes, SHA256 `73ff117709bba33146387d39b1474f31bf6c65e5e771c5bd764d393843a3a936` (obtido, recalculado e igual ao metadado GitHub). Contém exclusivamente `receipt.json` (22367 bytes, SHA256 `987c096059c3ec7066837b195696ad0491b75e263eb7b5991623c7e87ef97f6f`) e `status.json` (59 bytes).
- Checkout F9 detached limpo do candidato e `source_gate.verify(environment=True)` passaram novamente: 273 pins, manifesto anterior 252 caminhos, 18 reversões históricas, A1=8, A2=10, A3=11. `check_receipt.validate(receipt, verified_source)` retornou `ND` no ambiente local. Também foram executados separadamente `check_compile_preflight`, `check_canaries` e `check_lane` para cada resultado parcial; todos passaram. Nenhum novo treinamento foi executado.

## Evidência efetivamente observada

- Preflight: os 18 módulos de shader registrados, zero erros, 38 eventos, sem pipelines/dispatches/buffers/submits/maps, limpeza confirmada.
- Três canários nativos passaram: `zero` B, `nonunit_b`, `nonunit_rb`. Erros FD respectivos 0, 1.5160732044772196e-11 e 2.3478524679987345e-11. A confirmação do canário não implica robustez de todos os minibatches.
- **1 de 8 perfis positivos completos**: `0-B-lean`. Crítico com os contadores fixados de 960 minibatches, 40 checkpoints, 41 cópias de congelamento, 286 chunks, 4126 dispatches. Ator executou duas épocas, 24 atualizações por época, zero skips, relógios 24/48. 386 dispatches, 2 cópias/maps/submits, 16544 bytes de download, 17032 bytes de upload do ator, transferência resident teacher 1, uploads teacher 0, um dispositivo destruído, fonte e sessão encerradas. Perda B 0.06384514272212982 → 0.04948311299085617; R exatamente 0; desvio FP64 diagnóstico de replay 1.9258404981847832e-7 e 2.670660954606774e-7. O modo lean não fornece auditoria de gradientes por minibatch nem comprova paridade lean/audit.
- **0 de 3 perfis negativos completos**. A execução parou em `0-B-audit`, primeira época do ator. O artefato não permite afirmar quantos minibatches desse segundo perfil foram aceitos, se houve commit ou se houve limpeza, nem quantificar desvios numéricos nele.

Falha sanitizada exata:

```json
{"disposition":"changes_requested","host_persist":{"epoch":1,"kind":"actor","label":"other"},"label":"worker_result","numeric":"other","stage":"transport"}
```

A falha é distinta da inicialização observada na isolação anterior. A4 completou a primeira lane real e atingiu a persistência da primeira época auditada. O campo `numeric` só é preenchido no `except r2.GateError` do `RBStore._persist_checked`; portanto há evidência de que uma asserção do auditor numérico/estrutural falhou, e não de `ReferenceND`, timeout de inicialização ou compilação. `stage=transport` é o rótulo externo do binding, não prova falha de transferência de GPU nem identifica qual asserção foi violada. O `validate` final converte toda execução incompleta em `ND`, enquanto o parecer interno corretamente registra `changes_requested` ao observar `numeric` sem `eligibility`.

## Diagnóstico offline e recomendação

A lista fechada de 287 rótulos `COMPOSE_CHECKS` do A4 não cobre todas as etiquetas efetivamente alcançáveis pelo auditor. `r2.close` em `tests/performance/webgpu_rva_actor/numeric.py` constrói `label + "_shape"`, `label + "_finite"` e `label + "_tolerance"`; `r2.array` e `r2.words` também acrescentam sufixos. `rb_numeric.py` constrói etiquetas para as referências `raw64`, `represented64`, `ordered32`, termos R/B, normas, métricas de época, condições de ramo e comparações com implementação stock. A sanitização substitui rótulos não enumerados por `other`: reproduzido offline com `raw64_q_tolerance`, `raw64_g_tolerance` e `stock_B_loss_TOL64`. Também foram observadas omissões de rótulos literais. Os exemplos demonstram uma lacuna diagnóstica, não que qualquer um deles seja a causa exata deste run.

Recomendação prospectiva, sem mudar algoritmo nem critérios: usar vocabulário fechado completo das chamadas `need`, `eligible`, `close`, `array` e `words` da cadeia numérica auditada, expandindo apenas combinações finitas estáticas de nomes e sufixos válidos. Compartilhar a enumeração entre host, Worker e checker; acrescentar testes offline de cobertura e injeção de cada categoria de exceção, com rejeição de entradas arbitrárias ou dados externos. O relatório de erro pode manter apenas a etiqueta fixa e a etapa/época; nenhuma matriz, gradiente, dado pessoal ou mensagem livre deve sair do diagnóstico privado. Depois desse ajuste, uma reprodução isolada da única lane problemática, se autorizada, poderá indicar a asserção exata. Não há base no A4 para corrigir a matemática, alterar tolerâncias, redefinir o roster, promover Auto ou retomar imediatamente todo o gate.

## Limites

O run usa navegador e WebGPU software no Worker dedicado, não GPU físico. Não constitui benchmark de desempenho, aprovação de R+B no treinamento integrado, qualificação de produção, paridade geral, nem aceite de treinamento R80 completo. Não há dados de celular neste documento. Não foram alterados `PROJECT_STATE`, stable, EPI/MEPI, GPI ou critérios anteriores. A correção de inicialização permanece sustentada pela evidência local e pela lane lean concluída no CI; o novo bloqueio precisa de diagnóstico independente.
