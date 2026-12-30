# RVC07 A4 — diagnóstico isolado do primeiro perfil C

**Preparado, não executado e sem aceite.** A validação A4 (run
52810627366, job 163471164037, artefato 18265822141, SHA256
c51efa3ade4506a319d768ccdc8010a45e6f6a7469e68488a4b01205a73a4841)
passou pelas etapas preparatórias e build, mas terminou com ND no primeiro
perfil 0-C-lean. O recibo genérico preflight_or_receipt não permite
distinguir o ponto da falha nem afirmar que o ator chegou a treinar.

O diagnóstico executará somente o perfil original **seed 0, C, lean**, sem
repetição automática. Fonte A4 fixada:
0971a59af8b00b4454b196cb5731b4763de4ddd2, árvore
5af9891404f46babdb8f7b280c8a7bcd98e3076b, manifesto
9f5dadd9d11c703acd3312a434b8fec617b0c639f1f39541392c4430cb209c14
(397 caminhos). Os dois overlays temporários de guarda finita, os 11
bundles, a matemática, amostras e comparadores A4 permanecem intactos.
Mantêm-se 40 atualizações do crítico, 2 épocas do ator, as 24 tentativas
por época, os limites 75 s/30 s, o timeout global 10800 s e os limites
históricos, fixtures, testes unitários, Node antes e depois, typecheck e
build. Apenas a seleção de um perfil é restrita; não é o gate de aceite.

O observador deriva o runner **sem modificar seu texto**, verifica 16
âncoras estáticas e observa exclusivamente os frames selecionados do host
(run_lane, o callback persist C e o callback histórico report).
Registra o último estágio alcançado, o primeiro rótulo permitido e
a exceção terminal, a falha de callback, os contadores de pacotes
efetivamente persistidos/aceitos, a quantidade dos erros de página e os
contadores já disponíveis do estado do host. Registra também, quando
entregues pelo Worker, apenas enumerações fixas de fase, motivo, check,
handoff, estado do ator, epochs e contadores, e o último progresso limitado.
As famílias dos rótulos do oráculo numérico são finitas e derivadas da
fonte congelada. Rótulo desconhecido vira other; informação inexistente
ou fora da faixa vira null. Os diagnósticos são observacionais, sem
interferir nas entradas, retornos, ACKs, matemática ou decisões do método.
A etapa independente check_lane é obrigatória para concluir o diagnóstico
com sucesso; um sucesso isolado não implica aceite do gate RVC07.

O recibo atômico tem teto de 64 KiB e não contém arrays, pesos, valores
numéricos de custo, parâmetros, mensagens arbitrárias, endereços, caminhos
privados, dispositivos ou logs brutos. Não publicar JSONs pessoais.
Apenas status.json e diagnostic.json sanitizado poderão ser retidos
no artefato; logs e spools do teste permanecem temporários. Não alterar
produto, EPI, GPI, stable ou Automático.

Workflow manual .github/workflows/wg-rva-c-short-a4-diagnostic.yml
exige SHA, árvore e SHA256 do manifesto do candidato de diagnóstico, com
roster add-only exato sobre A4. Faz checkout da revisão **A4 histórica**,
extrai só os dois scripts novos da revisão de diagnóstico verificada,
aplica os overlays históricos e reutiliza os gates A4 inalterados. A
execução única só será disparada após autorização do coordenador e revisão
independente. Não confundir diagnóstico de software com prova de desempenho,
qualidade de hardware ou aceite do ator residente.
