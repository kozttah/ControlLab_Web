# Manutenção após a Fase 17

O produto permanece em beta. Esta rodada preserva as operações públicas, a compatibilidade dos arquivos e os critérios científicos auditados. Não reabre pacotes das fases encerradas.

## Registro e histórico

O índice ativo continua em [PROJECT_STATE.json](../../PROJECT_STATE.json). As avaliações anteriores de 4 gates e 16 pacotes foram movidas sem alteração de valores para o [arquivo de evidências](./history/assessments-through-phase17.json), associado ao commit de origem e protegido por SHA-256. O validador rejeita remoção ou alteração da referência e perda de avaliações na migração. O parecer da Auditoria 2 continua histórico e não é reclassificado; o estado atual do produto é o campo `release_status`.

O [Documento Diretor em PDF](../../ControlLab_Web_Documento_Diretor_v1.0.pdf) da raiz é a referência de leitura. A URL antiga na pasta docs permanece compatível: os dois caminhos apontam ao mesmo blob Git (3d3562eb417ed879a28f2320b67786bd45e4b29a), não a duas cópias na história do Git. O script `setup_repo.py` é histórico e aborta sem escrever em checkout já inicializado. A instalação corrente usa o [README](../../README.md).

## Branches remotas e cota

Ancestralidade verificada contra `c7b1abb5b50352776b9039a0a90481f39c22f7e4`. Não confundir “parece concluída” com ancestralidade: não eliminar branches divergentes. Para as contidas, preserve o SHA citado nas evidências e confirme o escopo antes de remover o nome remoto.

| Branch | Commits exclusivos frente à main | Ação |
| --- | ---: | --- |
| audit/phase15-07 | 1 | Preservar |
| audit/phase15-07-integrated | 0 | Elegível a arquivamento |
| audit/phase16-ensaios | 4 | Preservar |
| audit/phase17-closed-loop | 0 | Elegível a arquivamento |
| audit/phase17-correcoes-de-uso | 0 | Elegível após confirmação do deploy |
| f9/audit2-triage-first-fix | 0 | Elegível a arquivamento |
| feature/nonlinear-dynamic-controller | 0 | Elegível a arquivamento |
| phase15/05f-observador-ts | 0 | Elegível a arquivamento |
| work/wp-audit-fix-f8-ts-ui-blocked-20261114 | 1 | Preservar |

A exceção de 07/12/2026 vale para esta rodada. A cota regular não foi alterada: ela mede aceites por data UTC, não esforço ou consumo real. Revisão sugerida separadamente: experimentar 3 aceites nos dias normais, preservar o limite especial e reavaliar após uma semana considerando pacotes bloqueados e regressões, não só volume.

## Barreiras de qualidade

- O job A percorre os imports internos de todo o pacote Python. Bibliotecas de terceiros sem stubs continuam permitidas; referências internas ausentes não são permitidas.
- O formatador Python verifica código, scripts e testes. A linha de base registra blocos legados, não exceções por arquivo. Não se deve adicionar blocos à linha de base para acomodar uma alteração nova; use o formatador no trecho alterado.
- O job C verifica escritas de HTML com a AST do TypeScript e exige CVXPY para o teste numérico. As entradas legadas do inventário não constituem uma autorização geral nem uma prova de sanitização. Para texto, prefira `textContent`; para UI, mantenha templates estáticos e trate separadamente qualquer dado externo.
- Na recuperação de ganho de inovação, falha numérica preserva a planta identificada e avisa que a predição usa ganho nulo. Erros de programação não se passam por retorno válido. Na auditoria SDP, falha de SVD não significa condicionamento bom. O inventário das outras capturas amplas deve priorizar caminhos com retorno silencioso, não os limites que convertem erros internos em diagnósticos tipados.

## Modularização com evidências

A primeira fatia extraiu seis operações de malha fechada, comparação e sintonia de `rpc.py` (4.962 → 4.458 linhas no dispatcher), e cinco templates estáticos de `workspace_dock.ts` (3.497 → 3.184 linhas no controlador). O nome das operações, o contrato serializado e os IDs da interface continuam os mesmos.

Ordem sugerida para as próximas extrações, em diffs separados:

1. Separar preparação de modelos e apresentação de resultados das telas de modelagem TS, espaço de estados e LMI; preservar testes que percorrem registro, projeto, execução e arquivo pelo navegador.
2. Separar conversão, inspeção e empacotamento de `pvm.py`; manter os arquivos a partir de casos analíticos e o teste do consumidor externo. Separar modelos e DTOs por família sem mudar o formato canônico.
3. Isolar blocos de séries, eixos e interação dos gráficos, e separar estilos de bancadas mantendo a ordem da cascata e a mesma cobertura de carregamento offline.
4. Separar instrumentação, fatorações e passos numéricos do solver por último. Exigir oráculos independentes, resíduos, iterações e benchmarks reproduzíveis nos perfis CPython e Wasm antes e depois. Não perseguir uma meta arbitrária de linhas.
