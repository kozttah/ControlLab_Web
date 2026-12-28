# RVB06 — Registro independente F9, tentativa A2 (ND)

**Parecer: ND — não qualificado.** O WP-P13-WG-RVB06-F9-RB-SHORT permanece PENDING. A única repetição autorizada para melhorar o diagnóstico revelou um defeito sintático no shader residente; não é um handoff de aceite. Nenhum reteste foi disparado.

## Identidade e evidência

- Commit A2: `2056a6592f72d599dadb051d44a49d19a523a7cb`; árvore `d1e77874fc8126a3849a2df305a57e54a0ab7127`; manifesto `8e748d0afc10d182dd038287cd784057e4471dad8784d5f598085e43f38105ac`. Oito pin deltas reversíveis para A1, 265 demais pins intactos, 273 paths, 18 reversões históricas e fonte produtora preservada.
- Run [52328060246](https://github.com/kozttah/ControlLab_Web/actions/runs/52328060246), tentativa1, job161839662384. Conclusão failure no comando literal-browser (rc1). Etapas anteriores concluíram sem interrupção.
- Artefato 18064231283, ZIP2046 B, SHA256 `b71991a4659fca9a8bfb5583705766ce8dbc4a9399f203a5176e10c6f6c7f61d`; exatamente dois arquivos, receipt.json3732 B SHA256 `f2b89bc2d5a0476809a31a99233fa29809e8244b96d28f76d5189f6dcf64eec4`, status.json59 B SHA256 `a7b79833ca6a1cff75901100e364123d4dffa1a3a35d85758d95491bb51b0c16`. Identidade, SHA e conteúdo conferidos independentemente.
- Receipt A2: `stage=canaries, success=false`, `failure.disposition=ND, label=canary_diagnostic`; diagnóstico enumerado `cell=zero, stage=shader_compile, entry=actor_rb_decide, check=canary_compile`. Sem registros canary_partial, resultados de treino ou negativos. Não houve minibatch certificado.
- Checker congelado executado no checkout exato com PYTHONPATH incluindo a raiz e o diretório do gate: "RB short independent F9 disposition ND", saída1, identidade e reversões verificadas. Nota de portabilidade: na cópia local não instalada, sem PYTHONPATH, o checker standalone importa canaries.py e falha ao resolver control_lab; averiguar ambiente do futuro comando literal, sem alterar esta tentativa.
- Totais: 0/3 canários certificados; 0/8 células positivas; 0/384 minibatches positivos; 0/3 negativos. A falha ocorreu na compilação do primeiro canário, antes da primeira execução em lote. Não se conclui desempenho, qualidade da política ou falha do algoritmo matemático.

## Causa sintática por inspeção normativa

Geração offline do shader exacto `prepareActorRBShaders(true,90).actor_rb_decide` no checkout congelado, SHA256 `ef9d34a20265703af96201089d37e91448988c0e8834c7deb8de967a4b6387f7`. Linha24:

```wgsl
... && (mode!=1u||rl==0.&&rn==0.);
```

A gramática normativa de [WGSL §8.19 e relação de precedência §8.20](https://www.w3.org/TR/WGSL/#operator-precedence-associativity) exige explicitar a associação entre os operadores de curto circuito OR e AND por parênteses. A subexpressão acima mistura ambos no mesmo nível sintático, exatamente no entrypoint cujo diagnóstico nativo apontou falha de compilação. Correção mínima proposta, preservando o sentido lógico pretendido, sem relaxar a condição B-only:

```wgsl
... && (mode!=1u||(rl==0.&&rn==0.));
```

A varredura offline dos dez shaders gerados do ator, buscando ambos os operadores no mesmo grupo delimitado, encontrou exclusivamente a ocorrência acima. Isso é uma inspeção direcionada da gramática, não uma prova de compilabilidade integral. O coordenador autorizou a tentativa local de obter apenas compilation-info deste shader, sem pipeline, buffers, despacho, fixtures ou treino. A resolução local de Chromium falhou antes de iniciar o navegador: o wrapper `/usr/bin/chromium` apontava para binário ausente (`/usr/lib/chromium/chromium not found`). Portanto **não foi realizada compilação local** nem há mensagem verbatim do compilador. A conclusão combina a etiqueta real de compilação A2 com a infração normativa do código exato.

## Decisão

A1 permanece ND e A2 também. Proposta de correção exclusivamente sintática pela frente responsável, incluindo teste offline contra associação AND/OR inválida; revalidação estrutural e verificação independente das alterações, novo pré-registro e nova autorização específica antes de eventual gate. Não tocar nos aceites anteriores, matemática, condições, fixtures, tolerâncias, alvo, roster ou limites de execução. Não alterar outras frentes. A2 é o término desta autorização de uma repetição; sem novo run automático.

Somente código sintético do projeto, hashes e metadados de CI constam neste relatório. Nenhum resultado de celular, hardware pessoal, dado bruto privado, benchmark físico, qualidade R80, produção ou decisão Automático.
