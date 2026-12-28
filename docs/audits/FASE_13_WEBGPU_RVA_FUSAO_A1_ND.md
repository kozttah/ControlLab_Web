# F9 — RVA09 A1: canários nativos aprovados, composição curta ND

Data UTC 2026-12-28. WP-P13-WG-RVA09-F9-FUSED-NATIVE continua PENDING. Não confundir o aceite estrutural RVA08, a evidência dos canários nativos ou os aceites R80 históricos com aceite composto RVA09. Sem alterações nos critérios ou nas fontes.

## Identidade e recibo

- Candidato main 658951b1a647393f6e5371a09d0962200a76ac57; tree d083be6eb398e448a1946d8c8972b11c1df99642; manifesto226 SHA256 7c5ffa49fbfdbf1b3f641289755d7f51e52aa24851a08460065d2d975798b69c.
- Run único autorizado 52204920410, job161435096921; step5 failure, upload success. Public log somente `RVA09 stage literal-browser failed; private log withheld` (rc1, não timeout5400).
- Artefato18012918868 wg-rva-fused-short-52204920410-1, ZIP1646B SHA256 ac65ffc1ffbebf4b8b48dc5ee33c2f01ab433113918077590910d3586ee62c37, download F9 independente coincidente.
- Dois arquivos: receipt.json 3459B SHA256 204ca5c106877bd4435b3e6343c3fa3c4d5773de7e813dd18812a460696762cf; status.json 59B SHA256 a7b79833ca6a1cff75901100e364123d4dffa1a3a35d85758d95491bb51b0c16. Source/tree/manifest e quatro reversões novas/ancestrais coincidem. status literal-browser, returncode1, success=false.
- Receipt `stage=0-modular-lean`, `failure.exception=KeyError`, `results=[]`, hardware=false, qualified=false, full_r80=false. A primeira célula não produziu resultado. Nenhuma célula completa para inferir composição/qualidade/tempo, nenhuma execução longa R80.

## Evidência real preservada: três canários da shader

A1 chegou a executar e aprovar os três canários diretos software WebGPU (fused e stock modular). Cada um `actual=true`, `bitwise=true`, cleanup true, dez buffers criados/destruídos por variante, um map por variante; seis dispatches/pipelines modular versus três fused em uma única pequena transação sintética. Não equivale a reduzir 121→49 dispatches reais nas células compostas; a comparação dessas células ainda não aconteceu.

| Canário | SHA256 pack modular e fused idêntico |
|---|---|
| Zero gradient com momenta anteriores | 826aa959336f2c68beb0e758d3a78fc5d942f85200f0fbf721cef3416ead31a0 |
| Atualização positiva perto de kink | 5f60a8b3f648f067f7eb46354b4b24987c9a6c03b32a89f0d5e43aaef0b0ae8f |
| Flag não canônica | 65626a6d9a0e88e1c0f9779877d083b405d9f305d691c66ba742b1d1696330e2 |

Escopo do canário: compilação, uma transação real de cálculo/guardas e igualdade binária do pack no caso sintético. Não prova treinamento integrado, paridade de 48 minibatches, qualidade, desempenho temporal ou hardware físico.

## Diagnóstico estático independente do primeiro blocker

O harness curto reutilizou o helper `run_lane` da A2, porém não executa `old_regression` (deliberadamente, para não duplicar treinamento). Na A2, caminhos ancestrais de regressão inicializam `RVI03_RECEIPT` antes do carregamento do verificador de release. `setup_ancestor` reutilizado não inicializa essa variável. A deriva de `run_lane` chama `gate.load_module(gate.OLD / "browser_gate.py", "_r80_release")`; o módulo histórico `tests/performance/webgpu_rvi_worker/browser_gate.py`, linha26, exige `OUTPUT = Path(os.environ["RVI03_RECEIPT"])` ao importar.

Reprodução sem GPU ou treino no overlay congelado A1: `verify(environment=False)`, `load_a2_browser`, `setup_ancestor`, `legacy.derive_browser`; variável ausente, `gate.load_module` falha exatamente `KeyError: 'RVI03_RECEIPT'`; após definir um path privado temporário de recibo inutilizado, o mesmo import exato tem sucesso e expõe callable verify_dist. O recibo A1 identifica a classe KeyError e a primeira célula, não revela a chave; a incompatibilidade obrigatória está reproduzida deterministicamente, sem afirmar que logs privados revelaram essa chave.

## Segundo defeito prospectivo (não atingido pela A1)

Ainda antes do resultado A1, F9 independente encontrou e reconfirmou o problema de `source_digest` comparado entre Workers frescos. `optimal_webgpu_rvi_selective_train_session.py` identity (linhas431–445) inclui owner e token aleatório secrets.token_hex(32); a composição do checkpoint final (640–648) usa `identity=self._identity.copy()`, histórico com hashes prior e `base._digest(body)`. JS cria owner via generateUuid, portanto digests de sessão distintos devem diferir mesmo que todos os arrays e os parâmetros sejam bitwise iguais. Este erro não causou a primeira falha A1 porque nenhuma célula foi completada. Ele produziria rejeição falsa na comparação posterior se mantido.

## Disposição e proposta estritamente prospectiva

ND por blocker de harness pré-condição da primeira célula. Preservar A1 imutável, os três canários aprovados, RVA08 estrutural e R80 aceites prévios; nenhuma nova qualificação. Mediante aprovação explícita, preparar somente dois ajustes no harness F9:

1. Restaurar variável RVI03_RECEIPT com path privado temporário antes do import ancestral, e testar offline que o módulo carrega na sequência curta sem executar native.
2. Eliminar a igualdade de `source_digest` **entre sessões independentes** em compare do harness e check_receipt, preservando sua validação dentro da própria sessão e integridade/registro do digest. Continuar exigindo igualdade exata de witness (contém modelo/frozen p/m/v), teacher, pack de cada epoch, network final e clock, igualdade exata dos audit hashes, além de rosters/guards. Testar sinteticamente digests próprios distintos com mesmos dados e rejeitar alteração real em witness/pack/teacher/network. Não normalizar identidade dentro da fonte.

Novo manifesto prospectivo, revisão dos dois ajustes e decisão explícita para uma única repetição curta nos mesmos oito braços/mesmo prazo/mesma precisão e canários, sem full R80, sem resultados antecipados, sem relaxar nenhuma tolerância numérica ou regra. Não alterar pré-registro histórico ou produto; preservar registro A1. Sem ação em stable/EPI/MEPI/Auto/PH04 ou benchmark físico. Nenhuma reexecução autorizada neste relatório.
