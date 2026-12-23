# Handoff — WP-P13-MAX-19A-F8-HYBRID-UI

Base de integração main f6b301d88efead8f179bdc7f0fe7f1441f2d5f33; candidato auditado 50bad5b69d20c0c27073b0d7eb999cbb1f6a271f/tree 7ca69ca4b2abc616155b7e7953d396ee7d183ca8. MAX18A aceito. Escopo exclusivamente apresentação da execução híbrida, seleção futura, persistência e limites de qualificação. Sem alteração de roteamento, matemática, API ou schema.

Blobs revisados: engine_status.ts 07405e814621fd8c96eff4703c76674839c56faf; view.ts 72741cff15e2f907cf1af744e9ef4afc55547094; teste F8 c1d2523fc99e9a3fe23ac2382507fead709a9db7; teste F9 9857ec77901e28877e43053d00c8c29d9971ce99. O teste F9 é de ownership F9, separado da implementação F8; a correção adaptativa publicada permanece inalterada.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato API | F8 | DTO e seleção conservados; não altera RPC. | CONFORME |
| 2 | Proveniência | F8 | Exibe solicitado, efetivo, execução verificada, estágios, contadores e fallback; rota/contadores não verificados não recebem crédito. | CONFORME |
| 3 | Oráculo | F8 | 16 testes novos com asserts por cenário, 6 regressões legadas, 9 complementares; estágios GPI direta com rótulos distintos, disponibilidade prospectiva não afirma execução. | CONFORME |
| 4 | Confronto independente | F9 | Gate literal e 3+4 testes navegador reais Chromium, 15 RPCs verificadas, sem falhas/erro/skip. | CONFORME |
| 5 | Ownership | F8/F9 | Três arquivos F8 e um teste separado F9; blobs conferidos por auditor independente. | CONFORME |
| 6 | CPython/Pyodide | F9 | Build oficial 48 ativos; UI real solve Rust, rollout híbrido, Auto Python e ausência real de WASM testados. Algoritmos CPython inalterados. | CONFORME |
| 7 | Schema | Preservado | Reabertura do projeto, exportação e seleção futura preservam procedência da síntese antiga; nenhum DTO alterado. | CONFORME |
| 8 | Evidência | F9 | Artefato sanitizado, CRC, pins/rosters e manifesto verificados; 31 Node distintos e sete e2e. | CONFORME |
| 9 | Experimental | Preservado | Nenhuma promoção de Automático, desempenho, memória ou cobertura universal alegada. | CONFORME |
| 10 | Falhas/limites | F9 | WASM 404 real: Rust explícito recusado com UNSUPPORTED_MODEL/wasm_unavailable, Auto usa Python, próprio token, sem solve adicional; contadores desconhecidos sem atribuição falsa. | CONFORME |

## Evidência e decisão independente F9

[Gate V2](https://github.com/kozttah/ControlLab_Web/actions/runs/51395321283), job 158800287727, todos passos aprovados; artifact 17689227107 ZIP 5.326 B SHA256 `727ae09425c513deaea2f221c32db593c61114595778396d999d2624fe6cf434`, cinco entradas sanitizadas verificadas, sem logs/DTO/token/ctrlab. Manifesto `3ac8d79be4da61adeefafa44b7a522eb5ccbb16ad17989e2304a6d94e85ed143`, 48 ativos únicos, Chromium 151.0.7922.34. Gate literal original passou; a correção V2 do wrapper removeu duplicação do reporter TAP; legacy6 reexecutados separadamente apenas para evidência de roster, sem alterar comando normativo. 31 testes unitários distintos: legacy6, novos16, engine1, seleção2, adaptive3+3. XML histórico3/novo4 recomputados e conferidos, 0 failures/errors/skips. 15 RPCs novas verificadas (4+4+3+4).

Nos viewports 390 e 1180, teclado seleciona Rust, solve efetivamente Rust/WASM (transport1); rollout híbrido 16 linhas Rust; persistência/reabertura com Auto e distinção de preferência futura de síntese salva, token próprio e nenhum solve implícito. Auto POINT Python, reason auto_profile_not_promoted, zero Rust; 404 real do binário (1 hit) recusou explícito Rust e Auto rollout Python com token original. Sem afirmar que simples disponibilidade é execução, sem percentuais ou promessa de aceleração. F9 confirmou identidade dos quatro blobs.

Parecer F9: accepted

Revisor independente: F9 (peer distinto de F8 e do autor do gate).
Commit SHA auditado: 50bad5b69d20c0c27073b0d7eb999cbb1f6a271f.
Data (UTC): 2026-12-23.

Aceite funcional MAX19A apenas, não publicação, desempenho, nova qualificação, COV15/MAX20 ou fechamento de fase. A integração exige governança pós-status; a preview candidata ainda depende do CI padrão, Pages e confirmação do manifesto/smoke.
