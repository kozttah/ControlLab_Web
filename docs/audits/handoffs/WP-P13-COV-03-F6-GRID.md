# Parecer F9 · WP-P13-COV-03-F6-GRID

O escopo é a interface interna para injetar transporte e Howard da malha uniforme. Este pacote não conecta o Worker, não mede aceleração no navegador e não habilita o caminho adaptativo.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Injeção em build_transport e solve_policy via callbacks internos; referência nativa e caminhos Python preservados. |
| 2 | Após falha de Picard, Auto registra tentativa e só contabiliza transporte Python se a tabela existir; Rust injetado forçado não tenta Python. |
| 3 | Grade uniforme, múltiplas entradas, máscaras, custos, política e resíduo comparados com a referência. |
| 4 | F9 reconstruiu bibliotecas nativa e Wasm e reproduziu os contraexemplos em checkout isolado. |
| 5 | Arquivos operacionais restritos à frente F6 e a testes unitários próprios. |
| 6 | Cargo 10/10, builds release nativo e Wasm, 16/16 testes Python do gate; navegador de produção fica no WP04. |
| 7 | ABI uniforme sem alteração de assinatura; erros de avaliação ativos têm código negativo distinto da saída do domínio. |
| 8 | Nós ativos singulares falham, nós absorventes preservam paridade, retorno Howard inconsistente é rejeitado. |
| 9 | Resíduo revalidado no problema discreto; sem alegação de certificado contínuo ou ganho de desempenho. |
| 10 | Transporte adaptativo advance ainda não distingue erros de avaliação de saída do domínio; não o promover até COV-05/06. |

## 5. Revisão independente

- Revisor independente: F9, separado do autor F6.
- Commit SHA auditado: f260bcf72040bafec5e2d2c14ce12d004f0de442; árvore 4276543f4331e7f4f679a2da6cc2f81760530fe3 idêntica à de c056b6d475d6889164e5b1ae0f99ce5c4cd109b5.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted no escopo interno uniforme e Howard.
