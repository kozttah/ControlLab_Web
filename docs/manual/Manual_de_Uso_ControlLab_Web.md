# Manual de Uso Ilustrado — ControlLab Web

**Edição de dezembro de 2026 · Fase 11 · versão beta**

Bem-vindo ao **ControlLab Web**, uma bancada científica integrada de modelagem, identificação, análise clássica/multivariável, controle nebuloso Takagi–Sugeno e síntese convexa via Desigualdades Matriciais Lineares (**LMIs / SDPs**) que executa **100% localmente no navegador** sobre **WebAssembly (`Pyodide`)**, sem necessidade de instalar Python ou servidores externos na máquina do usuário.

> **Versão para impressão e compartilhamento:** baixe também a edição editorial em **[PDF Diagramado A4 (`Manual_de_Uso_ControlLab_Web.pdf`)](./Manual_de_Uso_ControlLab_Web.pdf)**.

---

## Percursos de laboratório

| Objetivo | Percurso |
| --- | --- |
| Projetar a partir de dados | Comece na **Aba 1**, registre um modelo validado no **Workspace** e abra a análise na **Aba 2**, na **Aba 3** ou na **Aba 4**. |
| Comparar inferência fuzzy com ajuste por dados | Na **Aba 5**, edite as regras, avalie a superfície de controle e treine um ANFIS a partir de um CSV com uma ou mais saídas. |
| Controlar uma planta não linear | Derive o modelo TS na **Aba 6**, projete o PDC na **Aba 7** e simule o script exportado no **PathSim**. Para malhas lineares ou com saturação compatível, use o arquivo **.pvm** no **PathView**. |

---

## 1. Visão Geral da Interface, Barra Superior e Workspace Dock

