# Correções de uso após o fechamento da Fase 17

Base: d37a2a30d4c87611c34d46c21b8f5d2135df602e. As correções não reabrem os nove pacotes já aceitos.

| Frente | Entrega e verificação |
| --- | --- |
| A/B e arquivo | Seleção nativa de FT SISO estritamente própria em s/z; P/PI no próprio comparador; repouso inicial para FT; arquivo .ctrlab e replay com identidade original. Oráculos independentes de saída/atuação no exemplo interno e em FT discreta. Teste de substituição inline de entrada arquivada. |
| Regulação não linear | Link após compor e diagnóstico/resultado visíveis na largura móvel. Teste gera o controlador pela interface, inspeciona a planta guardada e compara a regulação com a referência independente; não se atribui a este teste o diagnóstico de uma sessão externa sem o arquivo e a mensagem de erro correspondentes. |
| Síntese direta | Preserva fatores de zeros não mínimos quando compartilhados com o alvo. Valida a planta original, causalidade, BIBO do controlador e estabilidade interna. Alvo DC padrão 0,9; rejeita o polo marginal do ganho DC unitário no perfil. |
| Redução | Meia-regra para plantas contínuas de polos reais sem zeros, seleção de ordem por erros temporal/espectral e respeito à ordem e ao atraso exigidos por cada regra. Parâmetros manuais continuam disponíveis. |
| Observador | Caracterização como entrada, LMI editável, contagens de planta/base medida/perturbação distintas. Reconstrução da parte medida a partir da receita simbólica, inclusive TPMT/FEMT, sem estimar a premissa por estado não medido. Guardas para B(x)u sem envoltória e distinção explícita entre limites intervalares e resultados experimentais. |

Limites preservados: o ensaio A/B continua LTI SISO de taxa única; não compara dois PDC não lineares. Não se infere estabilidade pela trajetória. Para TPMT/FEMT apenas tabulados e sem receita ou envoltória verificável, o cálculo não constitui certificado do interpolante. A comprovação de publicação depende dos gates A–G no commit candidato e de H/Pages após avanço da main.
