# WP-PDC12-04-F8-PDC-PATHVIEW-GUIDE — Roteiro ilustrado do pêndulo setorial

O [manual em Markdown](../../manual/Manual_de_Uso_ControlLab_Web.md#9-regulação-tspdc-setorial-no-pathview) e o [PDF A4](../../manual/Manual_de_Uso_ControlLab_Web.pdf) mostram a derivação, a confirmação do PDC, a prévia passiva e o download real na Aba 7. Os arquivos auxiliares incluem o projeto, o .pvm e a série de referência. O projeto foi reaberto no ControlLab e a síntese foi repetida.

O .pvm foi aberto com **Open/Import** e executado com **Run** na interface oficial do PathView 0.21.0 com PathSim 0.31.0. O exemplo fixa a condição inicial [0.35, 0], a duração de 2 s e o passo de 2 ms. O editor usa passo inicial de 2 ms com RKCK54 adaptativo. A seleção de RK4 em Fixed permitiu repetir a grade de 2 ms no editor. A referência publicada compara o conversor oficial com RKCK54 explicitamente fixo e SciPy/DOP853 em 1.001 amostras. O maior erro absoluto em estados, atuação e saída foi 8,011 × 10⁻¹¹. Os três testes de regressão RPC/UI da Fase 12 passaram.

O PDF preserva links clicáveis para os materiais, tem paginação A4 e foi revisado página a página em imagem. A qualificação didática usa uma receita de setor e encaminha outras receitas compatíveis ao script PathSim. O parecer final de interoperabilidade pertence ao WP-PDC12-05.

## Publicação do Wiki

A página [Manual didático](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico) é o destino da entrada abaixo. A sessão de edição exige autenticação do GitHub. A publicação do repositório principal cobre o Markdown, o PDF e os arquivos, e o estado do pacote aguarda a publicação da entrada do Wiki.

<details>
<summary>Entrada preparada para o Wiki</summary>

## Regulação TS/PDC setorial no PathView

Na Aba 6, escolha o **Pêndulo Mecânico Amortecido 2D** pela via **Setor** e registre o modelo. Na Aba 7, resolva a LMI **Takagi-Sugeno PDC Relaxado**, registre o controlador e gere a prévia do .pvm com condição inicial **0.35 0**, duração de **2 s** e passo de **0,002 s**.

O ControlLab mostra o Python da exportação como texto. Abra o .pvm com **Open/Import** no PathView **0.21.0** com PathSim **0.31.0** e inicie a simulação com **Run**. Para repetir a grade regular no editor, selecione **Simulation → Fixed → RK4**. Para TPMT e FEMT compatíveis, use a exportação do script PathSim da Aba 7.

[Roteiro ilustrado](https://github.com/kozttah/ControlLab_Web/blob/main/docs/manual/Manual_de_Uso_ControlLab_Web.md#9-regulação-tspdc-setorial-no-pathview) · [PDF A4](https://github.com/kozttah/ControlLab_Web/blob/main/docs/manual/Manual_de_Uso_ControlLab_Web.pdf) · [Projeto de exemplo](https://github.com/kozttah/ControlLab_Web/blob/main/docs/manual/assets/pendulo_pdc_setor.ctrlab) · [Diagrama .pvm](https://github.com/kozttah/ControlLab_Web/blob/main/docs/manual/assets/pendulo_pdc_setor.pvm) · [Referência CSV](https://github.com/kozttah/ControlLab_Web/blob/main/docs/manual/assets/pendulo_pdc_setor_referencia.csv)

</details>
