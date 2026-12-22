# EPI WebGPU em três GPUs físicas · 22/12/2026

Referência `dae1c6556a549309f4dbe2b65c2fbbc3c78be901`. Página gerada com `node pack-suite.mjs --epi-only` no diretório da suíte. Seleção manual de **Só EPI avançado** (`epi_adv`), preferência automática. Os três arquivos ControlLab-suite/3 têm o mesmo scriptHash, sem emulação, fallback, passagem para segundo plano ou erros.

## Dados originais

- [Celular · ARM Valhall · Chrome](ControlLab-default-complete-1797983057092.json)
- [Tablet · Qualcomm Adreno 7xx · Chrome](ControlLab-default-complete-1797982962432.json)
- [Notebook · Intel Gen 9 · Edge](ControlLab-default-complete-1797983036951.json)

## Tempos em milissegundos

| Caso | Celular | Tablet | Notebook |
|---|---:|---:|---:|
| Fluxo adaptativo | 1138,5 | 976,3 | 853,2 |
| Integrador duplo adaptativo | 1619,6 | 1433,3 | 1114,8 |
| 6D ELM | 852,1 | 779,4 | 1422,3 |
| 6D TS | 540,5 | 781,7 | 701,1 |
| 12D ELM | 637,7 | 1026,5 | 1099,2 |
| 20D ELM | 1056,2 | 1444,9 | 1444,2 |
| Sessão completa | 6801 | 6855 | 9284 |

Cada caso usa totalMs. A sessão inclui a preparação e corresponde à diferença entre ended e started. Uma rodada por aparelho, sem estimativa de variância ou comparação com CPU.

## Concordância e limites

Os seis casos registraram 64/64 chegadas por aparelho, sem timeout (1.152 avaliações ao repetir a bateria em três dispositivos). Nas malhas adaptativas houve 64/64 permanências, com 308 e 320 nós respectivamente. Nos casos sem malha houve 3, 2, 2 e 1 gerações aceitas, na ordem da tabela, em todas as GPUs. A maior diferença absoluta entre custos médios físicos (meanRealCost) de um mesmo caso foi 4,30 × 10⁻⁸, em 6D TS.

A coleta cobre os casos 08 e 09 com os solvers atualizados. Não reproduz a campanha multissemente de 2.048 estados nem os exemplos 3D do artigo. A frente fica pausada. Na retomada, consultar o plano INT-01 a INT-03 e coordenar com MAX antes de integrar. Produção permanece desabilitada.
