# MAX01 · Linha de base do Gauss–Newton da GPI convencional

Esta é a evidência do autor para a frente independente F9. Não é porte, candidatura automática, fechamento do COV15 ou aceite da extensão. Revisão de produto medida: `05311c667c6530a8749365913ca269b869257b47`, árvore `89da7c3e39aa1da95819f0b5e0d3a9b1d5bcd5a4`; a abertura documental `bf81288ba9f70c8f562fb8dde7aaa8edcdaab96d` não altera o código de execução. Build local fresco com 48 ativos: SHA-256 de manifesto `e9a65ee85ec66cde3ea25043e5c45e5f7e3ca5376f868a9fe32f2ed575b7f838`, Wasm `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`. Nenhum arquivo/lease pessoal é usado. Não evidenciamos uma nova implantação.

## Protocolo e controle de variáveis

- Seis DTOs caixa são idênticos, byte a byte após serialização canônica, aos inputs públicos de GPI convencional COV15: VANT 6×2 e cadeias acopladas 12×4/20×4, semente 9, 137 pontos de treino, 14 de validação, três atualizações, GN ±. Não redesenhar o VANT histórico maior nem medir VI/direto no MAX01.
- Quatro DTOs point 6×2 reproduzem o fixture de GPI/LQR aceito (quatro estados congelados, modo de execução MLP, semente 0, mesmas condições de partida/treino dentro de cada par). Cruzar valor terminal zero/quadrático e GN ±; a versão quadrática usa custo quadrático estruturado. É contraste de dois regimes, não uma ablação entre zero/quadrático com o mesmo custo. Cada comparação Python↔Rust, dentro de um regime, muda só o motor; não usar GPI 20×8 fora do contrato.
- Worker real local, Chromium headless e manifesto integral verificado por asset; CPU/hardware, versão de navegador e viewport ficam no bruto. Uma máquina/um ensaio por vez. Por perfil: dois braços frios em navegador/Worker novos (inicialização + carga separados), resp. aquecimento descartado, cinco pares quentes alternados AB/BA/AB/BA/AB. Manter frio fora das razões. O cronômetro de fluxo soma RPC treino **com bateria obrigatória embutida** e RPC do replay separado. Na tabela, “treino” e “replay” são apresentados em separado para não confundir custo da GPI com rediagnóstico. Tempos não são garantias.
- Exigir histórico de treino (incluindo candidatos GN aceitos e falhas), pesos, scores públicos e trajetória/ações/custos/chegada/permanência dentro das tolerâncias COV15, ramos discretos exatos. No estágio `gpi`: RK4 e MLP nativos e, para point, avaliação terminal nativa juntos. Com GN ligado, `python_gn_rk4_rows > 0`, sem contador GN completo nativo: Jacobiano/logits, amortecimento/solve, trust, line search e aceite continuam na referência host. O treino point embute diagnóstico Python (`not_dispatched_to_wasm`), ao passo que replay explícito point Rust é híbrido confirmado com RK4. Não somar diagnóstico como prova do GN.
- Oráculo independente `rust_max_gpi_gn_oracle`: em alvo terminal, (g=1+(u-u_*)^2), (Q=g/(1+g)), normalização (u=1+3v). (d r/dv=3(u-u_*)/sqrt{g}) para (r=sqrt{g}); escolher casos em que solução escalar amplamente excede raio 0,5 e examinar a sequência previsível de avaliação e backtracking. Sonda central e unilateral por projeção, empate mantém base e ambas sondas inviáveis mantêm ação sem aceitar salto. Não usa a implementação testada para criar expected.

## Reprodução e gate

```sh
# Rode a partir do checkout que contém este pacote já auditado.
audit="$(pwd -P)"
base="$(mktemp -d)"
out="$(mktemp -d)"
sha=05311c667c6530a8749365913ca269b869257b47
git worktree add --detach "$base" "$sha"
cp "$audit/tests/performance/rust_max_gpi_baseline.py" "$base/tests/performance/"
(
  cd "$base"
  npm --prefix web ci
  npm --prefix web run build
  CONTROLLAB_CHROMIUM=/caminho/do/chromium PYTHONPATH=.     python tests/performance/rust_max_gpi_baseline.py --source "$sha" --output "$out"
)
# O gate lê o corpus versionado e deve rodar no checkout da auditoria,
# não na revisão antiga sem o teste de corpus.
cd "$audit"
python -m pytest -q tests/oracles/test_rust_cov_base.py -k rust_max_gpi_gn_oracle
python -m pytest -q tests/performance/test_rust_cov_profiles.py -k rust_max_gpi_gn_baseline_artifacts
```

