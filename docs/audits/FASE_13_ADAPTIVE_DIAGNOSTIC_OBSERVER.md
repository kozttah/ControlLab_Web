# Malha adaptativa 2D: diagnóstico local instrumentado

Este registro documenta um ensaio privado de **cobertura de observadores**, não um benchmark. Não substitui nem amplia o ensaio quente anterior. Nenhum código, artefato servido, perfil Automático, aceite ou status de pacote é alterado.

## O que foi observado

Um único DTO público, acoplado, de dimensão 2 (49 → 65 → 124 nós; SHA-256 `78bd5617654ccd2017ec3a39dc4eef3e99b4c142a5ddd1f0a6e20059eed925d5`), executado em Chromium 158.0.8127.0. Os três braços privados foram A (sem reuso), B (reuso no transporte) e C (reuso no transporte e no indicador). Após as referências separadas, os blocos foram **ABC, BCA, CAB**; dentro de cada braço, sempre **off → count → sample**, em contextos novos. A ordem fixa dos modos não permite estimar custo da instrumentação.

As 27 execuções registradas passaram; nas nove execuções em modo sample, observaram-se nove linhas correlacionadas por execução (três níveis × transporte, indicador e Howard), totalizando 81 linhas amostradas no Worker. Em off não há relatório; em count há contadores mas os campos dos relógios acrescentados permanecem em zero por construção, não por medição. A verificação independente confirmou 27/27 execuções e 81 linhas amostradas. O executor confrontou as projeções científicas, contadores e cópias tipadas com a referência **de cada braço**; os bytes e a ciência não mudaram ao habilitar os observadores. Isso não significa que os três braços executaram o mesmo número de pares nativos.

## Leitura dos relógios locais

No braço C, somente para a fase indicador, a tabela soma o tempo **exclusivo local Python** dos três níveis dentro de cada bloco. Unidade: ms; arredondamento a uma casa só nesta apresentação.

| Bloco | `store_pending` | `lookup_prepare` | `scatter` |
|---|---:|---:|---:|
| ABC | 11,4 | 3,3 | 0,9 |
| BCA | 11,3 | 3,4 | 1,1 |
| CAB | 9,2 | 5,4 | 1,0 |

Esses buckets específicos da fase indicador não aparecem em A/B; ausência não é uma medição de zero. B ainda tem buckets próprios de reuso no transporte. A geometria também varia: o bucket local `initial_mesh` fica entre 21,4 e 96,1 ms no conjunto das amostras. Esse intervalo inclui preparação de malha, não isola Qhull.

O relógio do Worker (JS) é distinto do relógio Python. Não se devem somar ou subtrair seus tempos, nem confrontar essas contas locais instrumentadas com o cronômetro do ensaio quente. O bucket `store_pending` é o maior dos três exibidos no indicador de C nos três blocos: é um local para investigar, **não** uma estimativa do overhead incremental nem uma causa demonstrada para o resultado quente. Partida fria, RSS/PSS, custo do observador e decomposição/trace de ponta a ponta: **não medidos**. Não há alegação de ganho ou de generalização a outro perfil, navegador ou dispositivo.

## Identidade da evidência

- Inventário congelado da composição diagnóstica: `9160c973b94061bfa8ad8d0b4210442d6583949be06d399abd6bdd910779df44`.
- Manifesto base verificado (48 assets): `d150f5f3045a1bc16185c3945c3b9908f030b813db458c165feadd26a9d1d212`.
- Atestado anterior à execução: `1949f613774ff7955363c7afb2dc296efb16882952cd2c4c9b9800c86c7d955b`.
- Registro JSONL original: `5c7f648966ba0e9175d29f8bd8f0b1e67488d97933d599f6e02b4828e8e9ff61`.
- Resumo original dos relógios locais: `4eb6836fb29a537ec34fff8844c8f019e9a740307fdc9afac561ea3675ceb59d`.

Essas impressões identificam registros internos congelados. A conferência é sobre o material já capturado, offline, com os snapshots correspondentes; não é uma receita para ativar o diagnóstico em produção. Nenhum registro bruto ou instrumento privado acompanha esta nota.
