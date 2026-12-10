# ControlLab Web 2.0 — Documento Diretor de evolução

**Proposta v0.1 · para discussão.** Não substitui o CL-DIR-001 nem ativa pacotes. A branch `develop/2.0` começa na mesma base de preparação da 1.0; depois do lançamento, incorporar as correções aceitas da linha 1.x sem importar experimentos para a versão estável.

## Objetivo de produto

Usar o laboratório como vitrine verificável do grupo: um exemplo reproduzível por método selecionado, com explicação curta de quando usar, hipóteses e limites, referência bibliográfica, autores e versão do resultado. Priorizar uma primeira experiência que funcione em aula. Não condicionar o cálculo local a contas ou servidores científicos. Não publicar código, políticas, dados ou parâmetros de repositórios privados sem autorização explícita e compatibilidade de licença.

| Frente proposta | Entrega inicial | Critério para avançar |
| --- | --- | --- |
| M · Modularização | Executar por blocos pequenos a [fila pós-Fase 17](../audits/MAINTENANCE-QUEUE-POST-PHASE17.md). Preservar APIs, contratos RPC, arquivos e tolerâncias. | Comportamento e rotas de usuário preservados e F9 independente; nada de reescrita geral antes da 1.0. |
| A · Aceleração | [Prova de conceito Numba/Wasm](ControlLab_Web_2.0_Numba_Wasm.md), isolada, com fallback. | Ganho de ponta a ponta no navegador, sem regressão no carregamento padrão ou memória; relatório comparativo antes de escolher runtime. |
| O · Controle ótimo | [Piloto da transformação harmônica](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md). | Pipeline pequeno, reproduzível, com limites de recursos e plano de execução sem Numba. |
| V · Vitrine e fechamento | Galeria, trilha curta para aula, referências, compatibilidade e documentação. | Em sessão limpa, abrir exemplo, entender hipóteses, rodar, exportar e reabrir. Atualizar README, Wiki e manuais Markdown/PDF. |

## Sequência e governança

1. Registrar o candidato e publicar a 1.0 só após o aceite aplicável.
2. Na 2.0, refatorar primeiro fronteiras usadas pelo piloto: contratos/modelos, Worker e Workspace. Separar cada refatoração de mudanças de comportamento. F9 guarda oráculos e a paridade entre motor e UI.
3. Prototipar aceleração fora do caminho padrão. O piloto ótimo pode avançar com o motor de referência se couber no orçamento; não vincular a aba a um runtime experimental.
4. Definir a promoção da aba a partir de uso real e evidência. Manter `.ctrlab` 1.x legível e trabalhar com migração explícita caso surja novo tipo. Decidir depois se o piloto merece aba própria visível ou entrada experimental na Galeria.

A fila existente segue sem execução ou mudança de cota nesta preparação. A numeração, responsáveis e `allowed_paths` dos novos WorkPackages serão definidos quando as propostas forem aprovadas.
