# WP-V2-P09-09-F9-CLOSE · Parecer F9

Fechamento da Fase 9 para a prévia 2.0, sem promover a linha estável.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Treino direto optativo 6–20D, contrato e orçamento exercitados em Worker; legado continua padrão. |
| 2. | Registros distinguem orçamento de passagem reversa, inválidos, configuração e diagnóstico de malha fechada. |
| 3. | Doze referências prévias derivam o RK4 de forma polinomial e comparam ramos e custo variável. |
| 4. | Doze vínculos independentes ao adjunto de produção verificam escore e VJP; três perfis reais até 20×8, duas sementes. |
| 5. | Ownership, gates e hashes registrados por pacote; nenhum oráculo legado relaxado. |
| 6. | 58 testes Python dirigidos, 334 web e uma exclusão declarada, além dos perfis reais Chromium/Pyodide. [CI A–G](https://github.com/kozttah/ControlLab_Web/actions/runs/50172356082) inteiramente verde. |
| 7. | Arquivo legado compatível, sem troca automática de método. Enumeração da bateria não muda o método de treino. |
| 8. | Perfis reais abaixo de 2 GB de RSS total. Em VANT longitudinal local, ensaio pareado CPython com quatro partidas e sementes 0/1: B1/B5 ator 2/4 chegadas e permanências em cada semente, nominal 0/4, legado ator 1/4 e 0/4 chegadas, nenhuma permanência. Legado crítico/enum na semente 0 chegou 4/4 e permaneceu 2/4. |
| 9. | O ensaio VANT usa tempo mínimo, mesmos limites e partidas, GN desligado, 40 atualizações; direto tem 80 épocas do ator e esforço não igualado. O direto custou 15–18 vezes mais treino local; resultado não demonstra vantagem geral, não certifica estabilidade nem mede navegador. O anel de integração também chega sob comando fixo nulo. |
| 10. | README, índice e suplemento MD/PDF atualizados. [Wiki Manual didático](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico) revisão 61b7f72920fd68d8ad4fedb4267e4290b1916623 e rótulo no bundle verificados. A enumeração continua limitada a 81 ações, mesmo em treino direto com mais atuadores. |

## Publicação

Verificação independente dos arquivos servidos:

- Prévia 3b749946bbc769806dbc373f35d09a269a8e1925; manifesto SHA-256 49c8d05156f55970949cd259045b0d67ae89c9547c9563f8324505efbf24f2ae.
- Bundle app/main.js SHA-256 f80db608712937bb2f7211797676ddcc1f82412e6c99aa138b4dff36b0c4090f coincide com o manifesto e inclui GPI direto (experimental).
- Estável 42a0811792c3f160f73b42e14dbf6de52f88e591, digest 2bc6a2f928f16cf415c0e199dc6795f98f42a57850e3e0d138eea0eef2991f4d, sem alteração.

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 3b749946bbc769806dbc373f35d09a269a8e1925.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
