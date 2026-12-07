# Manual de Uso Ilustrado — ControlLab Web

**Edição de dezembro de 2026 · Fase 17**

Bem-vindo ao **ControlLab Web**, uma bancada científica integrada de modelagem, identificação, análise clássica/multivariável, controle nebuloso Takagi–Sugeno e síntese convexa via Desigualdades Matriciais Lineares (**LMIs / SDPs**) que executa **100% localmente no navegador** sobre **WebAssembly (`Pyodide`)**, sem necessidade de instalar Python ou servidores externos na máquina do usuário.

> **Versão para impressão e compartilhamento:** baixe também a edição editorial em **[PDF Diagramado A4 (`Manual_de_Uso_ControlLab_Web.pdf`)](./Manual_de_Uso_ControlLab_Web.pdf)**.

---

## Percursos de laboratório

| Objetivo | Percurso |
| --- | --- |
| Projetar a partir de dados | Comece na **Aba 1**, registre um modelo validado no **Workspace** e abra a análise na **Aba 2**, na **Aba 3** ou na **Aba 4**. |
| Comparar inferência fuzzy com ajuste por dados | Na **Aba 5**, edite as regras, avalie a superfície de controle e treine um ANFIS a partir de um CSV com uma ou mais saídas. |
| Controlar uma planta não linear | Derive o modelo TS na **Aba 6**, projete o PDC na **Aba 7** e escolha o [diagrama TS/PDC no PathView](#10-fase-14--expansão-tspdc-para-pathview-identificação-consolidada-galeria-de-exemplos-e-relatório-da-sessão) (Setor, TPMT, FEMT, rastreamento ou discreto) ou o script **PathSim**. |
| Comparar dois controladores | Siga o [ensaio A/B reproduzível](#13-fase-16--comparar-controladores-em-um-ensaio-reproduzível), da identificação ARX ao relatório. |
| Inspecionar uma malha e experimentar sintonias | Use a [jornada da Fase 17](#14-fase-17--inspecionar-a-malha-sintonizar-e-comparar), incluindo PI/PID discreto e ensaio A/B contínuo. |
| Explorar exemplos prontos e documentar | Carregue qualquer projeto da **Galeria de Exemplos Prontos** no Workspace Dock em 1 clique e exporte o **Relatório Técnico da Sessão (HTML / PDF A4)**. |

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
> Para o exemplo FEMT desta seção, use o script PathSim. O [ensaio setorial da seção 9](#9-regulação-tspdc-setorial-no-pathview) usa o perfil experimental `.pvm` da Aba 7.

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

## 9. Regulação TS/PDC setorial no PathView

Neste ensaio de bancada, o ângulo de um pêndulo amortecido parte de **0,35 rad** com velocidade inicial nula. A Aba 6 obtém o modelo TS por setor, a Aba 7 sintetiza o PDC e gera o `.pvm`. A simulação é iniciada pelo usuário no **PathView 0.21.0**, com **PathSim 0.31.0**.

**Materiais:** [projeto ControlLab (.ctrlab)](./assets/pendulo_pdc_setor.ctrlab) · [diagrama simulado (.pvm)](./assets/pendulo_pdc_setor.pvm) · [trajetórias de referência (.csv)](./assets/pendulo_pdc_setor_referencia.csv).

### Montar e sintetizar na bancada

1. Abra a **Aba 6 — Obtenção de Modelos TS**. Selecione **Pêndulo Mecânico Amortecido 2D (2 est. • sinc_rad & cos)** e a **Via 1: Setor**. Clique em **Validar & Gerar Modelo TS**. As premissas $z_1=\operatorname{sinc}(x_1)=\sin(x_1)/x_1$ e $z_2=\cos(x_1)$ são calculadas a partir do ângulo. A primeira vale 1 em $x_1=0$. Dois intervalos setoriais geram **quatro regras**.
2. Clique em **Registrar e Abrir em LMIs →**. Na **Aba 7**, confirme a planta **ts-pendulum-2d**. Se você começou pelo projeto de exemplo, abra o `.ctrlab` pela barra superior e selecione essa planta na Aba 7. Resolva e registre novamente o controlador para confirmar a síntese da sessão.
3. Em **Template**, selecione **Takagi-Sugeno PDC Relaxado**, clique em **Resolver LMI** e confira o diagnóstico de viabilidade e as quatro matrizes $K_i$. Clique em **Registrar Controlador no Workspace**. A exportação fica associada às revisões exatas do modelo e do controlador que aparecem na área de exportação.

![A Aba 6 com o preset do pêndulo, a via Setor e os botões para gerar e registrar o modelo.](./assets/19_ts_setor_pendulo.png)

### Gerar, inspecionar e baixar o arquivo

1. Na Aba 7, expanda **Exportar regulação TS/PDC para PathView (.pvm) · Experimental**. Digite **`0.35 0`** em **Condição inicial**, **`2`** em **Duração (s)** e **`0.002`** em **Passo fixo (s)**. A condição deve seguir a ordem **x1, x2**, com ponto decimal e valores separados por espaço.
2. Clique em **Gerar prévia do .pvm**. O diálogo apresenta o Python gerado. Confira a condição inicial, a convenção de sinal e a função `pdc_rhs`. Clique em **Baixar arquivo**. O ControlLab exibe e trata o código como texto, inclusive ao reabrir um arquivo. A execução é iniciada no PathView.
3. A condição inicial deve estar dentro do domínio do pêndulo: $x_1\in[-1,1]$ rad e $x_2\in[-2{,}5,2{,}5]$ rad/s. Se editar a planta, a síntese ou o cenário, confirme o controlador da revisão aplicável e gere uma nova prévia.

![Painel experimental da Aba 7 com a planta e o PDC confirmados, condição inicial, duração e passo fixo do ensaio.](./assets/20_tab7_exportacao_setorial.png)

![Diálogo de prévia textual do Python da regulação TS/PDC, com o comando Baixar arquivo e a indicação de execução externa.](./assets/21_tab7_previa_python_pdc.png)

### Abrir e simular no PathView

Em um ambiente Python local, instale as versões verificadas e abra o editor:

```bash
python -m pip install "pathview==0.21.0" "pathsim==0.31.0"
pathview serve --host 127.0.0.1
```

1. Na tela inicial, clique em **New**. No editor, use **Open/Import** para selecionar o arquivo baixado ou o diagrama de exemplo. O bloco **ODE** integra os estados, **Function** calcula a atuação e a saída, e **Scope** reúne `x: x1`, `x: x2`, `u: u1` e `y: y1`.
2. Para conferir o que será executado, use **View Python Code**. Ao pressionar **Run**, o PathView executa o Python do diagrama no seu ambiente local. Use arquivos de origem conhecida e revise o código antes de executar.
3. Abra **Results** e selecione **pdc_scope** para ver as trajetórias. Use **Pin Previews** para manter a miniatura no diagrama. Observe que a saída $y_1=x_1$ coincide com o ângulo e que a velocidade se torna negativa no início do movimento.
4. Para amostrar em uma grade regular no editor, abra **Simulation**, confira **Duration = 2.0** e **Time Step = 0.002**, e escolha **RK4** na coluna **Fixed** antes de executar novamente. No PathView 0.21.0, a opção **RKCK54** do editor usa passo adaptativo, mesmo quando o arquivo foi gerado com passo fixo.

![Arquivo do pêndulo setorial aberto no PathView 0.21.0, com os blocos ODE, Function e Scope e a prévia das trajetórias.](./assets/22_pathview_pendulo_setor.png)

### Conferir as trajetórias e interpretar o sinal

No arquivo de exemplo, `feedback_sign` é **positive**. A lei é $u_1=+\big(\sum_j h_j(x)K_j\big)x$, com os ganhos recuperados pela DSL. No intervalo de 2 s, ambos os estados permanecem no domínio e $x_1$ muda de sinal perto do fim do transitório. Para conferir a atuação, compare $u_1(0)\approx1{,}741$ com o valor mostrado pelo Scope.

| Tempo (s) | Ângulo $x_1$ (rad) | Velocidade $x_2$ (rad/s) | Atuação $u_1$ | Saída $y_1$ (rad) |
| ---: | ---: | ---: | ---: | ---: |
| 0,0 | 0,35000 | 0,00000 | 1,74066 | 0,35000 |
| 0,5 | 0,25152 | −0,29398 | 1,84014 | 0,25152 |
| 1,0 | 0,11368 | −0,23093 | 1,02399 | 0,11368 |
| 1,5 | 0,02903 | −0,11063 | 0,36221 | 0,02903 |
| 2,0 | −0,00428 | −0,03138 | 0,03970 | −0,00428 |

O conversor oficial do PathView gerou o programa executado pelo PathSim com RKCK54 em passo fixo e **1.001 amostras**, incluindo $t=0$. Para reproduzir essa integração, execute `pathview convert pendulo_pdc_setor.pvm -o pendulo_pdc_setor.py` e, no programa gerado, use `sim.run(duration=2.0, adaptive=False)`. A referência usa SciPy/DOP853 para integrar diretamente as equações do pêndulo, com o mesmo controlador e os pesos setoriais avaliados separadamente. O maior erro absoluto nos quatro canais foi **$8{,}1\times10^{-11}$**, abaixo do limite de **$10^{-6}$** do ensaio. A tabela corresponde ao arquivo fornecido. Após uma nova síntese, use os ganhos do seu arquivo para repetir a comparação.

![Estados, atuação e saída no PathSim e na referência SciPy sobrepostos ao longo dos dois segundos de simulação.](./assets/23_pendulo_pdc_trajetorias.png)

### Escolher a exportação de acordo com o modelo

| Caso | Caminho |
| --- | --- |
| TS contínuo, receita de setor, premissas medidas calculadas a partir dos estados e regulação autônoma | Prévia e `.pvm` na Aba 7. |
| TPMT, FEMT ou outra receita TS/PDC compatível com o exportador de scripts | **Exportar Simulação PathSim (.py)** na Aba 7. |
| Premissas externas, tempo discreto, observadores, saturação ou referência externa no caso TS/PDC | Fora do perfil `.pvm` desta fase. Confira a mensagem da bancada e a compatibilidade do cenário com o script PathSim. |
| Politopo incerto com premissas indisponíveis | Um PDC sem estimador explícito é bloqueado pela ADR-006. |

[Plano e critérios da Fase 12](../architecture/Phase12-TS-PDC-PathView.md) · [Política de interoperabilidade e R-21](../architecture/ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md) · [Projeto oficial PathView](https://github.com/pathsim/pathview).

---

## 10. Fase 14 — Expansão TS/PDC para PathView, Identificação Consolidada, Galeria de Exemplos e Relatório da Sessão

A **Fase 14** consolida três avanços integrados na bancada: a expansão da exportação `.pvm` de malhas Takagi–Sugeno / PDC para o **PathView `0.21.0` / PathSim `0.31.0`**, a promoção definitiva da **Aba 1 (Identificação de Sistemas)** fora do status *beta* com diagnósticos estatísticos completos, e duas ferramentas de produtividade didática no **Workspace Dock**: a **Galeria de Exemplos Prontos** em 1 clique e o **Relatório Técnico da Sessão**.

### 10.1 Expansão da Exportação `.pvm` TS/PDC para PathView (`ADR-013`)

Na **Aba 7 (`7. LMIs & Síntese Convexa`)**, o painel de exportação `.pvm` TS/PDC passa a suportar, além da regulação contínua setorial introduzida na Fase 12, quatro novos cenários verificados sob a política estritamente passiva da **ADR-013**:

| Cenário TS/PDC → `.pvm` | Formulação Exportada | Requisitos Verificados |
| :--- | :--- | :--- |
| **TPMT (`ts_tpmt`)** | Interpolação determinística das funções de pertinência exportadas por eixo de premissa e produto tensorial dos pesos $h_r(z(x))$ nos vértices $(A_r, B_r)$. | Revisão exata entre planta `TSStateSpace` e controlador `PDCController`; domínio das premissas limitado e finito. |
| **FEMT (`ts_femt` — Kuhn e Delaunay)** | Avaliação baricêntrica sobre os simplexos exportados (triangulação **Kuhn** ou **Delaunay**), garantindo $\sum_r h_r(z)=1$ e $h_r(z)\ge 0$ dentro do domínio convexo. | Simplexos bem condicionados com jacobiano não singular e premissas endógenas mensuráveis. |
| **Rastreamento de Referência** | Suporte a referência constante/degrau em dois modos explícitos: **pré-compensação (*feedforward*)** com ganho de regime permanente ou **ação integral aumentada** ($\dot{x}_I = r - y$, com ganhos PDC particionados $[K_x,\; K_I]$). | Declaração explícita do vetor de referência e da matriz de saída controlada; verificação dimensional antes da geração. |
| **Tempo Discreto (`SampleHold`)** | Malha discreta $x[k+1] = \sum_r h_r(z[k])(A_r x[k] + B_r u[k])$ com bloco **`SampleHold`** sincronizado ao período $T_s > 0$ da planta e do controlador PDC. | Compatibilidade exata de $T_s$ entre planta TS discreta e controlador PDC discreto. |

> **Fronteira passiva (`ADR-013`) e bloqueio científico (`ADR-006`):** o ControlLab Web **nunca** executa automaticamente o código Python contido nos blocos do arquivo `.pvm` durante a prévia, exportação ou reimportação. Toda simulação dinâmica ocorre externamente, somente após ação explícita do usuário no **PathView `0.21.0` / PathSim `0.31.0`**. Politopos incertos com premissas não mensuráveis permanecem bloqueados para síntese PDC sem estimador explícito (`ADR-006`).

### 10.2 Bancada de Identificação Consolidada (Aba 1 — Status Estável)

Com a conclusão do endurecimento estatístico e das auditorias por oráculos independentes, a **Aba 1 (`1. Identificação de Sistemas`)** deixa o status *beta* e opera como bancada estável de modelagem orientada a dados para `ARX`, `OE` e subespaços `MOESP` / `N4SID`:

- **Critérios de Seleção de Ordem (`AIC`, `AICc`, `BIC` e `FPE`):** reportados automaticamente após cada estimação para equilibrar aderência aos dados e parcimônia de parâmetros — `AICc` corrige o viés de amostras finitas, `BIC` penaliza com mais rigor ordens excessivas e `FPE` estima o erro final de predição de Akaike.
- **Persistência de Excitação (`PE`):** verifica antes e durante a estimação se o sinal de entrada $u[k]$ possui riqueza espectral suficiente (ordem máxima de excitação e posto numérico da matriz de regressores / Hankel), alertando imediatamente quando a excitação é insuficiente para identificar a ordem solicitada.
- **Teste de Ljung-Box e Bandas de Confiança de 95% / 99%:** avalia quantitativamente a hipótese de brancura dos resíduos ($Q_{\text{LB}}$ e $p$-valor) em conjunto com os gráficos de **autocorrelação dos resíduos** $R_{ee}(\tau)$ e **correlação cruzada entrada–resíduo** $R_{ue}(\tau)$ com bandas de **95%** ($\pm 1{,}96/\sqrt{N}$) e **99%** ($\pm 2{,}58/\sqrt{N}$).
- **Separação Treino / Validação Reprodutível:** compara lado a lado `FIT%` e `RMSE` em **Previsão 1-Passo** e **Simulação Livre** no conjunto *holdout*, permitindo promover com segurança o modelo validado ao Workspace.

### 10.3 Galeria de Exemplos Prontos (1 Clique no Workspace Dock)

No **Workspace Dock**, o painel **Galeria de Exemplos Prontos** permite carregar projetos didáticos `.ctrlab` pré-validados com apenas **1 clique**, sem necessidade de baixar ou configurar arquivos manualmente:

1. **Pêndulo Amortecido TS/PDC Setorial** ([`pendulo_pdc_setor.ctrlab`](./assets/pendulo_pdc_setor.ctrlab)) — planta TS setorial com controlador PDC estabilizante pronto para inspeção nas **Abas 6 e 7** e exportação PathView.
2. **Planta MIMO 2×2 e Síntese $\mathcal{H}_\infty$** ([`mimo_hinf_2x2.ctrlab`](./assets/mimo_hinf_2x2.ctrlab)) — planta multivariável 2×2 acoplada pronta para valores singulares, matriz RGA e síntese $\mathcal{H}_\infty$ na **Aba 4**.
3. **Controle Fuzzy e ANFIS Multi-Saída** ([`anfis_multi_saida.ctrlab`](./assets/anfis_multi_saida.ctrlab)) — sistema Takagi–Sugeno 2×2 acompanhado do dataset de 81 amostras (`anfis_multi_saida.csv`) pronto para a **Aba 5**.
4. **Identificação ARX e Subespaços** ([`identificacao_arx_subespacos.ctrlab`](./assets/identificacao_arx_subespacos.ctrlab)) — dataset PRBS determinístico ($N = 300$, $T_s = 0{,}1\text{ s}$) de planta discreta de 2ª ordem pronto para `ARX`, `OE` e `MOESP`/`N4SID` na **Aba 1**.

Quando já existem objetos no Workspace atual, a bancada exibe uma **confirmação não destrutiva** inline antes de substituir o projeto (permitindo cancelar com `Esc` e retorno automático de foco). Todo carregamento da galeria passa por validação estrita de lista fechada, assinatura ZIP (`PK\x03\x04`), limite de tamanho e importação passiva `io.import_ctrlab` (`code_executed = false`).

### 10.4 Relatório Técnico da Sessão (HTML Autocontido / Impressão PDF A4)

No cabeçalho do **Workspace Dock**, o botão **Relatório da Sessão** gera localmente no navegador um **documento HTML autocontido** (sem dependência de servidor externo) pronto para arquivamento ou impressão direta em **PDF A4** (`@media print`):

- Reúne metadados do projeto (`project_id`, revisão, data/hora), inventário completo de modelos, datasets, controladores e experimentos confirmados;
- Inclui certificados numéricos, parâmetros utilizados e trilha de proveniência **R-27**;
- Aplica sanitização estrita (`escapeHtml`) sobre todos os nomes e metadados do usuário para garantir segurança contra injeção de HTML/script.

---

## 11. Resumo de Formatos de Exportação e Interoperabilidade Científica

| Formato / Botão | Onde Encontrar | Finalidade Prática |
| :--- | :--- | :--- |
| **Projeto `.ctrlab` (ZIP)** | Barra Superior (`Abrir .ctrlab` / `Salvar .ctrlab`) e **Galeria de Exemplos Prontos** | Salva e restaura todo o estado da bancada (modelos, controladores, datasets, receitas TS e condições LMI) com manifesto SHA-256 e importação estritamente passiva. |
| **Diagrama `.pvm` (`PathView 0.21.0`)** | Barra Superior (`Exportar .pvm`) e Aba 3 | Importação visual direta (`Open/Import`) e simulação interativa de malhas lineares/saturadas (`StateSpace` + LQR / LQG / SISO / $\mathcal{H}_\infty$) no PathView. |
| **Malha TS/PDC (`.pvm`)** | Aba 7, painel de exportação PathView | Exportação `.pvm` para receitas **Setor**, **TPMT**, **FEMT** (Kuhn e Delaunay), **rastreamento de referência** (*feedforward* / ação integral) e **tempo discreto** (`SampleHold`), sob fronteira passiva `ADR-013`. |
| **Simulação `PathSim 0.31.0` (`.py`)** | Aba 7 (`Exportar Simulação PathSim (.py)`) e Aba 5 | Simulação autossuficiente em malha fechada de sistemas não lineares **Takagi–Sugeno + PDC** (Setor, TPMT e FEMT Delaunay) e **Fuzzy Mamdani/TS**. |
| **Scripts de Derivação TS (`.py` / `.m`)** | Aba 6 (`Exportar Script Python` / `Exportar Script MATLAB`) | Reproduz offline (em NumPy/SciPy ou MATLAB) exatamente os mesmos vértices $(A_r, B_r, C_r, D_r)$ da derivação Setor, TPMT ou FEMT, inclusive para malhas densas acima do teto do navegador. |
| **Scripts de Otimização LMI (`.py` / `.m` / `.lmi`)** | Aba 7 (`Exportar CVXPY (.py)` / `Exportar YALMIP (.m)` / `Exportar .lmi`) | Permite auditar ou resolver problemas SDP de grande porte offline em solvers externos como **MOSEK**, **Clarabel**, **SeDuMi** ou **SDPT3**. |
| **Padrão `IEEE 1855-2016 FML` (`.xml`)** | Aba 5 (`Exportar FML` / `Importar FML`) | Intercâmbio padronizado de controladores nebulosos Mamdani e Takagi–Sugeno com outras ferramentas de inteligência computacional. |
| **Relatório Técnico da Sessão (`.html` / PDF A4)** | Workspace Dock (`Relatório da Sessão`) | Exporta documento HTML autocontido e imprimível em A4 com inventário do Workspace, certificados numéricos e proveniência da sessão. |
| **Gráficos Vetoriais & Dados (`SVG`, `PNG`, `CSV`)** | Abaixo de todos os gráficos da bancada | Exportação direta para artigos científicos, relatórios técnicos e apresentações, acompanhada de tabelas acessíveis **WCAG 2.2 AA**. |

---

## 12. Fase 15 — Roteiros de paridade entre motor e interface

Os roteiros abaixo partem de um Workspace com o **Motor: ready**. Use as revisões já registradas e salve a sessão em **Salvar .ctrlab** se quiser repetir o trabalho. Os painéis mostram diagnósticos e, quando disponíveis, resíduos ou certificados: a existência de uma matriz calculada não prova que todas as hipóteses do projeto foram atendidas.

### 12.1 Identificação: dados, excitação e ordem (Aba 1)

1. Para um ensaio pronto, clique em **Benchmark PRBS (Treino + Holdout)**. Se tiver seus próprios dados, preencha o CSV (`t, u, y`, com colunas adicionais quando aplicável) e use **Importar CSV + Particionar**.
2. Em **Preparação de Dados & Bancada Sintética**, use **Pré-processar Dataset** e **Particionar Dataset Selecionado** conforme necessário. Mantenha o *holdout* em um intervalo temporal separado do treino. Para gerar um sinal, preencha amostras, `dt`, amplitude, bits do LFSR e *seed* no **Gerador PRBS Sintético** e clique em **Gerar PRBS**. Depois, selecione o novo dataset no Workspace. O PRBS é uma excitação: não substitui uma saída da planta medida ou simulada para identificação. Use **Exportar Dataset CSV** para conservar os dados selecionados.
3. Informe a ordem da checagem e clique em **Checar Excitação (PE)**. Compare com **Dataset Entrada Constante (Sem Excitação)**: posto insuficiente pede entrada mais informativa ou ordem menor, não um ajuste mais agressivo.
4. Em **Selecionar Ordem Automaticamente**, examine os candidatos pelos critérios AIC, AICc, BIC ou FPE. **Aplicar Melhor Ordem** transfere os parâmetros ao painel; a **Sonda SVD de Hankel (Subespaços)** também oferece uma indicação de ordem a partir dos valores singulares. Use **Estimar ARX** ou **Estimar Subespaços**, depois **Validar em Holdout**. Compare predição, simulação e resíduos; só então reutilize o modelo para SISO ou espaço de estados.

### 12.2 Síntese analítica SISO (Aba 2)

Selecione uma planta SISO e abra **Síntese Analítica SISO**. Escolha **PID (com filtro derivativo N)**, **Avanço de Fase (Lead)**, **Atraso de Fase (Lag)** ou **Avanço-Atraso (Lead-Lag)**. Informe a margem de fase e, se necessário, a frequência de cruzamento em rad/s. Ajuste `Kp, Ki, Kd, N` no PID ou o reforço DC em Lag/Lead-Lag. Clique em **Sintetizar Compensador Analítico** e use o registro no Workspace no cartão de resultado. Confirme o desempenho no Bode, a resposta temporal e a estabilidade de malha fechada; compare a margem calculada com a meta, sem presumir que elas coincidam.

### 12.3 Síntese, discretização e diagnóstico (Aba 3)

| Painel | Passos de bancada | O que conferir |
| :--- | :--- | :--- |
| **Alocação de Polos** | Informe polos reais ou pares conjugados e clique em **Alocar Polos**. Registre o controlador após verificar o resultado. | Polos efetivos e compatibilidade com o domínio contínuo ou discreto. |
| **LQI — Ação Integral Ótima** | Indique a diagonal de Q aumentada para `[x; ξ]` e a de R; clique em **Sintetizar LQI**. | Dimensões aumentadas, ganhos de estado e integral e hipóteses do sistema aumentado antes de registrar. |
| **Filtro de Kalman Estacionário** | Digite as diagonais de Qn (processo) e Rn (medição), clique em **Calcular Ganho de Kalman** e registre o observador quando fizer sentido. | Coerência das covariâncias, dimensões e polos de erro. |
| **Discretização ZOH** | Comece com uma planta contínua, informe `Ts > 0`, clique em **Discretizar (ZOH)** e, se desejar, em **Registrar Modelo Discreto no Workspace**. | Período do modelo, dimensões e efeito nos polos. |
| **Diagnóstico Estrutural PBH e Gramianos / Valores Singulares de Hankel** | Use **Executar Teste PBH** e **Calcular Gramianos / Hankel**. | Leia o diagnóstico por modo. Confira se a hipótese de estabilidade necessária ao cálculo dos Gramianos foi satisfeita. |
| **Calculadora de Equações Matriciais** | Escolha CARE, DARE, Lyapunov ou Sylvester, forneça as matrizes do formulário e clique em **Resolver Equação Matricial**. | Resíduo e pressupostos da equação escolhida. CARE e DARE correspondem a domínios diferentes. |

### 12.4 Interconexões e importação passiva (Workspace)

Em **Workspace → Interconectar**, selecione **Modelo A / Planta**, **Modelo B / Controlador** e o esquema **Série (Cascata)**, **Paralelo (Soma)** ou **Realimentação (Malha Fechada)**. Se houver realimentação, confirme o sinal mostrado. **Interconectar e Registrar** calcula e registra o sistema quando a ligação é válida. É possível fornecer um ID para o resultado. Uma falha de dimensões, domínio temporal ou laço algébrico não deve ser contornada alterando apenas o nome do objeto.

Para trazer um diagrama, abra **Importar .pvm**, selecione o arquivo ou cole o JSON. Use **Inspecionar .pvm (Passivo)** antes de **Extrair Modelo LTI para Workspace**. A extração é para diagramas compatíveis com um modelo linear suportado; não converte um diagrama arbitrário em malha executável. O texto em `codeContext.code` não é executado, mesmo que apareça na inspeção.

### 12.5 Observador TS, quantificação e presets (Aba 7)

1. Selecione em **Sistema do Workspace** uma planta TS com premissas não medidas. Em **Observador TS com Premissas Não Medidas**, escolha **DMVT Automático**, **Fatoração Exata do Gradiente + SVD Automática** ou **Informado pelo Usuário**. No modo manual, informe as listas de matrizes `dA[k]` e, se houver perturbação no mapa de saída, `dC[k]`. Confira a base medida e as dimensões antes de calcular.
2. Clique em **Gerar DSL do Observador TS**. Os índices `i,j` percorrem as regras da base medida e `k` percorre os vértices de perturbação. Em particular, o par misto `j > i` usa os termos cruzados inteiros, com o ganho de uma regra aplicado à saída da outra. Não use apenas a diagonal quando `Cm` depende da premissa:

   ```text
   forall i, k:
     He(P * (Am[i] + dA[k]) - N[i] * (Cm[i] + dC[k])) + 2*alpha*P < 0
   forall i, j, k where j > i:
     He(P * (Am[i] + Am[j] + 2*dA[k]) - N[i] * (Cm[j] + dC[k])
        - N[j] * (Cm[i] + dC[k])) + 4*alpha*P < 0
   ```

   O trecho ilustra as restrições do gerador; use o editor para obter as declarações completas de variáveis, domínios e recuperação. Com duas regras medidas e duas perturbações, são quatro blocos diagonais e dois cruzados, além da positividade de P: **sete blocos**.
3. Resolva o problema e examine factibilidade, margens e os ganhos recuperados `L[i]` antes de usar **Registrar Observador no Workspace**. Para reproduzir a montagem fora do navegador, use **Exportar .lmi**, **Exportar CVXPY (.py)** ou **Exportar YALMIP (.m)**. Leve as mesmas matrizes e margens; checar que um solver encontra uma solução não substitui comparar os coeficientes.
4. Para outros problemas, carregue os presets **D-estabilidade / Alocação Regional de Polos** ou **Síntese H∞ via Bounded Real Lemma**. Confira as dimensões e hipóteses da planta e seus canais de desempenho, ajuste a região ou o objetivo e revise o certificado numérico e os ganhos antes de exportar.

### 12.6 Composição PDC com observador TS (Workspace)

1. Registre, a partir da Aba 7, um `PDCController` e um **Observador TS** da mesma revisão da planta. Os dois projetos devem compartilhar coordenadas de estado, dimensões de entrada/saída compatíveis e o mesmo domínio temporal.
2. Abra **Workspace → Interconectar**, escolha **PDC + Observador TS (prévia nominal)**, selecione as duas revisões e clique em **Compor e registrar**. O Workspace mostra o selo **PDC + Observador TS**. Se o motor recusar a composição, reveja as revisões, premissas, dimensões e período de amostragem.
3. Inspecione o `DynamicController` registrado. As matrizes descrevem apenas a **realização nominal** com entrada y, estado estimado e saída u; a proveniência preserva referências e dados por regra. Isso não executa a lei não linear composta nem verifica estimação de premissas ou estabilidade conjunta. Na lei agendada, u é calculado pelo PDC e usado tanto na saída quanto na atualização do observador. Para validar a malha TS real, configure um ensaio que execute explicitamente essa lei ou faça a verificação conjunta: o princípio da separação linear não a certifica.


Na mesma tela, **Compor PDC + Observador TS (não linear)** registra a lei dinâmica setorial explícita, quando as revisões e hipóteses são compatíveis. O Workspace guarda um único `NonlinearDynamicController`, não uma matriz linear nominal. A composição não executa por si só uma trajetória. Após registrar, use **Ver e simular a malha composta** para abrir a configuração nominal da [Fase 17](#14-fase-17--inspecionar-a-malha-sintonizar-e-comparar).

![Modal de interconexão em modo PDC + observador TS, com a indicação de realização nominal.](./assets/24_fase15_composicao_pdc_observador.jpg)

---

## 13. Fase 16 — Comparar controladores em um ensaio reproduzível

O ensaio faz a mesma pergunta aos dois controladores: **como se comportam na mesma planta, com a mesma referência e as mesmas condições?** As duas execuções de um cenário têm a mesma grade discreta e começam do mesmo estado da planta; cada controlador começa em repouso.

1. Na **Galeria de Exemplos**, abra **Identificação ARX e Subespaços**. Se a sessão já contém objetos, confirme a troca ou cancele para preservá-la. Na Aba **Identificação**, parta do PRBS do roteiro e use **Particionar Dataset Selecionado**. Treino e *holdout* devem ser conjuntos temporais distintos.
2. Ajuste um `ARX(1,1,1)` sem retirar tendência e use **Estimar ARX**. O comando que encaminha à comparação usa o modelo ajustado no treino e verifica esse mesmo modelo no holdout, sem reestimar com os dados de validação. Ele registra a revisão validada em espaço de estados, com o mesmo período de amostragem. Consulte o diagnóstico e não trate uma validação ruim como aprovação do modelo.
3. Em **Comparar controladores**, confirme planta e revisão. Use os campos de PI para criar os candidatos A e B com ganhos distintos (por exemplo, A: `Kp=0,25`, `Ki=0,05`; B: `Kp=0,5`, `Ki=0,1`). O período é o da planta; não há sintonia automática. Um ganho integral nulo gera um controlador P.
4. Configure o cenário nominal: condição inicial, número de passos e degrau de referência. Se quiser, inclua cenários com degrau de carga, outra planta compatível ou saturação. A carga é somada **depois** do limitador; o esforço aplicado `u` pode diferir do comando `v`, e o PI não recebe anti-windup implícito. Cada cenário é executado nas mesmas condições para A e B.
5. Execute e compare referência, saída e atuação. Use a tabela para conferir séries, métricas e requisitos. Uma falha isolada fica associada ao seu candidato e cenário; não se torna resultado do outro. **Sem acomodação no horizonte** não é atendimento de um requisito de acomodação. A trajetória finita não certifica estabilidade ou robustez.
6. Salve o resultado e exporte o **CSV** para as séries e o **Relatório Técnico da Sessão** para a matriz de comparação. Para levar o ensaio e as revisões a outra sessão, use **Salvar .ctrlab**. Na sessão reaberta, preserve o resultado arquivado e use **Reexecutar** para gerar outra execução. Alterar uma planta registrada depois do ensaio não altera a revisão já utilizada.

![Resultado de um ensaio A/B no Workspace, com matriz de métricas e seletor de trajetória.](./assets/25_fase16_ensaio_ab.png)

**Ensaio rápido de conferência.** Para a planta $x_{k+1}=0,5x_k+u_k$, $y_k=x_k$, repouso inicial, degrau unitário e sem carga, com P de 0,25 e 0,5, as quatro primeiras saídas são, respectivamente, `0; 0,25; 0,3125; 0,328125` e `0; 0,5; 0,5; 0,5`. Se limitar a atuação do controlador com ganho 0,5 a 0,25, espere `0; 0,25; 0,375; 0,4375`. Veja o [contrato do ensaio](../architecture/Phase16-Comparable-Reproducible-Experiments.md) para grades e métricas.

**Limite deste roteiro:** plantas LTI SISO discretas estritamente próprias, taxa única e realimentação negativa unitária. Não use a comparação para o controlador PDC + observador não linear; a inspeção e a simulação geral da malha pertencem à [proposta da Fase 17](../architecture/Phase17-Closed-Loop-Inspection-Proposal.md).

## 14. Fase 17 — Inspecionar a malha, sintonizar e comparar

### Da Aba 2 ao Workspace

![Inspeção da malha no Workspace com as revisões e uma trajetória nominal.](./assets/27_fase17_malha.png)

1. Na **Frequência SISO**, selecione uma planta LTI SISO, por exemplo $G(s)=1/(s+1)$. Em **Sintonia PI/PID e síntese direta**, escolha primeiro a estrutura e o método. Para obter números de conferência, selecione **PI → Ganhos manuais**, informe $K_p=K_i=1{,}25$ e registre o controlador. Repita com ambos iguais a $2{,}5$.
2. Use **Ver malha fechada** no Workspace, selecione a planta e um controlador e confirme as revisões e o sinal. Um PI em realimentação negativa unitária recebe $e=r-y$. O diagrama e a lista acessível descrevem a mesma configuração. Uma realização equivalente aparece como bloco; o sistema não inventa sua estrutura interna.
3. Use **Simular esta malha** com degrau unitário, condição inicial nula e horizonte de $1$ s. Para $K_p=K_i=k$ neste exemplo, a referência independente é $y(t)=1-\exp(-kt)$ e $u(t)=1+(k-1)\exp(-kt)$. Na primeira sintonia, $y(1)\approx0{,}7135$; na segunda, $y(1)\approx0{,}9179$. Troque o sinal na inspeção só como exercício: a equação da malha e a trajetória mudam, e um traço finito não é um certificado de estabilidade.
4. Abra **Comparar controladores** e fixe a mesma planta e os dois PI. A planta pode estar registrada como função de transferência ou em espaço de estados; não é necessário converter. O comparador tenta partir do domínio da planta ativa e permite criar candidatos P/PI no próprio formulário. Para funções de transferência, a planta começa em repouso, sem atribuir significado físico aos estados da realização interna. Uma grade com $\Delta t=0{,}2$ s e cinco intervalos produz seis amostras. A grade serve para observar e calcular métricas; os modelos continuam contínuos. Salve os resultados e exporte o projeto `.ctrlab` para reabrir ou repetir por revisão. Saturação não está habilitada no A/B contínuo inicial.

### O que significam os métodos de sintonia

![Sintonia de PI discreto por cruzamento, com os valores pedidos e obtidos.](./assets/26_fase17_sintonia.png)

| Método | Dados e verificações |
| --- | --- |
| Ganhos manuais | Informa $K_p$ e $K_i$; o PID filtrado acrescenta $K_d$ e o filtro. Não é sintonia automática. |
| Por cruzamento | Frequência desejada e margem de fase. Exibe as medidas obtidas e o diagnóstico de estabilidade. A estimativa legada é uma regra separada, contínua, que usa 2 rad/s se a frequência ficar em branco; ela não escolhe o cruzamento a partir dos dados. |
| SIMC, Cohen–Coon, Ziegler–Nichols e AMIGO | Regras contínuas para as hipóteses publicadas. Informe o modelo reduzido ou escolha redução automática para plantas compatíveis. A aproximação usa a meia-regra de Skogestad; os erros de resposta ao degrau e em frequência são verificados, e a sintonia é avaliada na planta original. Ziegler–Nichols usa a curva de reação. |
| Otimização | Parte de PI/PID estabilizante e compara IAE, ISE ou ITAE no mesmo horizonte, com limite de pico opcional. Um resultado pode ser apenas o melhor candidato viável encontrado até o limite da busca, não um ótimo global. |
| Síntese direta | Usa um alvo de malha fechada padrão ou uma função de transferência alvo própria. O resultado é um controlador dinâmico que não precisa ser PI/PID. A planta deve ser estável; se for de fase não mínima, o alvo deve preservar os zeros não mínimos. O controlador deve ser próprio e BIBO-estável e a malha internamente estável. O alvo padrão tem ganho DC 0,9; para uma planta estável com ganho DC finito e não nulo, rastreamento unitário exato exige ação integral e é incompatível com este perfil BIBO. |

No discreto, o domínio e o período vêm da planta. A forma digital do novo PI/PID usa Euler para trás, distinta do construtor PI explícito da Fase 16. Compare os controladores efetivamente registrados; não compare somente valores de $K_p,K_i,K_d$ entre convenções diferentes. Para a sintonia nova, mantenha zerado o atraso adicional configurado no painel de frequência, que não faz parte da revisão canônica; as regras empíricas usam o atraso informado no modelo reduzido ou o atraso efetivo calculado na redução automática; esse atraso efetivo não é uma identificação de tempo morto físico.

### Regulação e exportação

Para **PDC + observador TS (não linear)**, inspecione a planta já associada ao objeto. A receita de regulação não tem porta de referência: escolha $x(0)$ e $\hat x(0)$ separadamente e compare $y$, $u$ e $x-\hat x$. O sinal $u$ atua na planta e atualiza o observador; a planta simulada não entrega seu estado verdadeiro como medição adicional. Uma saída do domínio interrompe a trajetória com diagnóstico. Em **Caracterização do sistema**, a contagem de regras da planta, a base medida e as perturbações do observador são distintas. Uma aproximação numérica sem envoltória verificada não deve ser usada como certificado da planta original.

**Exportar para PathView** só aparece no perfil auditado: malha contínua SISO estritamente própria em espaço de estados, com controlador dinâmico LTI em realimentação negativa do erro. O arquivo preserva as revisões e a configuração do ensaio nominal e usa RK4 com passo fixo na grade escolhida. Abra e execute o arquivo explicitamente no PathView. A integração externa pode divergir da trajetória exata do ControlLab pela tolerância do método; refine a grade se necessário. Não confunda esse perfil com montar uma topologia livre ou com simulação multirate.
