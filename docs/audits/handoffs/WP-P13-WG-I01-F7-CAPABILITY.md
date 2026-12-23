# Handoff — WP-P13-WG-I01-F7-CAPABILITY

Base de implementação main `e3752a157cd3da4d293bba314bcaf3c75a5e1eb5`; candidato auditado `bc4f605d493cf4ed50fefb9fb4aa8f1d8c0f0a1e`, árvore `8987f4045c09f21cb9b508f331872006f1443642`. Dependência MAX19A aceita. Escopo exclusivamente capacidade WebGPU privada e isolada em Dedicated Worker, sem operação de síntese, mudança de DTO, novo motor selecionável, roteamento, promoção ou alteração matemática. O módulo ainda não está ligado ao RPC da bancada nem à UI; o witness F9 importa o mesmo código fonte com esbuild (ESM, target es2022), em Worker de teste separado.

Blobs exatos: `web/worker/optimal_webgpu_capability.ts` `01fa589eb17c63e4d1fa40849da940e86599208a`; `tests/unit/f7/webgpu_capability.test.ts` `e7fd994458f1b4cab28c337c885b6d31cd60c662`; `tests/wasm/test_webgpu_capability_worker.py` `73db8e8690b473109c8c4fe27b4e8c2e04b4d4e9`. Primeiro e segundo arquivos são de autoria e ownership F7; terceiro é witness de ownership F9, separado do código sob teste.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato API | F7 | Exportação privada assíncrona com resultado tipado; sem RPC público, DTO novo ou exposição à bancada. | CONFORME |
| 2 | Proveniência | F7 | `checkedRows=4` somente após escrita, cópia e readback conferidos, sem erro; todo caminho negativo vale zero; flag de fallback desconhecida permanece nula. | CONFORME |
| 3 | Oráculo | F7/F9 | Shader mínimo u32 e aritmética inteira independente [3,10,17,24]; doze testes Node, instrumentação F9 das chamadas nativas de despacho, submit, map, readback e descarte. | CONFORME |
| 4 | Confronto independente | F9 | Oito casos de Chromium real em Dedicated Worker: computação e descarte nativos, recusa real com WebGPU desabilitado, seis casos negativos controlados; nenhum skip, falha ou erro. | CONFORME |
| 5 | Ownership | F7/F9 | Três blobs conferidos separadamente; F7 módulo e testes unitários, F9 witness de navegador, sem edição de EPI/MEPI ou dos demais motores. | CONFORME |
| 6 | CPython/Pyodide | F7/F9 | Build íntegro com manifesto de 48 ativos, verificação de release; fonte/dados de CPython/Pyodide inalterados. Witness é módulo Worker de teste, não é integração assíncrona da síntese. | CONFORME |
| 7 | Schema | Preservado | API, contratos, dados salvos, roteador e comportamento Automático existentes permanecem inalterados; alterações contratuais reservadas a I02. | CONFORME |
| 8 | Evidência | F9 | Gate literal aprovado, 12 Node e 8 casos reais auditados, manifesto e recibo sanitizado com identidade exata; logs privados não publicados. | CONFORME |
| 9 | Experimental | Preservado | Não qualifica performance, dispositivo físico, perfil científico, cobertura de método ou mudança de seleção automática; software GPU somente funcional. | CONFORME |
| 10 | Falhas/limites | F7/F9 | Limites mínimos de adapter/device, API indisponível e separação Worker/contexto seguro, cancelamento inicial e pendente, timeout, perda/descarte de device e buffers; leitura divergente e scopes verificados nos testes unitários; recusas sem crédito de linhas GPU. | CONFORME |

## Evidência e decisão independente F9

[Gate I01](https://github.com/kozttah/ControlLab_Web/actions/runs/51466941153), job `159046152291`, todos os passos concluídos com sucesso. Artifact `17719941499`, ZIP 687 B SHA256 `1a458f7903aea6745ca3eef52cb2ad354734d762d7f9c980de525aa437fbddb3`, somente status e recibo sanitizados verificados pelo peer F9, sem traces, logs brutos, DTO, tokens ou perfis/dispositivos pessoais. Manifesto `3ac8d79be4da61adeefafa44b7a522eb5ccbb16ad17989e2304a6d94e85ed143`, 48 ativos únicos, Chromium 151.0.7922.34. O gate executou o comando literal:

```sh
python scripts/project_governance.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_capability.test.ts && npm --prefix web run build
```

Complementos: formato Python e lint do witness, roster Node com 12/12 e zero falhas/skips/todos, verificação de release, e `python -m pytest -q tests/wasm/test_webgpu_capability_worker.py` com oito casos e zero falhas, erros e skips. A conferência valida artefato e fonte exata, não substitui validação de build vivo posterior.

O caso nativo exerce a implementação sem ambiente injetado, observando um despacho, um submit, um map, leitura nativa dos quatro inteiros, descarte dos dois buffers e do device. A recusa de WebGPU é exercida também em navegador iniciado com WebGPU desabilitado; ausência de API por injeção, cancelamentos inicial e pendente, falha de concessão de device e limite insuficiente são testemunhas controladas no Worker. A perda de device é induzida por descarte de device real e espera de sua promessa nativa de perda; não é testemunha de reset de hardware espontâneo. Os 12 testes unitários exercitam adicionalmente timeout em concessão tardia (descarte posterior), scopes de erro, leitura corrompida, flag de fallback e cancelamento antes/depois da submissão. Emulação e fault injection não contam como execução GPU. As flags de software usadas no navegador demonstram funcionalidade, não desempenho físico; nenhuma temporização é qualificada.

Parecer F9: accepted

Revisor independente: F9 (peer distinto do produtor F7 e do autor do witness F9).
Commit SHA auditado: bc4f605d493cf4ed50fefb9fb4aa8f1d8c0f0a1e.
Data (UTC): 2026-12-23.

Aceite funcional estrito de capacidade privada I01. Não altera o motor utilizado na bancada, não libera seleção experimental nem Automático, não concede paridade de solver, cobertura de método, segurança numérica, ganho, memória física, aceite de WG-02 ou de COV/MAX/MOB. As demais etapas I02–I06 permanecem sujeitas a seus gates e evidência independente; nenhum registro histórico foi modificado. Integração somente após parecer independente e governança pós-status; preview depende do CI padrão/Pages.
