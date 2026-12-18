# WP-V2-P10-11-F9-CLOSE · Parecer F9

Fechamento da Fase 10 para a prévia 2.0, sem promover a linha estável.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | VI harmônica e refinamento D16 na bancada sem malha; ator e crítico independentes no ajuste, e perdas configuráveis por etapa. |
| 2. | O orçamento de pré-voo distingue professor e trajetórias; recusa nunca reduz épocas automaticamente. A paridade compara orçamento, estados e comandos. |
| 3. | Oito oráculos independentes e software-only aprovados antes do motor; cinco vínculos adicionais à produção. |
| 4. | Diferenciação corroborada em truncamento, contato zero/quadrático, violação e expectativa da perda estocástica; GN opcional corrigido em caixa assimétrica. |
| 5. | Pareceres de escopo WP10-02…10 assinados com o mesmo SHA imutável; nenhuma tolerância de legado alterada. |
| 6. | Comandos de aceite 02…10 aprovados na árvore f84a2d8c83fcb880687106a14ab3c19a6f84f080; 337 web, 1 skip explícito; 3 jornadas UI e 3 casos CPython↔Worker. CI A–G [50194389392](https://github.com/kozttah/ControlLab_Web/actions/runs/50194389392) integralmente aprovado na revisão de fechamento. Confirmados 1180/390 px em Chromium e Firefox e ambos os perfis RSS/PSS nos logs E/D. |
| 7. | Cargas legadas preservam GPI; a malha continua limitada a 1–5D. Refit mantém identidade e tensores do crítico e registra zero épocas do crítico. |
| 8. | Paridade real até 20×8 no perfil reduzido explícito; cancelamento não forja diagnóstico. Ensaio VANT 28/28 CPython, mesmos quatro inícios/sementes e GN desligado. |
| 9. | O ator D16 teve 5/8 permanências no tempo mínimo contra 6/8 de E/F, e 8/8 no quadrático. Isso é suporte para uma sugestão editável, não dominância, garantia, ou desempenho do perfil padrão. |
| 10. | Suplemento MD/PDF, README e relatório do ensaio documentam uso/limites; A [revisão da Wiki](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico/db8069fc4efa9aab2611152562ce60b7da86e9f5) exibe os rótulos publicados e explica o crítico congelado, a redução explícita e os limites do ensaio. |

## Publicação

O [publisher 50198705562](https://github.com/kozttah/ControlLab_Web/actions/runs/50198705562), job 154814254809, concluiu o deploy da revisão `5938618fb034bb78f2b43a3070c5bc2e71ae05f3`. A árvore `14bf7383c7c6d8e4b520badf663b2a7c3a3657f4` difere do código aceito em 02…10 (`027786bf7645395f82a9166638d875594f31c4e3`) só em dois testes. O seletor passou a exigir o rótulo exato do horizonte visível e o editor do ator oculto no integrador 1D. A coleta RSS/PSS passou a visar 25 ms durante a solução; preserva o mínimo de três observações, responsividade e teto de 2 GB. O job D original teve duas amostras válidas abaixo do teto e nenhum erro de leitura. Com a correção, seis repetições locais produziram 17–20 amostras, 39–48 ticks e pico RSS máximo de 1.053.274.112 B.

Verificação independente de URLs públicas:

- Prévia `5938618fb034bb78f2b43a3070c5bc2e71ae05f3`; SHA-256 do manifesto `d440b86005e917bf460f8d35e21b15ca1182dabd082dc2e74fb85b46225d1cba`.
- `app/main.js`: 2.289.012 bytes; SHA-256 `b808c8378c4c625596a5f07ebc994e3146f58d66b340600b35cc078c7e6a99d3`, conforme manifesto. Contém “VI harmônica + refinamento D16 (sugerido)”, “Ajustar só o ator (crítico congelado)” e “Restaurar configuração sugerida”.
- Estável `42a0811792c3f160f73b42e14dbf6de52f88e591`, SHA-256 do manifesto `2bc6a2f928f16cf415c0e199dc6795f98f42a57850e3e0d138eea0eef2991f4d`, sem alteração.
- Wiki: revisão renderizada e conferida `db8069fc4efa9aab2611152562ce60b7da86e9f5`.

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 5938618fb034bb78f2b43a3070c5bc2e71ae05f3.
- Data (UTC): 2026-12-18.
- Veredito F9: accepted.
