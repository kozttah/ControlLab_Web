# ControlLab Web 1.0.0 — preparação do lançamento

**Status:** candidato em preparação. Este documento não publica tag, não altera o Pages e não promove o produto de beta para estável.

**Base de código:** [`c3ada14`](https://github.com/kozttah/ControlLab_Web/commit/c3ada148cac51854a4550408fb5c6241ab8bba15), após a Fase 17 e as correções de uso e manutenção já incorporadas. [CI da base](https://github.com/kozttah/ControlLab_Web/actions/runs/48139259947): A–G e empacotamento/publicação H do beta concluídos com sucesso. Essa evidência é da base, não o parecer F9 de promoção, nem confirmação de uma nova versão de produção.

## Recorte editorial

A 1.0 congela a versão atual para ensino, demonstração e pesquisa nominal. As sete bancadas permanecem disponíveis. O selo **suportado** se aplica a jornadas específicas após aceite, não a uma bancada inteira. Perder projeto, reproduzir uma conclusão científica errada ou inviabilizar uma jornada suportada bloqueia o lançamento. Refatoração ampla e métodos novos seguem para a 2.0; correção crítica encontrada durante o aceite dá origem a um novo candidato, com evidências atualizadas.

| Jornada candidata ao selo | Evidência a registrar no candidato |
| --- | --- |
| SISO contínuo e discreto de taxa única | Galeria → planta → PI/PID → inspeção → malha fechada → comparação A/B → salvar, reabrir e repetir `.ctrlab`; oráculo independente e diagnóstico para incompatibilidade. |
| TS setorial nominal | PDC + observador → controlador composto → simulação partindo de condição inicial não nula. Registrar estados, estimativas, comando e diagnóstico fora do setor; usar vírgula pt-BR. Não generalizar a observadores com premissas não medidas. |
| Persistência e atualização | Abrir projeto salvo no beta; testar cancelamento e indisponibilidade do Worker; atualização e rollback sem mistura de assets ou perda de projetos; descrever limites do offline e armazenamento local. |
| Outros perfis das sete bancadas | Manter acessíveis com limites documentados. Promover apenas os perfis com evidência no navegador, revisão F9 e oráculo adequado. |

## Checklist de promoção

- [x] Identificar a base e verificar A–G/H nela.
- [x] Preparar as notas abaixo, apontar para a documentação e separar a preparação da 2.0.
- [ ] Fixar o SHA do RC, gerar e verificar manifesto e artefato, e registrar A–G no SHA exato. Não tomar o build do beta por um novo RC.
- [ ] Fazer aceite F9 das jornadas acima em Chromium e Firefox, com teclado e viewport móvel; validar o roteiro principal em aparelho real. No âmbito da [proposta de release](../architecture/ControlLab_Web_Release_Inicial_Diretor_Proposta.md), registrar também a rodada com pessoas externas à implementação (sem contato automaticamente autorizado). Não anunciar plataformas sem evidência.
- [ ] Verificar RC em endereço identificável, rollback para o último build e a matriz final de suporte. Registrar onde PathView/PathSim são suportados e que exportação YALMIP não implica execução do MATLAB no CI.
- [ ] Ajustar README, índice, Wiki e manuais Markdown/PDF com o que for aceito; registrar revisão ou bloqueio em cada superfície. Conferir autoria/citações e links públicos.
- [ ] Com parecer F9 e decisão explícita do mantenedor, promover o status, etiquetar como `v1.0.0`, publicar o mesmo artefato validado, conferir o SHA servido e repetir os roteiros principais no endereço público.

## Notas de release (rascunho)

**ControlLab Web 1.0 · Laboratório aberto de controle no navegador**

O ControlLab Web reúne ferramentas de identificação, análise, síntese e verificação de sistemas de controle para aulas e experimentos de pesquisa. O cálculo científico roda localmente no navegador, sem enviar os modelos a um servidor de cálculo. As sete bancadas dão acesso a ferramentas clássicas e a métodos de pesquisa, como modelagem Takagi–Sugeno por setor, TPMT e FEMT simplicial e síntese com LMIs.

**Por onde começar:** [Abra o laboratório](https://kozttah.github.io/ControlLab_Web/) e escolha um roteiro no [manual didático](../README.md). Para uma aula, comece pelo ensaio SISO comparável no Workspace; para conhecer os métodos do grupo, siga um roteiro TS/PDC a partir da galeria. Os exemplos e hipóteses ficam junto à documentação. Para citar um método ou ferramenta, use as referências do roteiro e indique a versão do laboratório.

**Limites:** uso didático e de pesquisa nominal; gráficos não são certificados de segurança, estabilidade ou robustez. Algumas funcionalidades têm escopo experimental. Guarde cópias dos projetos exportados: limpar os dados do navegador remove projetos locais e cache. Para relatar um erro, use [Issues](https://github.com/kozttah/ControlLab_Web/issues) com versão, navegador, exemplo público reproduzível e mensagem mostrada; não anexe dados sigilosos.

Licença [MIT](../../LICENSE). Este rascunho não constitui anúncio de publicação.
