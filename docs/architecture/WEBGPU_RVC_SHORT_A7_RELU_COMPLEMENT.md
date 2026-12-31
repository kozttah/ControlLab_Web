# RVC07 — pré-registro complementar de sensibilidade numérica da ReLU

**Proposta científica prospectiva F6, revisada independentemente pela F9 (GO conceitual condicionado).** Não autoriza execução, não é aceite formal. A6 (run 52880719081) permanece ND: houve desacordo das referências antes da comparação da máscara usada pela GPU. O recibo agregado não permite afirmar que a ativação discrepante era próxima de zero.

## Escopo
Somente Q01, seed 0, C-audit, custo unitário, alvo em caixa, H16, 40 atualizações do crítico, duas épocas de 24 minibatches, crítico congelado. Preservar sementes, amostras, ordem, modelo, algoritmo, tolerâncias, recursos, limites, pins e condições de aceite originais. Não executar novamente a bateria ampla, não tocar EPI, stable, produto ou seleção Automático. A implementação será aditiva; os registros históricos não serão modificados.

## Separação das referências
Alinhar a visita por origem/passos antes de toda comparação. Sejam A = raw64 no estado e ação reais registrados em FP32, promovidos exatamente; B = represented64 nesse mesmo ponto; O = ordered32 no mesmo ponto; T = raw64 na trajetória independente FP64. A/B isola representação do descritor, A/O evidencia aritmética, A/T inclui a diferença acumulada de estado e ação. T nunca será substituída pela trajetória GPU. Continuam exigidas as identidades discretas de origem, passo, visitas, validade, terminal, paradas e admissibilidade, e todas as tolerâncias existentes de estado, ação, sucessor, score, derivadas, gradiente e Adam. Somente visitas válidas e não terminais participam.

## Envoltória numérica bilateral
Em cada desacordo A/B ou A/T, recomputar literalmente no oráculo v o endpoint RK4 y^v, a normalização arredondada zhat^v e as pré-ativações hhat^v,khat^v. O centro provém do endpoint do oráculo A, não da saída do Worker. Confirmar pesos e vieses idênticos (bits FP32 promovidos exatamente). Em aritmética racional exata dos números binários armazenados, ou intervalos com arredondamento dirigido, definir:

- z^v = (y^v-c^v)/s^v, com s^v>0; delta_z^v = |z^v-z^A|; e_z^v = |zhat^v-z^v|.
- H* = b0+W0^T z^A; K* = b1+W1^T ReLU(H*), exatos.
- u = 2^(-p), p=53 ou 24. gamma_m = m u/(1-m u).
- r1_j^v = gamma_12 (|b0_j|+sum_i |W0_ij zhat_i^v|).
- r2_j^v = gamma_28 (|b1_j|+sum_i |W1_ij ReLU(hhat_i^v)|).
- E1^v = |W0|^T(delta_z^v+e_z^v)+r1^v; E2^v = |W1|^T E1^v+r2^v.

A acumulação ordenada inicia no viés e tem seis/quatorze pares multiplicação-soma. Verificar as hipóteses de arredondamento e as inclusões |hhat^v-H*|<=E1^v, |khat^v-K*|<=E2^v; não ajustar E a posteriori pelo erro observado. Operações não finitas, subnormais não certificados/FTZ, overflow, normalização ou intermediários não reprodutíveis resultam em ND. Zeros exatos são permitidos pela aritmética. Este envelope é condicionado aos endpoints recomputados e verificados: não é prova global de erro RK4, libm ou WGSL.

Para cada comparação separada A/v (v=B,T), construir I=H* ou K* ± max(E_A,E_v) coordenada a coordenada. O não amplia o envelope A/B ou A/T. Fora de intervalo que contém zero, os sinais devem ser idênticos. Em desacordo efetivo, exigir que o intervalo contenha zero, largura <= 1e-4 e magnitudes dos valores observados na coordenada <= 1e-4. O teto prospectivo limita incerteza excessiva; o guard histórico não é certificado universal. Se pré-ativação central for matematicamente zero e houver desacordo, classificar como ND neste complemento (sem resolvedor de derivadas direcionais). Caso original sem desacordo conserva a convenção >0, inclusive zeros inativos. Envelope insuficiente ou hipóteses não confirmadas: ND, jamais PASS.

