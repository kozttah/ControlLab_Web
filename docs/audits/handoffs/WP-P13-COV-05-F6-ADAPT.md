# WP-P13-COV-05-F6-ADAPT — candidato F6

Base `01a5b1baa6c37efa671f26e2dacdff1e493ad90a`. O ciclo numérico aceita
`advance_kernel` e `howard_kernel` confiáveis. A seleção, os estênceis
positivos e a geometria permanecem com o modelo Python. Não há habilitação
de RPC/Worker neste pacote, nem alteração em critérios ou tolerâncias.

## Fronteira e evidências

- `cl_transport_advance` mantém o ABI v1: falha Picard recuperável é contagem
  positiva, saída de domínio é inadmissibilidade por par, erro ativo de
  avaliação é status fatal no intervalo negativo reservado (`-2`). Origens
  absorventes não são passadas ao Rust. Validam-se as matrizes de retorno,
  sucessores admissíveis e quadratura (incluindo as taxas no custo simbólico).
- 1D e 3D usam a malha tensorial, inclusive eixos não uniformes refinados;
  2D usa a triangulação existente. Nenhuma malha adaptativa usa o kernel
  uniforme. O despacho vai para transporte e indicadores em todos os níveis;
  Howard conserva a condição inicial prolongada e seu verificador discreto.
- As três entradas congeladas COV01 chegam aos três níveis, preservam contagem
  de nós/células, coordenadas, política, parada por limite de refinamentos,
  valores e indicadores no comparador da suíte. O indicador não é certificado
  de erro contínuo.
- O relatório registra chamadas e duração do adaptador de avanço, duração da
  montagem híbrida, Howard e dos indicadores, bem como duração de marcação,
  refinamento e prolongação Python. Não registra a montagem híbrida como uma
  tabela integralmente Rust. Erro de avaliação não aciona fallback; Picard
  inconclusivo pode recuperar no automático, mas não no adaptador forçado.

## Medição de diagnóstico (CPython, Rust nativo)

Uma execução fria descartada, mediana de cinco aquecidas, BLAS com uma thread.
Mesmas entradas do baseline, tempos em ms. Não é medição do navegador.

| Dimensão | Python total | Híbrido total | Transporte híbrido | Howard híbrido | Indicadores híbridos | Marcação/refino/prolongação Python |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 73,58 | 21,67 | 9,96 | 0,93 | 10,27 | 0,30 |
| 2 | 60,21 | 17,66 | 4,34 | 1,49 | 8,70 | 2,18 |
| 3 | 319,17 | 88,25 | 19,79 | 8,99 | 57,62 | 0,70 |

O lote de ações conserva a ordenação e limita as saídas temporárias a
8.192 pares (ou, no mínimo, uma ação inteira). A travessia do adaptador
caiu de 30 para 6 chamadas no 1D, 12 para 6 no 2D e 30 para 9 no 3D.
Nos 57,62 ms do indicador 3D: adaptador e verificação host do avanço,
44,28 ms; interpolação dos pontos de prova, 1,22 ms; estênceis de
sucessor, 8,91 ms; avaliação e mínimo de Bellman, 2,35 ms. Cerca de
30,32 ms de avanço pelo adaptador no 3D, somando transporte e indicador,
já estão incluídos nos respectivos tempos. Não contam duas vezes.

Reproduza o diagnóstico com:
`OPENBLAS_NUM_THREADS=1 python -m tests.unit.f6.rust_cov_adapt_profile`.

Não foi portado o algoritmo geométrico, que custa cerca de 0,7 ms no
3D (<1% total) e 2,2 ms no 2D. A migração dos estênceis/interpolação
arriscaria divergência com a triangulação e os desempates, enquanto o
custo principal ainda é a validação e avaliação do avanço da dinâmica.
A composição Bellman e as reduções são host. Sugestão: medir a ponte
Wasm real no WP06 antes de propor remoção de validações ou migração de
geometria. Não extrapolar o ganho nativo para o navegador ou para toda
configuração.

No teto de 8.192 pares, o lote de indicadores em 3D requer no máximo
294.912 bytes de saídas brutas do ABI: máscara i32 (32.768), custos f64
(65.536) e sucessores f64 (196.608), sem contar entradas, temporários do
solver ou cópias simultâneas no Worker. O teste de fronteira usa 4.096
sondas e nove ações, atinge quatro lotes de 8.192 pares e um de 4.096,
e compara a ordem completa das ações. Os orçamentos de topologia e
tabela do núcleo permanecem vigentes.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Injeção de advance e Howard em cada nível, com contrato de erro ativo preservado. |
| 2 | Contagens por etapa e tempos discriminam propagação, solução, indicadores e geometria host. |
| 3 | Paridade dos três níveis e da topologia nos oráculos congelados de 1D, 2D e 3D. |
| 4 | Reprodução F9 em cópia isolada: singularidade ativa inválida sem fallback; absorção preservada. |
| 5 | Diferenças em fontes F6, testes próprios e handoff; motor do Worker e limites de refinamento não alterados. |
| 6 | Cargo 10/10, builds nativo e Wasm locked, Python 14/14, limites e ordem dos lotes. |
| 7 | Transporte adaptativo não usa kernel uniforme. Geometria, estênceis e prolongação seguem no host. |
| 8 | Comando de perfil reproduzível no relatório acima; F9 repetiu as medições, separadas do gate de correção. |
| 9 | Razões medianas CPython de 3,51×, 3,70× e 3,60× apenas para os casos medidos. |
| 10 | Não há prova de navegador, limite de RAM física ou desempenho geral; WP06 fará a conexão real. |

## 5. Revisão independente

- Revisor independente: F9, separado da autoria F6.
- Commit SHA auditado: e61f67f7685a1c4e4b85252dc99a74c293bbe24c; árvore 4f1e7303dceeb7c1c137a736d20b2c99ef32f831 idêntica à de 76f3147b7ae564d30cf9c753b22bd5606ed87a2e.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para núcleo híbrido adaptativo, sem promoção do navegador.
