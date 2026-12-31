# Teste físico experimental C80 separado

O treino C80 aprovado em software usava exclusivamente o caminho privado
`allowSoftwareDiagnostic=true`. O patch de abertura física reaproveita a
mesma sessão RVT física já existente, sem alterar o comportamento de
`openPrivateRVT`, fallback, épocas ou perdas. Classificação de adapter é
"hardware_candidate" somente; requer dispositivo físico real e confirmação
do usuário (não coletar nome de dispositivo, IP ou UA).

Em checkout do código aprovado (ou revisão conciliada por Maestro), a
bancada usa o caminho privado, nunca o RPC público. A publicação provisória
reutiliza os workflows existentes: no push da main, após o gate G completo,
`pack.py build` prepara um artefato separado com somente index, fixture,
bundle e manifesto próprio. O publisher de Pages, exclusivamente no canal
preview, baixa o artefato do mesmo run G, verifica source e hashes e instala
em:

https://kozttah.github.io/ControlLab_Web/testes/c80/

A página usa os ativos da preview correspondentes (`../../preview/`).
Antes de treinar, verifica se o manifesto da preview é o mesmo registrado
no pacote, recusando uma página antiga em cache diante de uma nova release.
O publisher confere os quatro arquivos no URL público após implantação.
Não modifica nem recompila manifestos, SW ou artefatos de stable/preview;
não cria outro workflow de deploy. O pacote só é gerado para pushes da main.
Para desativar a página, remova conjuntamente os hooks opcionais de CI e
Pages; o próximo deploy não a inclui. Uma publicação stable também não a
reinstala. Arquivos de teste são independentes de outras páginas estáticas.

Para montar localmente a partir de um checkout com release compilada,
execute os mesmos comandos (não publicar):

```sh
npm --prefix web run build
python tests/performance/webgpu_rvc_c80_physical/pack.py build --package /tmp/c80-package --sha "$(git rev-parse HEAD)"
# Use uma cópia isolada do site Pages já composto com a release em preview/.
python tests/performance/webgpu_rvc_c80_physical/pack.py install --package /tmp/c80-package --site /tmp/pages-site --sha "$(git rev-parse HEAD)"
```

Servir o site composto por HTTPS (ou localhost no computador). A página
registra SHA do manifesto, SHA de origem, ordem e tempos; JSON permanece no
dispositivo (download manual). Nenhum envio de dados do celular.

**Comparação:** cada braço treina seu próprio crítico 40 atualizações e
ator 80 épocas no problema congelado Q01 seed0. O Rust utiliza a ponte
WASM existente e os relatórios de motor efetivo indicam componentes
retidos em Python. A avaliação funcional ocorre fora dos timers pelo
`r80_actor_quality` existente, após o treino, mesmas quatro condições
iniciais. Custos medianos e máximos comparados à política Python
recém-treinada no próprio aparelho, não ao CPython histórico nem a
parâmetros congelados. Os pesos não saem do Worker. Sem exigência de
igualdade interna; uma tripla é só medida inicial, não qualifica Auto.

Os tempos mostram bootstrap e tempo integral da execução (CPU inclui
validações leves existentes; também fornece tempos puros de treinamento
de crítico e ator). WebGPU inclui abertura, compilação, treinamento,
transferência do professor para o ator e encerramento. Não atribuir
diferenças de bootstrap ao ganho de treinamento. Compare ordem inversa
se desejado e condições térmicas similares.

**Não executado em GPU física nesta preparação**. O teste físico depende
de Chrome seguro, metadados de adapter aceitos pelo classificador
existente e heap/dispositivo suficientes. Se a abertura falhar, devolver
JSON parcial; não recorrer à execução em SwiftShader. Não é um teste de
precisão dupla, nem nova autorização para publicação.