## Máscaras e derivadas
A máscara GPU efetivamente utilizada continua exatamente A, inclusive C_used_mask, C_DS_sign, C_DS_magnitude (1e-9), C_ordinary_mask, C_far_mask, C_guard_margin e guard original. Não escolher bits ou máscaras para melhorar erro após observar resultados. Máscaras completas observadas são testemunhos separados; não são convexificadas ou combinadas. Sem alegação de subgradiente de Clarke ou equivalência global; casos de kink exato discrepante permanecem ND.

Manter VJP condicional A, local, trajetórias, score, perdas, gradientes, combinação, stock C, momentos, variâncias, pesos, Adam, relógio, contagens, trajetória fonte e critérios de qualidade, nos limites originais (FP32 atol 1e-5/rtol 1e-4; FP64 1e-10/1e-8, demais tolerâncias específicas intactas). Incompatibilidade entre referências permanece ND; violação nativa em referência elegível é changes_requested. Nenhum relaxamento de tolerância de gradiente.

## Resultado prospectivo e evidência
PASS-COMPLEMENTAR: as duas épocas, 48 minibatches, verificadas integralmente; todo desacordo certificado pelas condições acima; máscara A exata e demais checks originais satisfeitos. Ausência de desacordo só pode ser relatada para a nova avaliação. ND: evidência insuficiente, incompatibilidade das referências, envelope excessivo, zero exato discrepante, trajetória inelegível, hipótese aritmética não comprovada ou infraestrutura inconclusiva. FAIL: discrepância de implementação com referência elegível ou violação de invariantes. A6 não é reclassificada; aceite integral RVC07, desempenho físico e Automático ficam fora do escopo.

Recibo sanitizado até 1 MiB: índices sintéticos (época, minibatch, origem, passo, camada, unidade), contagens A/B, A/T, A/O, máximos de margens/intervalos, classificação, erros máximos VJP/gradientes/Adam, integridade e qualidade. Nunca publicar pesos, estados, ações, arranjos brutos, dados pessoais ou spool; sem feedback ao Worker.

## Antes de qualquer execução
Testar localmente: caso liso; cancelamento racional z_A=1+2^-26, z_B=1-2^-26, z_O=1, W=1 e b=-1 (sinais +,-,0; E_A~4.44e-16, E_B~2.98e-8, E_O~2.83e-7); sinal discrepante longe de zero ou envelope largo; máscara GPU, DS, du, gradiente/Adam/clock adulterados; origem/step/stop/terminal e trajetória corrompidos; h=(z,-z) admite padrões observados (1,0)/(0,1), não (1,1); zero central discordante, subnormal não certificado, NaN/Inf e envelope inválido. Usar snapshots históricos disponíveis sem fabricar evidência nativa; preserve verificadores e critérios originais. A F6 verificou a aritmética dos pequenos exemplos. A F9 aprovou o conceito com as condições acima, não a implementação ou execução. Necessária revisão independente da implementação específica antes de autorização para uma avaliação isolada.

## Implementação do candidato (F7)

A camada aditiva verifica, por frações exatas, o intervalo para as comparações A/B e A/T separadamente: O tem contagem e verificação de enlocus próprias, mas não amplia o envelope bilateral. A rotina de normalização e cada produto/acumulação dense são reproduzidos em dtype nativo, e confrontados com as saídas do oráculo existente; valores e resultados exatos subnormais não certificados são recusados. As quatro avaliações são locais ao auditor. O critério `>0` da máscara A e todos os demais comparadores continuam literais; uma divergência pareada das referências já incompatíveis (A passa sobre a mesma evidência nativa e o seu valor não satisfaz a comparação à outra referência) é ND, nunca aceite. Um erro nas comparações nativas condicionais permanece changes_requested. A reconstrução de Adam e o comparador independente stock não são relaxados.

O executor usa a única célula 0-C-audit, preserva A4/A5/A6 e o verificador histórico de cada célula. O novo verificador de recibo exige 48 tentativas auditadas, identidade do código/fonte e suas duas épocas, e conta/sanitiza os intervalos. Não afirma aceite dos pares lean/audit, faults ou roster de RVC07. Os dados intermediários não são artefatos, nem saem da verificação privada. O envio futuro de um workflow manual depende de autorização explícita. Não qualifica hardware, desempenho, Auto ou produção.