Use Chromium da versão registrada e o Python com as dependências de CI; o checkout antigo não traz o coletor, por isso a cópia acima vem do pacote auditado. Guarde a nova coleta em separado: não substitua o corpus versionado com as novas amostras de latência. O produtor exige a revisão medida e saída vazia; salva cada envelope antes do veredito e mantém falhas. O teste de corpus verifica inventário/digests, hash da entrada, manifesto/árvore, frio completo, pesos/traços/decisões, todos os pares AB/BA e escopo do GN no host. O gate não depende de atingir fator de velocidade. Os três canários prévios são de depuração e não integram a amostra.

## Resultados

50/50 pares quentes e 20/20 braços frios passaram a checagem do corpus: perfis, ordem executada, observado/procedência, exame de história e controles/traços. As razões abaixo são medianas dos cinco quocientes, não quociente das medianas. Frio é uma observação por motor (inicialização mais fluxo, sem conclusão de tendência).

| Perfil | Treino com bateria P→R (s) | Replay separado P→R (s) | Razão fluxo [IQR] | Frio P→R (s) | Sondas GN host (Rust pedido) |
| --- | --- | --- | --- | --- | --- |
| box-12d-gn-0 | 0.829 → 0.243 | 0.093 → 0.067 | 2.9997× [0.1079] | 7.533 → 7.150 | 0 |
| box-12d-gn-1 | 2.711 → 2.117 | 0.093 → 0.068 | 1.3006× [0.0223] | 10.365 → 9.508 | 2428 |
| box-20d-gn-0 | 1.213 → 0.340 | 0.124 → 0.084 | 3.2397× [0.4621] | 8.278 → 7.630 | 0 |
| box-20d-gn-1 | 3.778 → 2.983 | 0.129 → 0.084 | 1.2915× [0.0248] | 11.382 → 10.262 | 2485 |
| box-6d-gn-0 | 0.353 → 0.208 | 0.050 → 0.048 | 1.5706× [0.0408] | 7.822 → 7.508 | 0 |
| box-6d-gn-1 | 0.687 → 0.519 | 0.056 → 0.053 | 1.2893× [0.0155] | 7.665 → 7.441 | 704 |
| point-quadratic-gn-0 | 0.472 → 0.526 | 0.158 → 0.176 | 0.9242× [0.1309] | 7.536 → 8.047 | 0 |
| point-quadratic-gn-1 | 0.995 → 1.583 | 0.173 → 0.170 | 0.6658× [0.0506] | 8.321 → 9.313 | 860 |
| point-zero-gn-0 | 0.459 → 0.512 | 0.157 → 0.159 | 0.9167× [0.0502] | 7.772 → 9.776 | 0 |
| point-zero-gn-1 | 0.885 → 1.477 | 0.152 → 0.158 | 0.6211× [0.0293] | 8.956 → 9.060 | 923 |

O caso caixa 12D GN off ficou estritamente abaixo da meta de engenharia de 3×, apesar do arredondamento; não há falha numérica. No point, os perfis avaliados já eram híbridos e ficaram mais lentos que Python. A comparação não isola a causa do custo; o próximo pacote separará transições de stencils/candidatos e decisão/J/solve host. O fluxo curto não certifica controle ótimo, e a linha de base não promove nenhuma célula para Auto.

[Corpus público com índice SHA interno](evidence/FASE_13_MAX01.zip) · SHA-256 `5c65e333ad475d602a9bd027076678626afb4f287fdf01eecbac6560eabe73d6`. Identificadores efêmeros de RPC foram trocados por pseudônimos consistentes; a transformação é reversível localmente byte a byte (sem publicar o mapa), preservando os dados científicos, tempos, estados, decisões e hashes de entrada. Não houve resultado ou status removido.

## Rebase documental

O candidato parte de `104c6664ad5b8bbba60b818f1ae9f8ae731ae915`. O delta desde `bf81288` modifica apenas a apresentação de procedência e seu teste F8; os kernels, o despacho e os DTOs não mudaram. O manifesto/JS/Wasm no relatório são da execução real em `05311c6`; não alegamos que todos os bytes do bundle visual do novo pai coincidem, nem substituímos a fonte efetivamente medida.
