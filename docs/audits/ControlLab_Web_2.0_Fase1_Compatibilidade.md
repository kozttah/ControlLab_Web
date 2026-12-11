# Compatibilidade da Fase 1 · ControlLab Web 2.0

A Fase 1 separa responsabilidades no código, explicita rastreabilidade e consolida testes comprovadamente redundantes. Não muda os métodos científicos, as tolerâncias de referência, os formatos canônicos nem a oferta das sete bancadas. Esta nota não é um parecer de aceite, não abre a Fase 2 e não anuncia uma implantação. A fila ativa e as dependências estão no [PROJECT_STATE.json](../../PROJECT_STATE.json).

## O que permanece compatível

| Área | Orientação e evidência |
| --- | --- |
| Projetos e revisões | Os roteiros de importação, edição, exportação e reabertura de projetos `.ctrlab` permanecem os mesmos. [Baseline da Fase 1](./V2_PHASE1_BASELINE.md) identifica as jornadas; [auditoria F9 da manutenção herdada](./handoffs/WP-MNT17-13-F9-CLOSE.md) registra revisões, replay e recuperação do Worker. |
| Linguagem da interface | A entrada decimal em português, os controles do Workspace e a navegação por teclado permanecem. Os casos de comparação contínua e discreta, persistência sem promoção de prévia e feedback de diagnóstico continuam no conjunto de teste. |
| Exportações | Permanecem os roteiros `.pvm`, PathView/PathSim e SVG em seus perfis auditados. Exportar um arquivo passivo não executa scripts importados no ControlLab. Veja a ressalva de PNG abaixo. |
| Contratos e oráculos | Os arquivos de `contracts/` permanecem idênticos à baseline. A [consolidação das suítes](./handoffs/WP-V2-P01-04-F9-SUITES.md) retirou somente duas duplicações documentadas, sem cortar cobertura científica, oráculos negativos ou casos reais de navegador. |

## Publicação e superfícies documentais

- **README e índice:** registram a compatibilidade, a ressalva de PNG e a separação entre planejamento e disponibilidade. O [fluxo de canais](../architecture/PAGES_CANAIS.md) mantém a 1.x e a prévia separadas.
- **Wiki:** [Wiki pública do ControlLab Web](https://github.com/kozttah/ControlLab_Web/wiki) revisada e conferida na revisão `e45ef132def90c800ddff169fc2c82beb061269b`. Os guias canônicos continuam no repositório; o Wiki não dá aceite de fase nem identifica a revisão servida pelo Pages.
- **Manual Markdown, PDF e exemplos:** os arquivos permanecem idênticos à baseline `2731fd784bb95ceb46671b8a8b72b0021ffd5277`. Não houve regeneração porque os passos, telas e perfis suportados descritos no manual não mudaram. Consulte o [Manual de Uso](../manual/Manual_de_Uso_ControlLab_Web.md) e sua [versão PDF A4](../manual/Manual_de_Uso_ControlLab_Web.pdf); para PNG, esta nota registra a ressalva da revisão sem promover um novo perfil.

## Limitações

- **PNG no Chromium:** a política CSP vigente bloqueia a leitura de imagem `blob:` pelo exportador tanto antes quanto depois da separação dos gráficos. Use SVG quando isso ocorrer. O problema preexiste à refatoração; não houve ampliação da política de segurança neste pacote.
- **Resultado de CI não é publicação:** o conjunto integrado de manutenção passou na [execução A–G 48687927776](https://github.com/kozttah/ControlLab_Web/actions/runs/48687927776), incluindo a suíte Chromium e a prova de ciclo do Service Worker em Firefox. Esse resultado é do commit `9cee44294dd59aae8e3d97cb3a23bfe25e2caa82`. O candidato final de fase precisa do seu próprio CI A–G no SHA exato, da revisão independente e do registro no estado. Não se presume publicação pela aprovação de um workflow.

[Parecer de fechamento F9](handoffs/WP-V2-P01-05-F9-CLOSE.md).
