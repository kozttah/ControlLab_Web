# Handoff independente F9 — WP-P13-WG-RVB06-F9-RB-SHORT

## 1. Identidades e pré-registro

Candidato remoto PENDING `b1bce0b3ac4fa98dffd7793758d0ab75d6e9dd96`, árvore `542975927d129050bad80991b9ec8e7557ce7fa0`, manifesto 273 caminhos SHA256 `edebacab22807d1e0db7417358afabbc1aa9c4cbca27bba99fc659ae401978cf`. Checkout detached e cadeia reversa independente A4=7/A3=11/A2=10/A1=8/histórica=18 verificados. Pré-registro `docs/audits/FASE_13_WEBGPU_RVA_RB_PRE_REGISTRO.md` congelado antes da execução única A5. A1–A4 ND permanecem históricas; alteração prospectiva do auditor DS, nenhum kernel alterado; F7 revisão independente GO. Roster e bundles A4 exatos, sem novo tuning ou alteração produtora.

## 2. Checklist do Apêndice E

| Item | Critério | Aplicabilidade | Evidência F9 | Disposição |
|---:|---|---|---|---|
| 1 | API e contrato | Sim | Composição privada B/R+B u40, duas épocas e source próprio; teacher/pack/witness e hashes/IDs verificados. | CONFORME |
| 2 | Diagnóstico/proveniência | Sim | Identidade commit/tree/manifest/fixtures/bundles congelada, reversões exatas, observer nativo e diagnóstico fechado; A4 Worker byte-exato. | CONFORME |
| 3 | Testes analíticos/estruturais | Sim | 20 offline; três canários nativos, FD, zero Adam e comando físico assimétrico, 18 módulos pré-compilados. | CONFORME |
| 4 | Confronto independente | Sim | Oito positivos completos/384 updates, 192 auditados, stock/raw64/represented64/ordered32, 54 guardas DS no limite original, replay Adam exato. Lean/audit iguais. | CONFORME |
| 5 | Ownership/independência | Sim | Alterações A5 apenas em caminhos autorizados F9, nenhum produto; oráculos e auditor independentes, reversões preservadas. | CONFORME |
| 6 | Worker/build | Sim | Literal exato do WP no CI, Pyodide/Worker real software Chromium151/SwiftShader; sem substituição por CPU. | CONFORME |
| 7 | Schema/migração | Não | Sem DTO público, migração, seleção de motor ou produto. | N/A |
| 8 | Logs e resultados | Sim | Run52396553534/job162074100117 tentativa1 success; artefato verificado, checker reexecutado em checkout independente; agregados sanitizados. | CONFORME |
| 9 | Experimental | Sim | Trilha software privada, sem hardware, desempenho, qualidade, produção ou Auto. | CONFORME |
| 10 | Limitações/falhas | Sim | Cap, stale/foreign/duplicate, cancel, device loss, bad-pack preservam epoch1 e cleanup; três negativos reais separados. | CONFORME |

## 3. Resultado e literal de aceite

Relatório detalhado: `docs/audits/evidence/WG_RVA_RB/FASE_13_WEBGPU_RVA_RB_A5.md`. Artefato `18093327656`, ZIP 16419 B SHA256 `3c5e6c3f7328b289cc7cb34a13929eb43beb82e50a3534cd0b9c31e7170cf4ac`; receipt 86582 B SHA256 `d656fe5ffefab2e338f0d59111b0e03472794248d5f3a1154c2b238ba3ff365c`; status complete/success true, hardware/qualified/full_r80 false. A F9 reexecutou `source_gate.verify(environment=True)` e `check_receipt.validate` independentemente: **accepted**. Sem nova execução do treinamento ou dados móveis.

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/performance/webgpu_rva_rb_short/test_gate.py && npm --prefix web run typecheck && npm --prefix web run build && RVA_RB_SHORT_RECEIPT=/tmp/wg-rva-rb-short.json timeout 5400s python tests/performance/webgpu_rva_rb_short/browser_gate.py && RVA_RB_SHORT_RECEIPT=/tmp/wg-rva-rb-short.json timeout 1200s python tests/performance/webgpu_rva_rb_short/check_receipt.py
```

Job literal concluído em sequência fail-stop, build e checker obrigatórios. Offline 20/20 gate, 341/341 F1/F6, 189/189 F7, Ruff/formato/TypeScript/DOM e governança passaram. Mypy global extra-literal apresentou os mesmos 32 erros em 7 arquivos legados no A4 e A5; scripts os mesmos 3 erros em rust_bridge.py. Não são regressões deste pacote (control_lab/scripts/pyproject/web idênticos) e não constituem aprovação geral do CI A–G.

## 4. Parecer F9

- Revisor independente: F9 (integração e QA).
- Commit SHA auditado: `b1bce0b3ac4fa98dffd7793758d0ab75d6e9dd96`.
- Data UTC: 2026-12-28.
- Parecer F9: **accepted**.
- Escopo: `private_resident_B_RB_short_composed_u40_actual_software_worker_no_hardware_speed_policy_quality_full_r80_or_auto`.

O aceite é exclusivo de RVB06. Pode desbloquear, mediante autorização coordenador, o próximo WP RVC01 (oráculo C); não aceita C, D/E, treino completo, produção ou release. Preservar stable, EPI/MEPI, GPI e Automático. Não publicar dados de dispositivo do coordenador.
