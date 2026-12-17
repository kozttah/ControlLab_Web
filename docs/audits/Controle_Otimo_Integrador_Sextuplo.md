# Diagnóstico do integrador sêxtuplo sem malha

Usamos a cadeia acoplada ẋ₁=x₂, …, ẋ₅=x₆, ẋ₆=u, estados e comando em [−1,1], alvo [−0,1; 0,1] em cada coordenada e custo de tempo mínimo. Passo de comando 0,2 s, um subpasso RK4 no treino, quatro na avaliação, 3.072 pontos de treino, 512 de validação, 64 atualizações, prazo de diagnóstico 12 s e janela de 1 s. O ensaio é representativo do relato, não uma reprodução da configuração particular do usuário. O código do motor e do contrato nesse ensaio é o da prévia 64bd86de42dd1a6afa3f4a76255df5191ef2f643.

| Partida (coordenadas não informadas são zero) | Menor primeiro contato amostrado pelo LP | Ator, GN desligado, semente 0 | Ator, GN ligado, semente 0 |
|---|---:|---|---|
| x₁=0,5 | 4,4 s | Saiu do domínio | Saiu do domínio |
| x₂=0,3 | 5,6 s | Saiu do domínio | Saiu do domínio |
| x₆=0,3 | 0,2 s | Saiu do domínio | Chegou em 0,4 s e permaneceu |
| x₁=0,2; x₆=0,1 | 3,0 s | Saiu do domínio | Saiu do domínio |

A semente 17, também com GN desligado, repetiu 0/4 chegadas, todas por saída do domínio. Com a semente 0 e GN desligado, os quatro primeiros comandos ficaram entre −0,044 e 0,027 na faixa [−1,1]. Um LQR saturado chegou nas quatro partidas em 5,8, 7,2, 0,4 e 4,8 s, respectivamente; permaneceu sem sair do alvo na janela em três. A referência LP usa transição exata para comando constante e impõe as restrições nos instantes amostrados, não certifica o trajeto entre amostras. O LQR é só um comparador, não o ótimo restrito.

**Interpretação.** Mesmo com ZOH exato, o efeito do comando sobre x₁ em um passo é h⁶/6!, apenas 8,89×10⁻⁸ para h=0,2 s. O RK4 de um subpasso não representa diretamente esse termo em um passo. Para chegar, a política precisa preparar coordenadas intermediárias ao longo de muitos passos. Na validação sem GN a discrepância média quadrática em raiz entre ator e professor ficou em cerca de 0,017 e 0,012 em unidades de comando, respectivamente nas duas sementes. Isso é compatível com um ator reproduzindo ações fracas do próprio professor; não identifica exclusivamente a causa nem demonstra que uma rede maior resolva. Aumentar o passo para 0,5 s ainda deu 0/4; propor 3 ou 9 comandos fixos adicionais no treino deu 1/4, só no caso mais imediato. Nenhuma dessas ablações muda a bancada publicada.

## Reprodução

- Abra a [configuração do integrador (.ctrlab)](./examples/integrador_sextuplo_6d.ctrlab) no ControlLab Web. Ela não contém pesos.
- Na raiz do repositório com as dependências Python instaladas: `OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python docs/audits/examples/integrador_sextuplo_6d.py`. Use `--seed 17` ou `--gn` para as duas outras rodadas e `--oracle-only` para calcular só a referência LP.
