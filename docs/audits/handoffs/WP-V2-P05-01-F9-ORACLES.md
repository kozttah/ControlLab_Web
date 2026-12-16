# WP-V2-P05-01-F9-ORACLES · Parecer de referência

**Parecer F9: accepted exclusivamente para fixar os oráculos independentes.**
Base revisada: main 8adca3148c99004c1ca103a875ebb452721f82d4. Dependência
WP-V2-P04-06-F9-CLOSE aceita na fila. Não implica aceite de implementação,
paridade WASM, desempenho, convergência neural, estabilidade ou publicação.

## Referências fixadas antes da produção

- Fixture `tests/oracles/fixtures/meshless_reference.json` e SHA-256 adjacente.
  Todas as referências são racionais, não derivadas de código F1–F8.
  Comparações de referência são exatas; a fixture também fixa tolerâncias
  absolutas para a futura paridade em ponto flutuante.
- 6/12/20D com eixos congelados seccionais: casos incorporados em dimensões
  distintas, **não** evidência de aprendizado em plantas densamente acopladas.
- Melhoria pareada: x₁'=u, h=1/2, x₁=1/2, caixa assimétrica
  [-5/4, 1/2], candidatos [0,-1/2], alvo centrado em -1 com raio 1/20
  (nenhum sucessor válido dessa caixa cruza o alvo). O custo integrado é
  h(1+u²) e o valor cru do sucessor é (1+y₁)². A minimização escalar
  quadrática fornece comando -1 e escore harmônico 2/3. Sem refinamento,
  -1/2 e 35/51. A busca densa racional corrobora a solução analítica.
  A configuração sintética permite amortecimento nulo e limitações que
  admitam o passo até -1. Para refinamentos limitados pelo perfil,
  conferir admissibilidade, redução real e preservação do candidato-base;
  não exigir aterrissar exatamente no ótimo com iterações truncadas.
- Transporte: referência converte (g+V)/(1+g+V), sem repetir a fórmula do
  backend. Alvo absorvente não anula o custo da última transição. Sucessor fora
  do domínio não concorre na minimização.
- Caso acoplado não linear x₁'=x₂², x₂'=u: solução polinomial exata,
  y₁=43/96, y₂=3/4 e custo por quadratura de pontas 25465/36864.
  Esta fixture distingue quadratura de pontas de custo inicial ou integral
  exata. É exemplo no qual RK4 também integra a dinâmica exatamente.
- Diagnóstico: chegada + permanência, saída + retorno, saída sem retorno
  dentro da janela, violação de domínio e prazo sem chegada. Usa a mesma
  política determinística antes/depois da entrada. As contagens são de
  contatos amostrados; não inferir duração contínua delas. O custo de chegada
  é o tempo de entrada, sem acumular a janela posterior.

## Verificação e escopo faltante

`python -m pytest -q tests/oracles/test_meshless_reference.py`:
**25 passed** em CPython. Os testes dependem apenas de pytest e biblioteca
padrão; não importam solver, não acrescentam API ou dependências de produção,
não alteram outras fixtures/limiares, nem políticas de execução. SHA verificado.
O código de referência é exclusivo dos testes. Mudanças limitadas à fixture,
seu digest, o teste e este handoff; sem mudanças em UI, segurança, persistência
ou preview. A fase não está pronta para usuário.

Pendentes para os WPs produtores/fechamento F9: executar paridade contra
esses oráculos, validar máscara de estágios e todos os códigos de erro,
medir GN ligado/desligado por sementes pareadas em exemplos de treinamento
real, validar recusa de dimensões 5/21 no modo sem malha, orçamento, Worker,
cancelamento e reabertura em navegador; incluir um caso genuinamente
acoplado de dimensão alta. Os oráculos acima testam aritmética e semântica,
não qualidade estatística de redes treinadas. Nenhuma produção ou publicação
foi executada nesta entrega.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Não há nova API nem contrato de consumo neste WP; valores racionais e tolerâncias congelados para F1/F6 e validação posterior de F7/F8. |
| 2. | A fixture inclui motivo de parada, primeira chegada, custo, saídas, retornos e conclusão para sucesso e falhas; a procedência analítica e o digest estão documentados acima. |
| 3. | Derivações fechadas e tolerâncias fixadas antes da implementação; 25 testes analíticos. |
| 4. | Frações, derivadas fechadas e busca densa racional; nenhum import de módulo produtor ou dado gerado pelo solver. |
| 5. | Quatro arquivos em fixtures, oráculos e handoff autorizados; nenhuma alteração de fixture preexistente, tolerância, mock ou módulo produtor. |
| 6. | Referência executada no CPython; Pyodide não faz parte deste WP de congelamento, e sua paridade será verificada no WP-V2-P05-09-F9-CLOSE. |
| 7. | Não há alteração de schema ou de persistência; a fixture independente carrega versão 1 e digest. |
| 8. | Comando normativo e resultado 25 passed registrados acima; artefatos racionais e SHA-256 versionáveis. Não houve benchmark de produto neste WP. |
| 9. | Não há alteração de interface ou anúncio; F8 deve identificar o modo como aproximado e F9 auditará a prévia. |
| 10. | Limites dos oráculos documentados acima; paridade, desempenho e diagnósticos de falha estão atribuídos na fila aos WPs dependentes, incluindo o fechamento F9. |

## 5. Registro da revisão

- Revisor independente: F9 (oráculos prévios às frentes produtoras).
- Commit SHA auditado: 8adca3148c99004c1ca103a875ebb452721f82d4 (base da fila e do Documento Diretor; arquivos novos identificados no handoff).
- Data (UTC): 2026-12-16.
- Veredito F9: accepted.
