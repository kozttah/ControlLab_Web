# WP-MNT17-12-F9-GOV · Cota e compactação da governança

**Decisão: `accepted`**, no escopo da governança local da Fase 1 da 2.0.  
**Base auditada (UTC 2026-12-11):** `1f230846e6ec6709d23449a2ede380b6b2c33aab`.  
**Revisor:** F9 independente de frentes produtoras. Não é aceite científico, de fase ou de deploy.

## Cadência não é esforço nem qualidade

Replay retrospectivo dos dias UTC com contagem gravada em `budget_policy.history` na base auditada, incluindo o dia corrente parcial. Não inferimos atividade nos dias sem registro. Em ambos os cenários vale o mesmo fluxo: só um pacote concluído e aceito pela F9 entra na contagem, e uma falha, revisão incompleta ou execução sem aceite não vira entrega. Os registros não separam CPU, tempo de revisão, custo, tamanho do diff, tentativas, exceções autorizadas, regressões, nem indicam se a contagem foi produzida com o governor ligado. Portanto, os números abaixo mostram apenas efeitos aritméticos sobre as contagens, não a produtividade que se teria observado sob outra política.

| Cenário | Dias registrados | Aceites registrados | Dias no teto ou acima | Aceites até os tetos por dia |
|---|---:|---:|---:|---:|
| Cruise atual, até 1 por dia normal | 22 | 129 | 22 | 22 |
| Piloto, até 3 por dia normal | 22 | 129 | 15 | 53 |
| Burn de domingo atual, até 10 | 3 | 23 | 1 | 20 |

As colunas são reproduzíveis agrupando cada data por dia da semana ISO da data UTC e calculando `sum(done >= cap)` e `sum(min(done, cap))`. O chamado “Turbo” nesta avaliação é o `BURN_MODE` já existente, não um terceiro modo. O Burn não foi alterado no cenário piloto.

**Recomendação:** manter a política vigente (1 em Cruise, 10 aos domingos); se o coordenador autorizar separadamente, pilotar até 3 aceites por dia normal por duas semanas, registrando por pacote: esforço de implementação/revisão em minutos, comandos e resultados obrigatórios, tentativas, problemas reabertos e regressões pós-aceite. Registrar tempo/esforço separadamente das contagens, nunca usar a cota como meta. Comparar as duas semanas com uma janela de referência instrumentada com as mesmas métricas. Suspender o piloto se surgir regressão atribuível à execução, teste obrigatório omitido ou fila de validação acumulada além de um dia normal; voltar a 1 até revisão. A autorização pontual para a sequência corrente não autoriza este piloto nem grava alteração permanente no governor.

## Arquivo de WorkPackages

O [ledger de pacotes concluídos](../history/work-packages-through-phase17.json) guarda 183 registros completos de 40 grupos históricos encerrados. `PROJECT_STATE.json` mantém na ordem original as referências compactas com ID, fase, situação e dependências, permitindo a seleção sem leitura adicional. Os quatro aceites legados sem fase explícita e os 28 pacotes da 2.0 permanecem integrais. O validador verifica o SHA-256 e lê o registro completo para aplicar as mesmas verificações de evidência, achados, dependências e gates. Na transição, exige cópia integral do registro prévio, e não aceita substituir ou remover referências já publicadas. Para uma futura fase com fechamento aprovado, `scripts/archive_completed_work_packages.py --name NOME.json --phase FASE [--phase FASE2…]` gera um novo fragmento; não reescreva os anteriores.

Antes/depois do estado rastreado: 423.067 → 98.304 bytes (cerca de 77% menos no arquivo ativo); o repositório mantém o detalhe no novo fragmento, não perde dados para obter a redução. São 215 IDs, 188 aceitos e 24 corretivos antes e depois, preservando a ordem. O histórico de avaliações, os hashes, o parecer da Auditoria 2 e a política orçamentária não mudaram. Não houve exclusão de refs, reabertura de fases nem mudança na `stable`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. Escopo | Arquivo de estado e controles de governança em caminhos do pacote; nenhuma frente científica ou regra permanente de cota alterada. |
| 2. Requisito | Replay de Cruise, piloto e Burn acima, com recomendação e medição separada de esforço e regressões. |
| 3. Contratos | IDs, estado de aceite e dependências preservados na fila; o ledger restaura evidências completas. |
| 4. Oráculo independente | Comparação exata de cada registro com a base e contagem por dia UTC a partir do histórico, sem extrapolar custo. |
| 5. Testes positivos | Comando de aceite: `python scripts/project_governance.py && python -m pytest tests/integration/test_audit2_governance.py -q`, 18 testes. |
| 6. Testes negativos | Alteração de hash, alteração de stub, remoção de ref, fase aberta e modificação de registro no primeiro arquivamento são rejeitadas. |
| 7. Numérico | N/A: refatoração de governança, sem parâmetros, fixtures ou algoritmos científicos. |
| 8. Desempenho | Redução medida do arquivo ativo; não é benchmark de CI, navegador ou solver. |
| 9. Limitações | Sem aprovação de piloto, sem inferência em dias ausentes e sem mudança de política; aprovações e contagem real permanecem independentes. |
| 10. Rastreabilidade | Novo ledger indexado por SHA-256; arquivo de avaliações e parecer originais preservados; nenhuma branch removida. |

## 5. Registro de aceite

- Revisor independente: F9 (validação de integração).
- Commit SHA auditado: `cbbb5f63c36485b06f9910b64c7b481ae2a7267d` (candidato) e `f2584cb060ca894f18519d1d1af43408792a5060` (integração).
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Reverificado no checkout integrado: 22 testes de governança, baseline e oráculos passaram; a guarda reconheceu 32 capturas e a checagem de formatação passou. Escopo do aceite: governança local e preservação de histórico. O CI A–G permanece obrigatório para deploy.
