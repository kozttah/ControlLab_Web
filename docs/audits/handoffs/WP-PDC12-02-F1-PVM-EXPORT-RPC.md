# WP-PDC12-02-F1-PVM-EXPORT-RPC — Exportação setorial TS/PDC para PathView

O perfil explícito `runtime_profile="ts_pdc"` exporta modelos `ts_measured` contínuos, derivados por setor com premissas medidas que dependem somente dos estados. O cenário descreve regulação autônoma com condição inicial explícita. O exportador verifica a identidade e a revisão da planta referenciada pelo controlador, a versão da receita de pertinência, os limites de operação e a correspondência entre ganhos, regras e vértices.

O RPC aceita a planta e o controlador canônicos diretamente ou por referências exatas e devolve bytes codificados em Base64, tamanho, tipo de mídia e hash SHA-256. O grafo contém ODE, Function e Scope para observar estado, atuação e saída com transmissão direta. A execução do código gerado fica a cargo do usuário no PathView. A importação no ControlLab trata o código e as expressões dos blocos como dados, inclusive quando o arquivo declara ter sido verificado externamente.

## Verificação numérica

O teste usa Chromium com o worker e o wheel reais. Registra as revisões na ponte, exporta pelo RPC e converte o arquivo com o PathView 0.21.0. O PathSim 0.31.0 executa o caso com RKCK54, passo de 1 ms, duração de 0,5 s e 501 amostras. A referência interpola o ganho e avalia diretamente as matrizes qLPV originais, com integração DOP853 em SciPy e limite de erro de 10⁻⁶ nos três sinais.

| Realimentação | Erro máximo em estados | Erro máximo em atuação | Erro máximo na saída |
| --- | ---: | ---: | ---: |
| Negativa | 6,992 × 10⁻¹² | 4,624 × 10⁻¹² | 5,053 × 10⁻¹² |
| Positiva | 9,204 × 10⁻¹³ | 3,462 × 10⁻¹³ | 8,082 × 10⁻¹³ |

A suíte F1 e os dois arquivos de integração da Fase 12 somaram 200 testes aprovados. A suíte de referências do worker aprovou 34 testes. A verificação TypeScript e o build estático passaram. Para repetir o ensaio, instale as dependências fixadas de CI e navegador, compile a distribuição web e execute `python -m pytest tests/e2e/test_phase12_pdc_pvm_rpc.py -qs`.

## Checklist do Apêndice E

| # | Evidência |
| --- | --- |
| 1 | O perfil é aditivo ao contrato RPC e preserva o formato de resposta para arquivos. |
| 2 | Os testes verificam os esquemas de entrada, resposta e artefato, a resolução por revisão, o hash dos bytes, a serialização repetível e os diagnósticos tipados. |
| 3 | Comparação pontual nos extremos do setor e comparação de trajetórias para ambos os sinais verificam as equações de malha fechada e o termo direto em y. |
| 4 | As matrizes qLPV avaliadas diretamente e o integrador DOP853 fornecem uma referência independente dos vértices exportados e do PathSim. |
| 5 | A suíte F1 cobre regressões do perfil linear, da exportação de scripts PathSim e do bloqueio ADR-006. |
| 6 | O worker Pyodide gera o arquivo e o conversor oficial do PathView faz a tradução para PathSim fora do navegador. |
| 7 | O perfil verifica receita, domínio, tempo contínuo, convenção de sinal e revisão do modelo. A reabertura no CPython/Pyodide preserva o código como texto, inclusive com metadados modificados. |
| 8 | O ensaio documenta versões, tolerância, passo, amostras e erros máximos em x, u e y. |
| 9 | As evidências cobrem T-PDC-PVM-02 e T-PDC-PVM-03 para o escopo setorial contínuo. TPMT e FEMT requerem qualificação própria. |
| 10 | Os próximos pacotes cobrem a prévia e o download na Aba 7, a abertura pela interface oficial do PathView e a documentação didática. |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: F9 (papel de integração e revisão assumido na sessão Codex)
- **Commit SHA auditado**: b905507196b6c707a339789358be13ff4de1c71f (base com o diff deste pacote)
- **Data (UTC)**: 2026-12-01
