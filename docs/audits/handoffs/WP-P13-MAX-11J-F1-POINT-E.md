# Handoff — WP-P13-MAX-11J-F1-POINT-E

## Escopo

Aceite localizado F1 CPython/RPC para despacho interno de E ou R+B+C+D+E no refit VI harmônico em duas etapas, alvo pontual LQR, crítico congelado e ator MLP, Rust explícito. Não habilita ponte F7/Worker real, enumeração, treinamento conjunto, outros métodos, modo Automático, desempenho ou release.

Base exata 199a9774e1ed6ea1524c1b93c03db4fad77b9498 (main conferida), árvore c6fe7b458c428f93807644f157163a09ebfbc75d. Patch SHA-256 80e8756860e5167710f3cdaf342644b1bb97925c2cff1f482210c18fd1945e66 reaplicado e testado integralmente por F9, árvore científica de138d1bd52fa57bcb9ff208a0be970d17a2fb22, commit científico remoto 30caa5b07b244823d3f07b7e5e6adf0b44766e4d, de árvore idêntica à auditada.

| Pós-imagem | SHA-256 |
|---|---|
| optimal_kernel_dispatch.py | 56c0c787cbc40b66f7304ed67f83d70329ab5bc37ee41e4dbb8491c9418526b9 |
| rpc_meshless.py | a5c9a72481ec824c5e7640ef9e185e7ffc2d4f212f2e9214628602da8b8936f2 |
| test_rust_cov_point_vi_e_refit.py | 1963f4856b29d8f05cb1c40232a78cfaa42a7e3744b490331ce796559bd0e808 |

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | F1 | Marcador interno E attempted booleano true, version tipo inteiro literal 1, retained_rk4 true, domínio/VJP/MLP/terminal chamáveis. Seleção pela família validada E ou RBCDE. E isolada não exige VJP físico retido no ator. | CONFORME |
| 2 | Status/proveniência | RPC nativo | Professor e ator nativos separados; E endpoints admitidos, VJP bruto e terminal próprios; C/D independentes no RBCDE. Somas disjuntas raw/input/param/C, domínio C/D/E e terminal C/D/E limitadas pelos agregados da mesma etapa; tentativa não equivale a hold admissível. | CONFORME |
| 3 | Testes científicos | F6 preservado | Score RNG/origin/stream, logdensidade latente pré-tanh, FDs, valor/gradiente e replay integral permanecem no núcleo aprovado. F1 não modifica o método. | CONFORME |
| 4 | Oráculo independente | RPC CPython | Seis refits E/RBCDE × unitário/contorno zero, quadrático/zero, quadrático/quadrático e duas recusas unitário/quadrático. Referência Python com crítico congelado, pesos e história comparados; seed17 também conferida por F9. | CONFORME |
| 5 | Ownership | F1 | Dois módulos core e um novo teste, somente caminhos permitidos; sem alteração de F6, F7, oráculos históricos ou motor padrão. | CONFORME |
| 6 | CPython/Pyodide | Localizado | Cargo e RPC CPython real com kernels nativos. Worker/Pyodide e corpus independente permanecem nos próximos pacotes 11K/L. | N/A |
| 7 | Schema | Preservado | Sem novo contrato público ou serialização de handles; snapshot e hash do crítico verificados. | N/A |
| 8 | Artefatos/testes | Gate F1 | Governança 350/33/375, formato 355 arquivos estritos, Cargo 10/10, build release, 57 regressões e 27/27 dedicados, zero skip/falha/erro. | CONFORME |
| 9 | Experimental | Sem promoção | Auto/legado mantêm Python, rota explícita depende de marcador; sem prova de desempenho, memória ou partida fria. | CONFORME |
| 10 | Limites e recuperação | F1 | Marcador/capacidades ausentes, perfis inválidos e snapshot forjado recusados. Fallback integral E não prova execução do método; cancelamento retorna CANCELLED com snapshot preservado. Fusão D opcional e retry legítimo de input preservados. | CONFORME |

## Evidência independente

Comando literal de PROJECT_STATE reexecutado na árvore privada: Rust 1.100.1 com lockfile, Cargo 10 testes e release build, 57/57 regressões em 39,88 s e 27/27 dedicados em 30,30 s. JUnit 27 casos, zero skip/falha/erro. SHA-256 log 7e26872f56671041051356e402695f55b39962c8382308d6c6dfbc3e078b4df5; JUnit 499722432e9dbbab45f6b37c15e132057db84e0a9ea05dccaddd355a6a164461. Tempos de testes não constituem benchmark; logs brutos privados não publicados.

F9 reexecutou 11 mutantes independentes sobre a evidência native real: float/bool/zero/valor enorme, endpoint admitido maior que tentativas, tentativas maiores que domínio, raw acima de RNG, raw abaixo do endpoint, raw agregado maior que total, e soma disjunta de domínio ou terminal C/D/E acima de seus agregados. Todos recusados; variantes de attempted truthy mas não booleanas recusadas. Testes do gate também rejeitam proveniência deslocada de etapa, duplicação, professor sem execução, versão ambígua e E isolada com crédito D. A validação usa somente aliases completos específicos de E: admitido e raw não são intercambiáveis com tentativa, valores retornados e amostras RNG têm papéis distintos.

F9 verificou adicionalmente E e RBCDE na seed17, custo quadrático/contorno quadrático, pesos/história em paridade com o Python e crítico idêntico. No RBCDE com callback fundido D ativo mas recusando todas as chamadas, o RPC permaneceu válido: 137 endpoints E admitidos/completos de 149 tentativas, 149 raw VJP/RNG, domínio739, D RK4 retidos81/input162/parâmetros81, C VJP153, total MLP VJP705, E terminal386, D fundido0. Totais conferidos pela soma de etapas. O retry do VJP de entrada pode exceder os retidos sem violar os limites disjuntos. Nenhum crédito do fundido ausente ou de fallback integral E, nenhuma alegação de aceleração.

## Revisão independente

- Revisor independente: F9, distinto da autoria F1.
- Commit SHA auditado: 30caa5b07b244823d3f07b7e5e6adf0b44766e4d.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para F1 CPython/RPC interno de E/RBCDE no escopo acima.

F7/F9 Worker real permanecem obrigatórios; nenhum aceite de Automático, performance, preview, release ou fase.
