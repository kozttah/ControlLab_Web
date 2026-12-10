# Candidato à edição estável do ControlLab Web

A edição didática visa aulas, demonstrações e experimentos nominais. Este branch prepara os arquivos para revisão. A [v1.0.0](https://github.com/kozttah/ControlLab_Web/releases/tag/v1.0.0) identifica a edição beta original. A situação de cada publicação está nas [edições do GitHub](https://github.com/kozttah/ControlLab_Web/releases).

## Escopo submetido à F9

| Jornada | Domínio proposto |
| --- | --- |
| Fluxo SISO e inspeção no Workspace | Plantas LTI SISO nas configurações documentadas. Comparação A/B contínua sem saturação e discreta com uma única taxa. Projeto PI/PID conforme o domínio e as hipóteses de cada método. |
| Regulação TS com PDC e observador | Perfil setorial e hipóteses do roteiro nominal auditado. Condição fora do setor recebe diagnóstico. A exportação oficial é passiva, com execução externa pelo usuário em PathView 0.21.0 e PathSim 0.31.0. |
| Persistência e replay | Arquivo `.ctrlab` para guardar e reabrir as revisões, resultados e cenários dos roteiros. O uso offline depende do provisionamento integral. Limpar os dados do aplicativo remove a cópia local. |
| Ambientes | Chromium e Firefox com Worker real, Pyodide 0.27.5, NumPy 2.0.2 e SciPy 1.14.1. A revisão registra as versões de navegador efetivamente testadas. |

As sete bancadas continuam acessíveis. Os rótulos de maturidade de cada perfil valem também para esta edição. O [manual ilustrado](../manual/Manual_de_Uso_ControlLab_Web.md) detalha as hipóteses, entradas e diagnósticos. As capturas do manual retratam a edição beta. A simulação avalia a resposta nominal no cenário reproduzido.

## Arquivo de distribuição e parecer

O manifesto verifica tamanhos e hashes. Com `web_maturity: external`, ele aponta para as edições do GitHub e não contém um campo de aprovação embutida. A interface separa o estado do motor do estado editorial da edição e fornece um link para essa página. A declaração da edição estável fica no registro da publicação, vinculado ao SHA auditado, ao SHA-256 do manifesto e ao parecer independente. Isso permite publicar os mesmos bytes avaliados pela F9.

O [parecer da pré-release](./ControlLab_Web_1.0.0_Parecer_F9.md) serve de referência para a nova avaliação. O histórico do GitHub Actions identifica os jobs A–G e o artefato do candidato. A etapa H publica somente o artefato verificado da revisão vigente na `main`. A conferência do Pages ocorre após a decisão de promoção e a publicação.
