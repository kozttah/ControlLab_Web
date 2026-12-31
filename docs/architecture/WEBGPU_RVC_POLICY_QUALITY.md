# WebGPU – avaliação funcional da política C em treinamento completo

Decisão prospectiva do coordenador em 31/12: priorizar a qualidade da
política obtida, não identidade dos resultados internos entre precisão
mista e FP64. Esta trilha não reclassifica os ensaios A1–A7 e não
altera os comparadores/tolerâncias dos aceites históricos. A execução
de duas épocas do protótipo C/RBC não constitui uma política final;
a versão Python com duas épocas não é elegível no caso Q01.

## Um caso, orçamento completo

Usar exclusivamente Q01 sintético, seed 0, configuração congelada do
u40/R80 existente (1536 pontos, 96 de validação, 40 atualizações do
crítico, horizonte C = 16, 80 épocas do ator, minibatch 64, perda C).
O modo de treinamento é lean (sem auditoria/leituras por minibatch);
não reduzir o trabalho numérico para obter um resultado aparentemente
melhor. A interface privada de sessão passa a admitir exatamente 2 ou
80 épocas, com padrão antigo 2 preservado e somente lean para 80.
Nenhuma rota pública é adicionada nesta etapa.

O braço Python utiliza o crítico CPython u40 histórico validado,
SHA de checkpoint
`860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6`,
e treina novamente o ator com as mesmas 80 épocas C. O braço candidato
executa em Worker dedicado WebGPU com adaptador software, crítico
u40 residente e 80 épocas C residentes na mesma sessão/dispositivo.
O teste não mede ganho de desempenho de hardware nem compara tempos
de treinamento CPU e GPU (a referência utiliza crítico histórico).

## Critério funcional já utilizado em Python

Reutilizar literalmente `r80_actor_quality` e `quality_disposition`:
4 condições iniciais disjuntas, RK4 com 3 subpassos, chegada em até 28 s
e permanência por 3 s, trajetórias finitas/completas, todas as ações e
estados admissíveis, zero saídas do domínio e zero tempo fora do alvo
após a chegada. A política FP64 deve ser elegível e a política de
comando nulo deve falhar fisicamente em pelo menos um início.
Exigir mediana **e** máximo do custo de chegada da política candidata
menores ou iguais a 1,05 vezes os valores correspondentes FP64 + 0,18.
Nenhuma comparação entre gradientes, ativação, pesos FP64/FP32 ou
momentos do Adam. Os únicos controles estruturais são conclusão
40/80, contagens nativas agregadas, política final finita e vinculada
ao último readback real, consumo do professor nativo sem reupload,
ausência de fallback e liberação de dispositivo/sessões.

A1–A7 e seus resultados permanecem históricos. Um aceite aqui
significa qualidade funcional do único perfil candidato; não aceite
integral RVC07, de RBC/D/E, de hardware, do modo automático,
nem de uma rota de produção. Não repetir automaticamente quando
falhar: registrar a classificação e submeter ao coordenador.

## Execução

Workflow manual `.github/workflows/wg-rvc-policy-quality.yml` usa
commit/árvore revisados, build do pacote Python/WASM e Worker
experimental do ramo candidato. Artefato somente JSON sanitizado
(status e métricas), sem arrays de parâmetros, ações, estados ou
dados de dispositivos privados. O verificador de fonte confirma
manifesto do pacote de release, inclusive o módulo de sessão Python
realmente embalado; logs técnicos não são publicados.


## Extensão prospectiva RBC80

A avaliação C80 anterior (run 52938738538) permanece aceita apenas
para C80. O mesmo workflow recebe uma escolha explícita de perfil
C (padrão) ou RBC; cada execução contém um único perfil. Para RBC,
usar pesos unitários R, B e C, mantendo as demais configurações
idênticas ao ensaio C80 e o critério de chegada, permanência,
admissibilidade e custos inalterado, com novo comparador Python RBC80.
O Worker usa a sessão RBC80 residente já implementada, incluindo
a pipeline de avaliação compartilhada de B/C; verifica contagens
agregadas de despacho da pipeline compartilhada e VJPs R e B,
sem comparação numérica de gradientes. Este ensaio é de qualidade
funcional em WebGPU software, não de velocidade em hardware real.
