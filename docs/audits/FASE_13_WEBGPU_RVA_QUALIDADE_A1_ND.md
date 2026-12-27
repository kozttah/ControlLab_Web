# F9 — Disposição independente RVA07 R80, tentativa A1 (ND)

Data UTC: 2026-12-27. WP-P13-WG-RVA07-F9-R-QUALITY permanece PENDING. Este registro não altera o pré-registro, o manifesto, a fonte ou os critérios de aceite.

## Identidade e evidência conferida

- Candidato 7b9e96cabfd103baf5ccff79d731bf7e8b3a4069, tree ee1404b6f46e823e2d93a762245c4e23d876a358, manifesto 199 arquivos SHA256 bf9488477c6bae050bc6777595b1971f115e5aa066826b559984445fbaf5d37f.
- Execução manual única 52178219957, job 161349235505, step 5 falhou, upload concluído. Log público: `RVA07 stage literal-browser failed; private log withheld`, exit code 1. Não foi o retorno de timeout global de 6600s. O step durou aproximadamente 154s incluindo preparação, não é tempo de treinamento.
- Artefato 18003640652, nome wg-rva-actor-quality-52178219957-1, ZIP 1408 bytes, SHA256 15c99baabdc4fae8224495101702f9c78e09355dfde1e9c9c4d0eb66a5753007, conferido independentemente em download. A API vincula o artefato ao head exato em main.
- `status.json` (59 bytes), SHA256 a7b79833ca6a1cff75901100e364123d4dffa1a3a35d85758d95491bb51b0c16: `{"stage":"literal-browser","returncode":1,"success":false}`.
- `receipt.json` (2892 bytes), SHA256 f552108a0ffb880ad7f89e89cad6654d5bcb462102ba350db6f81a3ae830a4d4: commit/tree/manifest acima, oito deltas inversos A3 e treze hashes históricos combinados, `stage=old_regression`, `success=false`, `hardware=false`, `qualified=false`, `completed_seeds=[]`, `results={}`, `negatives={}`. Sem campo de resultado old_regression concluído.

## Classificação e limites

A ordem fail-stop registrada comprova que a verificação de fonte, os gates anteriores ao literal-browser e o build não encerraram com erro; a falha ocorreu dentro da etapa inicial de regressão histórica. Não há resultado de qualidade R80, nenhuma seed R80 concluída, nenhuma evidência de treinamento ou trajetória R80, tampouco de execução dos negativos R80. Não se atribui uma quantidade de kernels antigos sem recibo. O resultado é **ND**, regressão precondicional não concluída; não é reprovação científica da qualidade do ator nem aceite do pacote.

O recibo exterior não distingue setup de ancestral, verificação do build, recusa física/ring, Q01 histórico, R2 lean, R2 audit ou igualdade final. O log público intencionalmente não contém a exceção privada. Uma revisão estática independente (sem treino) confirmou que os imports de setup_ancestor, as derivações exatas derive_ph/derive_browser e as linhas do manifesto histórico stock passam localmente sob os hashes reconstruídos, mas não reproduziu o erro do runner. Portanto não há causa específica demonstrada. Permanecem válidos os aceites prévios A/B/C, R2 e RVT e os artefatos históricos, sem promoção de hardware, Auto, produto, EPI/MEPI ou PH04.

## Proposta diagnóstica, não autorização de reexecução

Mediante decisão prospectiva do coordenador e pacote separado, realizar primeiro diagnóstico estritamente limitado à regressão ancestral, com identidade A1 exata, mesmas toolchains, dependências, algoritmos, parâmetros, limites e fonte; preservar o artefato A1. Instrumentação diagnóstica deve gravar estágio e conclusão atômica antes/depois de setup ancestral, verificação build, pacote PH/recusa software, ring u2, Q01 u40 sem lease, R2 lean/audit e comparador final, usando somente nomes/erros/contadores sanitizados e hashes autorizados. Registrar o primeiro estágio falho e classe de exceção, com reason permitido, sem log privado ou dados brutos. Começar por checks estáticos, sem GPU; se não forem suficientes, eventual reprodução do menor subestágio histórico sob aprovação separada; nunca treinar R80 neste diagnóstico nem abrir heldouts.

Não repetir automaticamente A1, não rebaixar critérios, não alterar o algoritmo ou ajustar tolerâncias/seed/prazo após observação. Uma correção posterior exige evidência concreta, pin prospectivo, revisão independente e decisão explícita sobre nova tentativa. Enquanto não houver regressão resolvida, R80 permanece ND e não qualificado.
