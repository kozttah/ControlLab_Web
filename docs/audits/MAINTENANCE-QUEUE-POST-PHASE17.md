# Fila de manutenção pós-Fase 17

**Registro de abertura · 08/12/2026 · produto em beta**

Esta fila continua a [primeira rodada de manutenção](./MAINTENANCE-POST-PHASE17.md). O registro executável é [PROJECT_STATE.json](../../PROJECT_STATE.json). Os 13 pacotes foram abertos como `PENDING`, sem execução, aceite, alteração de cota ou nova etapa de release. A [proposta de release inicial](../architecture/ControlLab_Web_Release_Inicial_Diretor_Proposta.md) é separada e não gera pacotes automaticamente.

## Triagem da auditoria

| Achado | O que já está na main | O que entra nesta fila |
| --- | --- | --- |
| A · Arquivos monolíticos | Uma primeira extração em `rpc.py` e `workspace_dock.ts` | Modularização por responsabilidade e fronteira de ownership; solver por último. |
| B1–B4 · Verificações estáticas e Node | mypy entre módulos; Ruff com baseline de blocos legados; guarda de HTML por AST; CVXPY obrigatório no CI | Reduzir a dívida aos poucos, priorizar inserções de HTML com dados externos e validar se um lint complementar traz cobertura adicional. |
| B5 · Capturas amplas | Corrigidos os casos de ganho de inovação e auditoria SDP identificados na primeira rodada | Classificar as restantes; corrigir retornos silenciosos nas frentes produtoras, mediante evidência. |
| C · Docs pós-Fase 17 | README e índice já refletem a Fase 17 e suas evidências | Não reabrir; sincronizar documentação afetada no fechamento. |
| D · Histórico, cota e legado | Histórico arquivado e protegido por hash; seis branches autorizadas removidas; instrução atual de instalação no README | Avaliar cota sem alterá-la. Preservar SHA e branches divergentes, URL antiga do PDF e política atual de legado; não remover arquivos por tamanho aparente. |

## Ordem e evidências

| Pacote | Entrega | Depende de |
| --- | --- | --- |
| `WP-MNT17-01-F9-QUALITY` | Consolidar barreiras de tipagem, formatação e lint web | `WP-PH17-09-F9-GATE` |
| `WP-MNT17-02-F8-DOM` | Reduzir HTML dinâmico nas telas do navegador | `WP-MNT17-01-F9-QUALITY` |
| `WP-MNT17-03-F9-ERRORS` | Auditar capturas amplas e retornos silenciosos no Python | `WP-PH17-09-F9-GATE` |
| `WP-MNT17-04-F1-RPC-MODELS` | Modularizar dispatcher e modelos canônicos por família | `WP-PH17-09-F9-GATE` |
| `WP-MNT17-05-F1-PVM` | Separar conversão, inspeção e empacotamento de PVM | `WP-MNT17-04-F1-RPC-MODELS` |
| `WP-MNT17-06-F5-OBSERVER` | Separar responsabilidades em observadores TS | `WP-MNT17-03-F9-ERRORS` |
| `WP-MNT17-07-F7-PROTOCOL` | Separar tipos e validadores do protocolo do Worker | `WP-MNT17-04-F1-RPC-MODELS` |
| `WP-MNT17-08-F8-VIEWS` | Separar preparação e apresentação nas bancadas LMI, TS e estados | `WP-MNT17-02-F8-DOM`, `WP-MNT17-07-F7-PROTOCOL` |
| `WP-MNT17-09-F8-WORKSPACE` | Separar no Workspace seleção, ações e apresentação | `WP-MNT17-08-F8-VIEWS` |
| `WP-MNT17-10-F8-CHARTS` | Separar interação dos gráficos e estilos das bancadas | `WP-MNT17-09-F8-WORKSPACE` |
| `WP-MNT17-11-F6-SDP` | Modularizar o solver SDP nativo sem alterar o método | `WP-MNT17-03-F9-ERRORS`, `WP-MNT17-10-F8-CHARTS` |
| `WP-MNT17-12-F9-GOV` | Avaliar a cota de manutenção e registrar decisão de governança | `WP-PH17-09-F9-GATE` |
| `WP-MNT17-13-F9-CLOSE` | Auditar o conjunto e fazer o fechamento documental da manutenção | `WP-MNT17-05-F1-PVM`, `WP-MNT17-06-F5-OBSERVER`, `WP-MNT17-10-F8-CHARTS`, `WP-MNT17-11-F6-SDP`, `WP-MNT17-12-F9-GOV` |

A seleção é feita pelo Maestro conforme [AGENTS.md](../../AGENTS.md). As extrações devem ser pequenas e reversíveis. Preservar formatos, nomes RPC, tolerâncias, fixtures independentes, fronteiras de importação e desempenho dentro do envelope auditado. Nenhuma meta de linhas justifica dividir um módulo coeso. Cada frente valida seu pacote; a F9 independente verifica a evidência integrada, e nunca modifica oráculos para acomodar regressões. Se uma correção exigir outra frente ou mudança de comportamento, descrever o caso e propor um pacote corretivo próprio; não ampliar `allowed_paths` informalmente.
