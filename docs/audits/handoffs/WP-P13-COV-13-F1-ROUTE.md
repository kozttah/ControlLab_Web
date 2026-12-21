# Parecer F9 · WP-P13-COV-13-F1-ROUTE

O Worker oferece as novas rotas confirmadas somente sob seleção explícita de Rust/WASM e perfil compatível. O modo Automático conserva a preferência validada antes do pacote. A disponibilidade de um símbolo não é evidência de execução; a proveniência exige trabalho concluído. Os perfis híbridos retêm parcelas em Python e não representam aceleração medida.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Rotas por operação e perfil, via callbacks internos, não pelo payload serializado. |
| 2 | GPI convencional e direto registram Rust e trabalho real de crítico e validação Python. Rollout e diagnóstico medem apenas seus próprios estágios. |
| 3 | Comparações de trajetórias, alvos terminais e treinamento no Chromium; crítico congelado permanece idêntico no termo E. |
| 4 | F9 isolada reproduziu sete testes Chromium e provas dos erros terminais na primeira e quarta chamadas. |
| 5 | F1 possui núcleo e seu teste; F7 possui somente os quatro arquivos complementares de Worker e testes especificados. |
| 6 | Build oficial novo de 48 ativos (manifesto 38507c7c); 515 F1 no autor, 11 F1 no gate independente, 143 F7 e typecheck. |
| 7 | Auto/Python e fluxos legados preservados onde aplicáveis; snapshots, lease e erros tipados continuam compatíveis. |
| 8 | Chromium 6/6 normal e 1/1 origem 404 isolada, além de sondas de contagem híbrida. |
| 9 | Faltou Wasm: Rust forçado recusa, Auto usa Python quando permitido. Cancelamento/erro de entrada/limite não disparam nova execução. |
| 10 | Sem alegar velocidade, cobertura de toda combinação, ou promoção nova em Auto. |

## 5. Revisão independente

- Revisor independente: F9, separado dos autores F1/F7.
- Commit SHA auditado: 1719a9def9fb400e8f8e0ab1e37acc87f60faffb; árvore 4fb4d636411b98a176cf60e9e26928c5ae8d1ac1 idêntica à de a441a0e212bd418117b4ca0cef1fa793d2315a20.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para despacho explícito verificado, fallback e proveniência por estágio.