Ao abrir o **ControlLab Web** ([https://kozttah.github.io/ControlLab_Web/](https://kozttah.github.io/ControlLab_Web/)), o indicador verde no canto superior esquerdo confirma que o motor científico **Pyodide / WebAssembly** está carregado localmente (inclusive operando offline via *Service Worker* após o primeiro acesso).

A bancada organiza-se em três regiões permanentes:
1. **Barra Superior Global:**
   - Nome editável do projeto e contador de revisões imutáveis;
   - **`Abrir .ctrlab`** e **`Salvar .ctrlab`**: persistência completa do projeto em arquivo ZIP auditado com somas SHA-256 (modelos, controladores, datasets, receitas TS e condições LMI);
   - **`Exportar .pvm`**: exportação direta de malhas lineares/com saturação para o editor visual **PathView `0.21.0`**;
   - **`Workspace`** e **`Inspetor R-27`**: abrem/recolhem a gaveta lateral de objetos e o inspetor de proveniência numérica;
   - Seletor de **casas decimais** e alternador de contraste acessível (**WCAG 2.2 AA / AAA**).
2. **Barra das 7 Abas de Projeto:** organiza o fluxo completo desde dados experimentais até síntese robusta por LMIs.
3. **Gaveta Lateral `Workspace` (Princípio *Workspace-First* — `ADR-014`):** centraliza todas as séries temporais, plantas (`TransferFunction`, `StateSpace`, politopos incertos, modelos `TSStateSpace`) e controladores projetados. Clicando em **`+ Novo`**, você cria ou edita qualquer sistema em um único lugar e o envia em 1 clique (`→ SISO`, `→ SS/LQR`, `→ LMIs`) para qualquer aba.

![Visão geral da bancada ControlLab Web com motor Pyodide pronto, as 7 abas e o Workspace Dock lateral](./assets/01_overview_workspace_dock.png)

![Modal centralizado + Novo Objeto do Workspace Dock com suporte a funções de transferência, espaço de estados generalizado, politopos, modelos TS e CSV](./assets/02_workspace_new_system_modal.png)

---

## 2. Aba 1 — Identificação de Sistemas (`ARX`, `OE` e Subespaços `MOESP` / `N4SID`)

A **Aba 1 (`1. Identificação de Sistemas`)** conduz a modelagem orientada a dados em 3 etapas:
1. **Carga e Particionamento:** importe um arquivo `.csv` próprio ou carregue benchmarks PRBS prontos, separando conjuntos de **Treino** e **Validação (*Holdout*)** e inspecionando a condição de **Excitação Persistente (`PE`)** e posto numérico.
2. **Estimação Paramétrica ou por Subespaços:** ajuste modelos **`ARX(na, nb, nk)`** (via fatoração QR/SVD sem equações normais mal-condicionadas), **Output-Error (`OE`)** ou métodos de subespaços **`MOESP` / `N4SID`**.
3. **Validação Cruzada e Promoção:** compare simultaneamente **Previsão 1-Passo** vs. **Simulação Livre** (`FIT%`, `RMSE`) e verifique a brancura dos resíduos ($R_{ee}(\tau)$) e descorrelação entrada-resíduo ($R_{ue}(\tau)$) contra as bandas de confiança de 95% e 99%. Quando aprovado, envie o modelo identificado diretamente para as abas **SISO** ou **Espaço de Estados / LQR**.

![Aba 1 — Identificação ARX com simulação livre sobre holdout e diagnóstico estatístico de resíduos com bandas de 95% e 99%](./assets/03_tab1_identification_arx.png)

---

## 3. Aba 2 — Frequência SISO e critério de Nyquist

Selecione uma planta contínua ou discreta no **Workspace**. Na Aba 2, configure o compensador $C(s)$ ou $C(z)$ por numerador e denominador ou por polos, zeros e ganho. **Atualizar 4 Gráficos SISO (Bode / Nyquist / LR / Degrau)** reúne Bode, Nyquist, Lugar das Raízes e resposta ao degrau. Em **Avaliar Bode / Nyquist / Margens**, ajuste a faixa de frequência e consulte as margens disponíveis.

- **Nyquist.** Os eixos mostram a resposta de malha aberta $L(j\omega)$ ou $L(e^{j\omega T_s})$, em rad/s. A linha contínua percorre a faixa exibida. Os trechos pontilhados completam o contorno e a legenda identifica as indentações para desviar de polos na fronteira. Em tempo discreto, a volta completa termina em $\omega=\pi/T_s$, no mesmo ponto do plano $z$ em que começa $(z=-1)$.
- **Inspeção.** Clique sobre a curva para ler a frequência, a distância até $-1$ e o módulo da sensibilidade $1/|1+L|$ naquele ponto. Quando disponíveis, o gráfico anota as margens de ganho e fase.
- **Contagem.** Em realimentação negativa, $P$ conta os polos instáveis de malha aberta, $N$ conta as voltas líquidas em torno de $-1$ com sentido horário positivo e $Z=P+N$ conta os polos instáveis de malha fechada. Uma passagem pelo ponto crítico torna a contagem inconclusiva. Leia o motivo indicado no cartão de diagnóstico, especialmente em casos de fronteira, atraso exato ou cancelamento.
- **Lugar das Raízes.** O gráfico discreto mostra o círculo unitário, centrado e com a mesma escala nos dois eixos do plano $z$. As regiões de segunda ordem são guias heurísticos. Confirme a resposta no tempo depois de escolher o ganho.

### Ensaio contínuo com duas voltas horárias

Crie uma função de transferência contínua no Workspace com numerador $[-2,\,2]$ e denominador $[1,\,1,\,0]$. Com compensador e ganho unitários, a malha tem $L(s)=2(1-s)/(s(s+1))$. Calcule os gráficos e procure a indentação do polo na origem. O polinômio de malha fechada é $s^2-s+2$. Seus dois polos estão no semiplano direito, em concordância com $P=0$, $N=2$, $Z=2$. Se o traçado indicar recorte visual, a contagem exibida ainda usa o contorno completo.

![Quatro gráficos SISO para o integrador com zero de fase não mínima. O cartão Nyquist indica duas voltas horárias e dois polos instáveis de malha fechada.](./assets/04_tab2_siso_frequency.png)

### Ensaio discreto com polo de malha aberta na fronteira

Crie uma função discreta com numerador $[0.5]$ e denominador $[1,\,-1]$, em ordem decrescente de $z$, e use $T_s=0.2$ s. Use compensador e ganho unitários. A imagem de Nyquist de $L(z)=0.5/(z-1)$ tem um desvio no polo $z=1$ e o diagnóstico indica $P=N=Z=0$. Em **Parâmetros do Lugar das Raízes**, ajuste **K máx** para 3 e clique em **Avaliar Lugar das Raízes**. O círculo unitário permite conferir que o polo de malha fechada $z=0.5$ fica no interior do disco.

![Nyquist discreto com indentação, trechos que completam o contorno e cartão de inspeção do ponto clicado.](./assets/04a_tab2_nyquist_discreto.png)

![Lugar das Raízes do mesmo ensaio. O círculo unitário delimita o disco de estabilidade no plano z.](./assets/04b_tab2_lugar_raizes_discreto.png)

---

## 4. Aba 3 — Espaço de Estados, LQR, Observadores e LQG

A **Aba 3 (`3. Espaço de Estados`)** reúne análise estrutural e projeto moderno por espaço de estados:
- **Diagnóstico Estrutural PBH:** verifica estabilizabilidade e detectabilidade pelo teste espectral de Popov–Belevitch–Hautus em cada modo;
- **Síntese LQR Autoritativa (`CARE` / `DARE`):** resolve a equação algébrica de Riccati com verificação do resíduo matricial, calcula o ganho ótimo $K$, os polos de malha fechada $\lambda(A - BK)$ e o custo ótimo $J^*$;
- **Observadores de Luenberger, Filtro de Kalman e Malha Completa LQG ($u = -K\hat{x}$):** síntese dual e simulação conjunta planta + estimador;
- **Exportação Direta `.pvm` / `.ctrlab` / CSV** e comparador de experimentos confirmados.

![Aba 3 — Síntese LQR confirmada com selos PBH, solução de Riccati verificada, mapa polo-zero e resposta temporal em malha fechada](./assets/05b_tab3_lqr_charts.png)

---

## 5. Aba 4 — Frequência MIMO & Síntese Robusta $\mathcal{H}_\infty$

Para sistemas com múltiplas entradas e múltiplas saídas, a **Aba 4 (`4. Frequência MIMO`)** oferece:
- **Valores Singulares $\bar{\sigma}, \underline{\sigma}$** da planta $G(j\omega)$ e das funções de sensibilidade $S(j\omega)$, sensibilidade complementar $T(j\omega)$ e esforço de controle $KS(j\omega)$ (verificando identicamente $\|S + T - I\| \approx 0$);
- **Matriz de Ganho Relativo (`RGA`, $\Lambda(G(j\omega))$)** interativa por frequência com sugestão automática de pareamento entrada-saída;
- **Desacopladores Estáticos/Dinâmicos** e **Síntese Robusta Mista $\mathcal{H}_\infty$ (`DGKF` 2-Riccati — `ADR-012`)** certificada pelo teste Hamiltoniano exato de Bruinsma–Steinbuch.

![Análise MIMO da planta de destilação 2×2, com valores singulares e matriz RGA no mesmo painel de resultados.](./assets/06_tab4_mimo_hinf.png)

### Ler o controlador sintetizado

1. Clique em **Carregar Planta MIMO 2×2 (Exemplo)**. Examine os valores singulares e a RGA da planta.
2. Nas opções de síntese robusta, escolha **Sintetizar Controlador H∞ (Planta Generalizada P)**. Confira o $\gamma$ atingido e os diagnósticos do problema de síntese.
3. No cartão **Controlador Sintetizado K∞ (Espaço de Estados)**, leia $A_k,B_k,C_k,D_k$, dimensões e polos exibidos. Use o seletor de casas decimais da barra superior para ajustar a leitura e **Copiar Matrizes K∞** para copiar os valores.
4. Clique em **Registrar Controlador K∞ no Workspace** para reutilizar o objeto em outra operação ou selecionar o controlador na exportação compatível para o PathView.

![As quatro matrizes de espaço de estados do controlador K∞, apresentadas antes do registro manual no Workspace.](./assets/06a_tab4_matrizes_k_infinito.png)

---

## 6. Aba 5 — Controle Fuzzy e ANFIS

### Editar e inspecionar um sistema fuzzy

Selecione **Mamdani** ou **Takagi–Sugeno**. Use **+ Entrada** e **+ Saída** para montar o sistema e depois defina o universo, as funções de pertinência e os termos de cada variável. No Sugeno, os consequentes podem ser constantes ou lineares.

- **Duas entradas.** A bancada mostra a **Matriz de regras 2D**. Linhas e colunas representam os termos das duas entradas. Em cada célula, selecione um consequente para cada saída.
- **Uma entrada ou três ou mais entradas.** A bancada mostra o **Construtor de regras** em tabela. Edite os antecedentes **SE** e os consequentes **ENTÃO** de todas as saídas.
- **Superfície e ponto.** Escolha a saída e os eixos da fatia 2D, fixe as demais entradas quando existirem e clique em **Calcular Superfície Fuzzy**. Use **Avaliar Ponto** para conferir os valores de saída em uma condição específica.

![Matriz de regras com duas entradas e dois seletores de consequente em cada célula ativa.](./assets/07_tab5_fuzzy_anfis.png)

![Construtor em tabela após a adição de uma terceira entrada, com antecedentes e consequentes em colunas.](./assets/07a_tab5_tabela_regras.png)

### Treinar ANFIS com duas saídas a partir de CSV

1. Em **Treinamento ANFIS**, selecione [anfis_multi_saida.csv](./assets/anfis_multi_saida.csv) em **Arquivo CSV**. Você também pode colar um CSV ou selecionar um **Dataset do Workspace**.
2. Em **Colunas e pertinências**, marque **Entrada (X)** para `x1` e `x2`, **Saída (Y)** para `ya` e `yb`, e **Ignorar** para a coluna auxiliar `ignorar`. A ordem das colunas no arquivo pode intercalar entradas e saídas.
3. Digite **3** pertinências do tipo **Sino** para `x2` e **2** do tipo **Gaussiana** para `x1`. Use **0,2** como fração de validação e **3** épocas. Com 81 linhas, esse exemplo reserva 16 para validação e deixa 65 para treino. A grade tem $3\times2=6$ regras e $6(2+1)=18$ colunas no regressor de consequentes afins. A bancada limita a capacidade conforme as amostras e a configuração. A suficiência de linhas é condição necessária e o resultado também informa se há deficiência de posto.
4. Clique em **Treinar ANFIS** e compare os valores agregados de RMSE de treino e validação e o histórico por época. Use **Avaliar Ponto** para conferir os valores individuais de cada saída. Neste exemplo, o exemplo foi gerado por $y_a=2x_1-x_2$ e $y_b=x_1+3x_2$. Para $x_1=-0.12$ e $x_2=0.37$, os valores de referência são $-0.61$ e $0.99$.

![Mapeamento intercalado das duas entradas, das duas saídas e da coluna ignorada, com famílias e contagens diferentes por entrada.](./assets/07b_tab5_anfis_mapeamento_csv.png)

![Resultado do treino ANFIS com os erros agregados de treino e validação e seu histórico por época.](./assets/07c_tab5_anfis_resultado.png)

### Importar e exportar FML

Clique em **Importar FML** para abrir o seletor de arquivos e escolha o seu arquivo `.fml` ou `.xml` em FML **IEEE 1855-2016**, no perfil suportado. Depois da leitura, confira as variáveis, os termos e a base de regras no editor. Use **Exportar FML** para guardar o modelo ou **Exportar Script PathSim (.py)** para o fluxo de simulação compatível.

---

## 7. Roteiro Ponta a Ponta em Destaque — Modelo Takagi–Sugeno (Aba 6) $\to$ Controle PDC via LMI (Aba 7) $\to$ Exportação e Simulação (`PathSim 0.31.0`)

Esta seção demonstra passo a passo um dos fluxos mais completos do **ControlLab Web**: partir de uma **planta não linear simbólica qLPV**, obter seu modelo politópico convexo **Takagi–Sugeno (`TSStateSpace`)**, projetar um **regulador de Compensação Paralela Distribuída (`PDC`)** via **LMIs relaxadas**, exportar o código de malha fechada e **simulá-lo no `PathSim 0.31.0`**.

### Passo 7.1 — Definir a Planta qLPV e Comparar as 3 Vias na Aba 6 (`6. Obtenção de Modelos TS`)

Na **Aba 6**, você pode partir de um exemplo físico (como o *Pêndulo Invertido sobre Carro* de 4 estados ou o *Benchmark 2D Acoplado*) ou clicar em **`Limpar / Novo Sistema`** para digitar livremente dimensões, limites de operação $\Omega_x$ e expressões simbólicas célula a célula para $A(x, w), B(x, w), C(x, w), D(x, w)$ (incluindo canais generalizados $B_w, C_z$ e primitivas suaves como `sinc_rad(x3)` para $\sin(x_3)/x_3$, com **zero `eval`**).

A bancada disponibiliza **três vias complementares**:
1. **Via 1 — Não-Linearidade de Setor ($2^{n_n}$ regras):** exata analiticamente no domínio compacto, extraindo extremos globais em 3 estágios (aritmética intervalar + malha/Sobol + refinamento contínuo `L-BFGS-B`/`Brent`).
2. **Via 2 — Transformação do Produto Tensorial (`TPMT v1.3.0`):** decompõe apenas o subespaço variante via **HOSVD / HOOI com centralização modal** e fechos convexos (`SN-NN`, `RNO-INO`, `CNO`), preservando exatamente todas as entradas constantes nos vértices e gerando pertinências 1D separáveis.
3. **Via 3 — Transformação por Elementos Finitos (`FEMT v1.2.0`):** isola as entradas matriciais variantes, extrai a coluna média sobre o grid, aplica **SVD econômica centrada sobre o delta** ($\Delta X_{\text{var}}$) aumentada por peso uniforme $\frac{1}{N_g}\mathbf{1}_{N_g}$ (eliminando colunas extras espúrias em `SN-NN`) e reconstrói as pertinências por **interpolação baricêntrica $P_1$ sobre simplices de Delaunay / Kuhn–Delaunay** — atingindo o **menor número possível de regras** ($N_r = R_\Delta + 1$) quando há acoplamento entre variáveis!

Clicando em **`Comparar Vias na Planta Atual`**, o sistema executa as três vias e exibe lado a lado a contagem de regras $N_r$ e os erros dentro e fora da grade (por exemplo, no Pêndulo Invertido: **16 regras** no Setor vs. **12 regras** na TPMT vs. apenas **6 regras** na FEMT com a mesma precisão!).

![Aba 6 — Definição da planta qLPV, domínio compacto dos estados e seleção entre as 3 vias: Setor, TPMT e FEMT](./assets/08_tab6_ts_qlpv_definition.png)

![Aba 6 — Quadro comparativo automático entre Setor (16 regras), TPMT (12 regras) e FEMT (6 regras) sobre o Pêndulo Invertido](./assets/09_tab6_ts_compare_3_vias.png)

### Passo 7.2 — Derivar o Modelo TS via FEMT (`Delaunay`), Auditar os Gráficos e Enviar para LMIs

Selecionando a **Via 3 (`FEMT`)** com triangulação de **Delaunay explícita** e fecho **`CNO`** sobre a planta não linear acoplada 2D (`ts-coupled-2d`) e clicando em **`Validar & Gerar Modelo TS`**, a Zona 4 apresenta:
- **Certificado de Fidelidade:** apenas **$N_r = 3$ regras** (`Erro Rel. Grade = 6.54e-16`, soma unitária $|\sum_r h_r - 1| = 1.55 \times 10^{-15}$ e $\min h_r \ge 0$);
- **Inspetor de Matrizes Vértices $(A_r, B_r, C_r, D_r)$** preservando entradas constantes com exatidão de ponto flutuante;
- **Malha Triangular 2D de Delaunay** da superfície de pertinência $h_r(x_1, x_2)$, comparador **Bases SVD $U$ vs. Pesos Convexos $W$**, **Espectro Global de Valores Singulares (Eckart–Young)** e **Mapa de Calor do Erro Fora da Grade $\|S(p) - \hat{S}(p)\|_F$** (incluindo canais generalizados se ativos).

Em seguida, basta clicar em **`Registrar e Abrir em LMIs →`** (`#btn-ts-register-open-lmi`): o modelo `TSStateSpace` é gravado no `Workspace` e já aparece selecionado automaticamente na **Aba 7**!

> [!NOTE]
> **Proteção contra rascunho obsoleto:** caso você altere qualquer expressão matricial ou troque de exemplo após gerar o modelo TS, o ControlLab Web bloqueia preventivamente os botões de registro/exportação e exibe um alerta claro até que o novo modelo seja derivado, impedindo misturar vértices de uma planta com a receita de outra.

![Aba 6 — Certificado de Fidelidade da FEMT (3 regras), Inspetor de Vértices e corte 1D das funções de pertinência simpliciais](./assets/10a_tab6_femt_summary_and_scree.png)

![Aba 6 — Malha triangular explícita de Delaunay 2D para h_1(x1, x2) e comparação entre bases SVD U e pesos convexos CNO W](./assets/10b_tab6_femt_delaunay_and_error_map.png)

![Aba 6 — Espectro global de valores singulares centrados (Eckart-Young) e Mapa de Calor do Erro Fora da Grade](./assets/10c_tab6_femt_scree_and_heatmap.png)

### Passo 7.3 — Projetar o Controlador PDC via LMI Relaxada na Aba 7 (`7. LMIs, SDPs e Síntese Robusta`)

Na **Aba 7**:
1. Confirme que o sistema **`ts-coupled-2d` (`TS 3 regras`, `∑hᵢ(z)=1 Válida`)** está selecionado em **Sistema do Workspace**.
2. Em **Template**, escolha **`Takagi-Sugeno PDC Relaxado (∀ i, ∀ j > i v2.0)`** e clique em **`Sincronizar Diretiva system na DSL`**. O compilador simbólico interpreta as macros `M(i, j)` e os quantificadores `forall i` e `forall i, j where j > i`, expandindo automaticamente os **7 blocos LMI** sem usar `eval`.
3. Clique em **`Resolver LMI`**. O solver **Primal-Dual HSDE nativo** resolve o SDP diretamente no navegador em milissegundos, audita a solução em **5 dimensões independentes** (resíduos primal/dual, *gap*, autovalor mínimo $\lambda_{\min} > 0$ nos blocos originais não escalonados e condicionamento) e recupera automaticamente os ganhos de realimentação de cada regra:
   $$K_1, \; K_2, \; \dots, \; K_{N_r} \qquad \text{via} \quad K_i = Y_i Q^{-1}.$$
4. Confira as matrizes recuperadas no cartão de resultados. Use o espectro e o diagnóstico de viabilidade antes de registrar o controlador.
5. Clique em **`Registrar Controlador no Workspace`** para salvar o objeto canônico **`PDCController`** (`pdc-ts-coupled-2d#r1`) no `Workspace Dock`.

![Aba 7 — Modelo TS (3 regras FEMT) selecionado com selo verde de partição simplicial verificada e DSL v2.0 do PDC Relaxado](./assets/11_tab7_lmi_pdc_editor.png)

![Aba 7 — Solução concluída em 5 iterações com ganhos PDC K[1]..K[3] recuperados, PDCController registrado no Workspace e gráfico do espectro λ_min](./assets/12_tab7_lmi_pdc_solved.png)

### Passo 7.4 — Exportar e Simular a Malha Fechada Não Linear `TS + PDC` no `PathSim 0.31.0`

> [!IMPORTANT]
> **Por que malhas lineares usam `.pvm` (PathView) e malhas não lineares `TS + PDC` usam script `.py` (PathSim)? (`ADR-013` / `R-21`)**
> Por segurança estrita (`R-21`), o formato JSON `.pvm` do PathView é mantido **100% passivo e declarativo** (restrito aos blocos oficiais lineares e de saturação do PathView `0.21.0`, sem embutir funções Python executáveis arbitrárias em `codeContext`). Como a malha fechada **Takagi–Sugeno + PDC** avalia a cada passo de integração a interpolação não linear $h_r(x(t))$ (de Setor, TPMT ou coordenadas baricêntricas de Delaunay na FEMT) e o ganho escalonado $u(t) = \sum_{r=1}^{N_r} h_r(x(t)) K_r x(t)$, o ControlLab Web exporta um **script Python autossuficiente para o `PathSim 0.31.0`** (o mesmo motor numérico oficial por trás do PathView!).

1. Ainda na **Aba 7**, clique em **`Exportar Simulação PathSim (.py)`** (`#btn-lmi-export-pathsim`).
2. O modal exibe o script completo gerado em modo passivo (`code_executed=false`), contendo os vértices $(A_r, B_r)$, os ganhos sintetizados $K_r$, o avaliador baricêntrico exato `default_h_fn(x, t)` da malha de Delaunay e a simulação `PathSim 0.31.0` com bloco `ODE` + integrador `RKCK54` + `Scope`. Clique em **`Baixar arquivo`**.
3. Execute localmente no seu ambiente Python com `pathsim==0.31.0`:
   ```bash
   python controllab_ts_pdc_pathsim.py
   ```
   A figura abaixo mostra o resultado real da execução do script exportado no **`PathSim 0.31.0`** (partindo de $x(0) = [0.85, -0.65]^T$), sobreposto à integração da planta não linear qLPV exata com o mesmo controlador PDC: os estados convergem suavemente à origem enquanto as pertinências simpliciais $h_1(x(t)), h_2(x(t)), h_3(x(t))$ permanecem não-negativas e somam identicamente $1.0$ durante todo o transitório!

![Aba 7 — Modal de exportação do script autossuficiente PathSim 0.31.0 contendo os vértices TS, ganhos PDC e avaliador baricêntrico Delaunay](./assets/13_tab7_export_ts_pdc_pathsim_modal.png)

![Resultado real da simulação no PathSim 0.31.0 do modelo TS (FEMT Delaunay) + Controlador PDC (LMI Relaxada) comparado à planta não linear exata](./assets/14_pathsim_ts_pdc_simulation_results.png)

---

## 8. Como Exportar `.pvm` e Importar / Simular Visualmente no `PathView 0.21.0`

Para todas as malhas em espaço de estados contínuas ou discretas síncronas com controladores estáticos (`StateFeedbackController` de LQR ou LMI LTI, com ou sem saturação e pré-filtro $N$) ou controladores dinâmicos (`DynamicController` de compensadores SISO, observadores/LQG ou $\mathcal{H}_\infty$ MIMO), o ControlLab Web gera arquivos **`.pvm` oficiais** prontos para abertura direta na interface gráfica do **PathView `0.21.0`**.

### Passo a Passo Ilustrado (ControlLab Web $\to$ PathView `0.21.0`)

1. **Exporte o `.pvm` no ControlLab Web:**
   - Após confirmar um controlador (por exemplo, clicando em **`Calcular LQR Autoritativo`** na Aba 3, ou registrando um controlador LTI na Aba 7 / $\mathcal{H}_\infty$ na Aba 4), clique em **`Exportar .pvm`** na barra superior (ou no cartão de exportações da Aba 3) e salve o arquivo `.pvm` no seu computador.
2. **Inicie o PathView (`0.21.0`):**
   - No terminal local onde `pathview==0.21.0` e `pathsim==0.31.0` estão instalados, execute `pathview` (ou acesse sua instância local do PathView) e clique em **`New`** na tela inicial para abrir o canvas de diagramas de blocos.
3. **Importe o arquivo `.pvm` (`Open/Import`):**
   - Na barra superior esquerda do editor do PathView, clique no ícone **`Open/Import`** (`Ctrl+O`) e selecione o arquivo `.pvm` exportado pelo ControlLab Web.
   - O diagrama de blocos completo é montado automaticamente com todas as conexões escalares e matrizes configuradas: `ReferenceSource_0` $\to$ `Prefilter_N` $\to$ `ControlSum_negative` $\to$ `StateSpace` (planta) $\to$ `OutputScope`, realimentado por `FeedbackGain_K`!
4. **Execute a Simulação ao Vivo (`Run` $\to$ `Pin Previews`):**
   - Clique no ícone de alfinete (**`Pin Previews`**) no canto superior direito para exibir os mini-osciloscópios ao lado dos blocos `Scope` e, em seguida, clique no botão **`Run` (`▶`)** na barra lateral esquerda.
   - O console inferior confirma `Simulation completed successfully` em milissegundos e a curva da resposta ao degrau aparece renderizada imediatamente ao lado do bloco **`OutputScope`**!
5. **Inspecione o Código Python Equivalente (`View Python Code`):**
   - Clicando no ícone **`<>` (`View Python Code`)** na barra lateral esquerda do PathView, você também visualiza ou baixa o código `PathSim` equivalente gerado a partir do diagrama `.pvm`.

![Exportação do arquivo .pvm diretamente na Aba 3 do ControlLab Web](./assets/05c_tab3_export_pvm_modal.png)

![Tela inicial do PathView 0.21.0 — clique em New para abrir o editor de diagramas de blocos](./assets/15_pathview_welcome_screen.png)

![Diagrama de blocos .pvm do ControlLab Web recém-importado via Open/Import no PathView 0.21.0](./assets/16_pathview_imported_pvm_diagram.png)

![Simulação executada ao vivo dentro do PathView 0.21.0 exibindo a curva de resposta ao degrau no OutputScope e o log de conclusão no Console](./assets/17_pathview_live_simulation_results.png)

![Inspetor View Python Code do PathView 0.21.0 mostrando o código PathSim gerado a partir do diagrama .pvm importado](./assets/18_pathview_python_code_inspector.png)

---

## 9. Resumo de Formatos de Exportação e Interoperabilidade Científica

| Formato / Botão | Onde Encontrar | Finalidade Prática |
| :--- | :--- | :--- |
| **Projeto `.ctrlab` (ZIP)** | Barra Superior (`Abrir .ctrlab` / `Salvar .ctrlab`) | Salva e restaura todo o estado da bancada (modelos, controladores, datasets, receitas TS e condições LMI) com manifesto SHA-256. |
| **Diagrama `.pvm` (`PathView 0.21.0`)** | Barra Superior (`Exportar .pvm`) e Aba 3 | Importação visual direta (`Open/Import`) e simulação interativa de malhas lineares/saturadas (`StateSpace` + LQR / LQG / SISO / $\mathcal{H}_\infty$) no PathView. |
| **Simulação `PathSim 0.31.0` (`.py`)** | Aba 7 (`Exportar Simulação PathSim (.py)`) e Aba 5 | Simulação autossuficiente em malha fechada de sistemas não lineares **Takagi–Sugeno + PDC** (Setor, TPMT e FEMT Delaunay) e **Fuzzy Mamdani/TS**. |
| **Scripts de Derivação TS (`.py` / `.m`)** | Aba 6 (`Exportar Script Python` / `Exportar Script MATLAB`) | Reproduz offline (em NumPy/SciPy ou MATLAB) exatamente os mesmos vértices $(A_r, B_r, C_r, D_r)$ da derivação Setor, TPMT ou FEMT, inclusive para malhas densas acima do teto do navegador. |
| **Scripts de Otimização LMI (`.py` / `.m` / `.lmi`)** | Aba 7 (`Exportar CVXPY (.py)` / `Exportar YALMIP (.m)` / `Exportar .lmi`) | Permite auditar ou resolver problemas SDP de grande porte offline em solvers externos como **MOSEK**, **Clarabel**, **SeDuMi** ou **SDPT3**. |
| **Padrão `IEEE 1855-2016 FML` (`.xml`)** | Aba 5 (`Exportar FML` / `Importar FML`) | Intercâmbio padronizado de controladores nebulosos Mamdani e Takagi–Sugeno com outras ferramentas de inteligência computacional. |
| **Gráficos Vetoriais & Dados (`SVG`, `PNG`, `CSV`)** | Abaixo de todos os gráficos da bancada | Exportação direta para artigos científicos, relatórios técnicos e apresentações, acompanhada de tabelas acessíveis **WCAG 2.2 AA**. |
