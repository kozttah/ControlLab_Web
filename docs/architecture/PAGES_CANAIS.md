# Publicação do ControlLab Web: estável e prévia

| Branch de origem | O que recebe | Onde é publicado |
| --- | --- | --- |
| `stable` | Correções de bugs, diagnósticos e melhorias pontuais da linha estável; preservar compatibilidade dos projetos e exemplos | [ControlLab Web estável](https://kozttah.github.io/ControlLab_Web/) |
| `main` | Refatoração, ferramentas novas, alterações de build e demais trabalhos da 2.0 | [Prévia pública](https://kozttah.github.io/ControlLab_Web/preview/) |

## CI: só a branch que mudou

Há apenas dois canais ativos. A antiga `develop/2.0` foi integrada em `main` e não é mais fonte de publicação. Abra PRs para a branch do canal que pretende alterar.

Um push em `stable` ou `main` executa **uma** bateria A–G e produz somente o build daquela branch. O outro canal não é compilado nem testado novamente. Um PR roda a validação, mas não publica. O publicador é um job leve e separado, acionado pelo resultado bem-sucedido; o GitHub registra essa etapa separadamente no Actions. Não é uma segunda bateria A–G.

O ambiente GitHub Pages continua reservado a `main`, que também mantém o código do publicador comum. O publicador lê apenas a saída estática de um push bem-sucedido e vigente nestas duas branches, nunca executa código do artefato e serializa as publicações. Ele combina o build novo com a cópia byte a byte do outro canal já no ar, conferida pelo manifesto e pelo índice `pages-channels.json`. Um deploy do Pages troca o site inteiro; não publicar só a subpasta em um segundo workflow. Se o outro canal estiver incompleto, indisponível ou divergente, preservar o site no ar e interromper a publicação. Tags de release não são alteradas por deploy.

## Operação e recuperação

1. Na implantação inicial, primeiro executar/aprovar A–G da `stable` e confirmar o novo índice público; só depois publicar a prévia.
2. Para acompanhar a origem dos builds, conferir o [índice público](https://kozttah.github.io/ControlLab_Web/pages-channels.json) e os manifestos de cada rota. Não confundir aprovação A–G com deploy concluído.
3. Se falhar só a publicação, reexecutar o publicador ou acioná-lo manualmente na `main` com o ID do run A–G aprovado do topo atual. Não é preciso recomputar a outra branch. Se o artefato de origem tiver expirado, rodar novamente a CI desse canal.
4. Para correção urgente, abrir/revisar a correção contra `stable`; depois levar para `main` por commit explícito se for aplicável. Não mesclar a 2.0 inteira na estável. Para voltar a um build, reverter o commit de produto na branch afetada e deixar seu fluxo validar e publicar. Documentar mudanças que afetem Wiki e manuais.
5. A versão prévia usa seu próprio Worker/cache por caminho e um nome de IndexedDB diferente. A estável conserva seu banco atual. Para testar um projeto existente na prévia, exporte da estável e importe a cópia; não limpe os dados do site. Abas antigas da versão estável podem precisar ser fechadas/reabertas para que seu Service Worker atualizado assuma.

O isolamento acima evita mistura acidental de arquivos e cache; caminhos no mesmo domínio não são uma barreira de segurança de origem. A prévia é **pública** e só recebe código e dados que podem ser publicados. Respeitar os gates científicos, as permissões vigentes e as notas de versão de cada linha.
