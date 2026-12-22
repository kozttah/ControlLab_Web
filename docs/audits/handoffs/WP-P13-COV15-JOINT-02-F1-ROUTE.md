# Handoff — WP-P13-COV15-JOINT-02-F1-ROUTE

## Escopo

Integração F1 privada da VI harmônica conjunta com LQR terminal e do refinamento externo com diagnóstico enumerativo. A chamada única de treino conjunto é identificada por phase ausente e ausência de pesos externos, marcadores privados e capacidades efetivas; refit usa snapshot assinado, distinto do crítico isolado e do legado com pesos e phase ausente. PREPARE permanece conservador. Python, Automático e perfis incompatíveis preservam a rota histórica. Forçado Rust exige prova do método principal, crítico e ator conforme termos ativos, LQR terminal onde aplicável, e recusa publicação de pesos/política em cancelamento ou prova nativa inválida. A enumeração não converte a MLP em outra técnica de treino: é seleção da ação no diagnóstico, que permanece Python.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | F1 | Uma RPC conjunta, capability privada versionada, snapshot externo assinado, sem DTO público novo. | CONFORME |
| 2 | Proveniência | CPython/RPC | Rótulos, flags booleanos e contadores principais por estágio reconciliados com totais; não se credita terminal/diagnóstico isolado. | CONFORME |
| 3 | Oráculo | F1/F9 | Matriz 162 (108 positivos, 54 negativos) e 19 testemunhas adicionais; casos reais envolvendo R/E/D/RBCDE, custo simbólico e LQR. | CONFORME |
| 4 | Paridade | Nativo/RPC | Inícios fora do elipsoide resolvido, enumeração efetiva, treino original e crítico congelado preservados; tolerâncias originais. | CONFORME |
| 5 | Ownership | F1 | Somente optimal_kernel_dispatch.py, rpc_meshless.py, teste dedicado e handoff. | CONFORME |
| 6 | Gates | F1/F9 | Governança 358/33/385, formatação, Rust10/10 e build release, 84/84 regressões, lista exata181/181 sem falhas/skip/erro. | CONFORME |
| 7 | Schema | Preservado | PREPARE conservador, versão/capacidade estritas em TRAIN, seleção Automático e rotas incompatíveis mantidas. | CONFORME |
| 8 | Artefatos | Nativo | Patch V2, três postimages e commit remoto exatos, log e JUnit verificados. | CONFORME |
| 9 | Desempenho | N/A | Sem Worker real, benchmark, promoção do Automático ou encerramento de fase. | N/A |
| 10 | Falhas/recuperação | F1 | Negativas capability ausente/parcial, versão, cancelamento, auxiliares isolados, contadores impossíveis, diagnóstico não creditado; sem publicar política/pesos inválidos. | CONFORME |

## Evidência e parecer

A primeira revisão independente detectou que a prova de execução aceitava contadores VJP impossíveis mesmo mantendo o total global coerente. A V2 delimita contadores nativos conhecidos pela etapa, termos ativos, quantidades de callbacks e limites físicos comprovados. A retenção de RK4 é opcional em lotes maiores; a ordem válida é saved≤VJP≤VI≤domain, não o contrário. VJP/rejeitados e composição harmônica opcional respeitam as contagens das avaliações; VI/score/visitas C e termos D/E seguem as semânticas reais. A F9 verificou o caso nativo RBCDE e rejeitou contadores fabricados, desconhecidos e provas incompatíveis; composição opcional com callback real continua válida e ausência de callback é recusada. Casos adicionais nativos joint-enum simbólico-zero R, refit-enum unitário-zero E e joint actor quadrático-quadrático D passaram. Não se confunde telemetria física bridge com prova científica por etapa.

Patch V2 8ed01e91c6933f6a4b8c6ba45a4b81220b084beb3278c2684a8076da95d2f3b3. Postimages SHA-256: optimal_kernel_dispatch.py a5c1cd81339bfb3a7e11bd21b9df9680c4239346b2477d425a86cb7511bf96ad; rpc_meshless.py 77f3dd1772647d2525e66ef6ac8b345edf2eabc6931566dad91824cbe60e7671; teste F1 c19a7afa289af2e53b86e78ecdf2f28c842fb3aa731326874347bb8a036c0f3d. Objeto científico 46a957754dbf8492a050ab2af94a8b9caa566da4, árvore 40a1de87fb9a84752bfb1738f53be80b54d69528, pai 61fb3db3f4331295e4675e6fb6d7f47d2f626915. Literal de aceite SHA256 a6ba74202766d1c8d4f92ff2cd621adbaf93f49ac41d70d3795901cc18f8fac5. Execução final rc0, 84 regressões em 69,25 s; 181 testes em 241,79 s, JUnit 26.271 bytes SHA256 7e4d9f670897b3eec9cef2b77c2d4ad27bf40a43c04521726c5ad3ffa781d171, log privado SHA256 2afd21655f1a7baa3a5010b06218b5b9a53395e5ca346ffcd93d43bb3e508cb5. Nenhum array, parâmetro, política ou trajetória bruta publicado.

Parecer F9: accepted exclusivamente no escopo científico CPython/Rust nativo via RPC, 2026-12-22 UTC. JOINT03/04 e ADAPT02 permanecem pendentes; sem aceite real Worker, desempenho, Automático, stable ou fechamento COV15/MAX20.
