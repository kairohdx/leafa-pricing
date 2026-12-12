# TECH-01.3 — Estabilidade visual, layout e apresentação operacional

Data: 12/12/2026. Branch: `audit/pricing-engine`.

## Resumo

- A interface operacional preserva resultados durante recálculos, parâmetros inválidos e falhas de atualização, identificando quando os dados exibidos estão desatualizados.
- O simulador personalizado mantém o painel de resultados montado, com leiaute em duas colunas em telas amplas e colunas empilhadas em telas menores.
- A apresentação numérica remove zeros insignificantes de quantidades e percentuais, sem alterar os valores mantidos no estado e enviados à API.
- A prévia e a conferência de produtos apresentam os subtotais fornecidos pelo backend.
- As políticas de terminação agora descrevem corretamente o limite mínimo matemático.

## Causas confirmadas

O padrão compartilhado em `ui.tsx` abortava requisições substituídas e impedia que respostas antigas substituíssem o estado mais recente. A instabilidade visual vinha principalmente dos consumidores: escondiam dados anteriores durante o carregamento, deixavam de apresentar conteúdo quando os parâmetros eram inválidos e, em alguns casos, desmontavam condicionalmente toda a área de resultados. No simulador personalizado, isso removia e recolocava o painel a cada recálculo. A mudança de altura resultante podia deslocar o documento e fazer a barra de rolagem aparecer ou desaparecer.

Também foram encontrados estados condicionais semelhantes na prévia de custos, cotação de materiais, configuração e listas de precificação. O trabalho não identificou evidência de que respostas fora de ordem fossem aplicadas pelo hook; o cancelamento e a verificação da consulta atual já protegiam esse fluxo. Os testes novos cobrem a preservação de dados e uma resposta atrasada substituída.

## Correções

### Atualizações assíncronas

`useQuery` passou a aceitar um estado ativo, mantendo a chave estável quando os parâmetros deixam temporariamente de ser válidos. Para a mesma origem de dados, conserva o resultado anterior e o marca como desatualizado enquanto a nova consulta está pendente, desativada ou falha. O indicador diferencia conteúdo desatualizado e erros. O cancelamento e a proteção contra respostas substituídas permanecem ativos.

Os consumidores operacionais aplicam o mesmo padrão em precificação personalizada e agrupada, prévia de produto, cotação de material, seletores e configuração. Conteúdo anterior permanece visível com indicação explícita; placeholders são usados quando ainda não há resultado. No modo econômico, não se dispara consulta automática sem ação do usuário.

### Simulador personalizado

O cabeçalho apresenta produto, SKU quando disponível, custo produtivo e preço de referência. Parâmetros e resultados ocupam duas colunas em telas amplas, com campos agrupados e capacidade de quebra de texto; em telas menores, as colunas empilham naturalmente. O painel de resultado permanece no DOM desde o início da utilização. Resultados anteriores são identificados como desatualizados e não são apresentados como resposta aos novos parâmetros. Os cálculos continuam no backend.

### Apresentação numérica e custos

Quantidades carregadas da API e percentuais exibidos removem apenas zeros decimais finais insignificantes; a normalização é textual e não altera os valores usados para persistência. Valores monetários continuam exibidos com duas casas. Percentuais de resultados exibem até duas casas, enquanto os limites máximos de desconto conservam o truncamento conservador.

Cadastro, edição e conferência usam `material_cost`, `production_cost` e `total_cost` do contrato existente. Nenhum subtotal é calculado pela soma de valores arredondados no frontend. A mensagem de precisão informa que os valores exibidos são arredondados para facilitar a leitura e que os cálculos utilizam a precisão original dos custos.

Os rótulos de terminação passaram a usar “Terminação mínima ,90” e “Terminação mínima ,99”, com explicação de que o preço não cai abaixo do mínimo calculado. Chaves e comportamento matemático foram preservados.

## Adendo — Estabilidade estrutural operacional

### Inventário revisado

| Tela / componente | Observações | Resultado |
| --- | --- | --- |
| Início (`OperationalHome`) | Cartões estáticos; as variações vêm de permissão e são intencionais. | Nenhum salto de dados ou cálculo identificado. |
| Lista de produtos (`ProductList`) | A consulta retinha dados durante a troca de filtro, mas o indicador não marcava a lista como desatualizada. Com lista anterior vazia, o texto de estado vazio podia refletir o filtro novo antes da resposta. | A lista agora indica atualização pendente e usa texto neutro até a resposta confirmar o estado vazio. |
| Cadastro / edição (`ProductWizard`) | O resumo lateral recebia três métricas somente na etapa de preço, aumentando sua altura ao avançar. O SKU opcional também desaparecia da conferência quando vazio. | Métricas de preço permanecem no resumo desde o início, com placeholders; a mensagem de prejuízo reserva uma linha e se expande naturalmente se necessário; a conferência sempre contém uma linha de SKU com “Não informado” quando vazio. |
| Cadastro e edição de material (`MaterialDrawer`) | O resumo da relação de compra só era montado quando todos os três campos estavam válidos; o aviso do custo unitário também surgia apenas durante a requisição. | O resumo reserva duas linhas de texto e mostra instrução neutra até que valor, quantidade e unidade permitam apresentar a relação. O estado do custo unitário reserva uma linha; o valor distingue ausência de cálculo de zero. |
| Insumos (`Materials`, `Stages`) | As listas retêm os dados anteriores; a indicação de atualização já existe. Em uma resposta vazia antiga, a mensagem podia usar o termo da pesquisa nova. Confirmações de alteração compartilhada são condicionais à ação de salvar. | Mensagens vazias passam a ser neutras durante a atualização. Confirmações continuam sendo expansões intencionais. |
| Precificação de catálogo (`ProductsPricing`, `GroupDetails`) | Lista e resultado expandido mantêm os dados e o grupo aberto durante a atualização. Detalhes extensos usam `<details>` nativo, cujo estado aberto permanece enquanto a consulta atualiza a mesma composição. Expansão de produtos vinculados, comparação e despesas são ações explícitas. | Nenhuma desmontagem adicional encontrada nesses fluxos; conteúdo variável e expansão intencional foram preservados. |
| Simulação personalizada (`CustomPricing`, `ProductPicker`) | Painel de resultados e detalhes permanecem montados durante recálculos. Em acesso direto com `?produto=...`, a ausência inicial do produto fazia aparecer o seletor de produtos antes do formulário correto. | A tela mantém o cabeçalho e as duas colunas com placeholders enquanto o produto carrega ou a consulta falha; o seletor aparece apenas quando nenhum produto está selecionado. Detalhes financeiros continuam recolhíveis. |
| Configurações (`FeesSettings`, `RulesSettings`, abas) | As consultas retêm os dados anteriores e sinalizam atualização. Inclusão/remoção de faixa, despesa e estratégia muda o formulário após ação explícita; navegação entre abas substitui o painel intencionalmente. | Nenhum crescimento contínuo em atualização foi identificado. As expansões do formulário continuam associadas às ações do usuário. |
| Campos compartilhados (`Field`) | Mensagens de erro eram inseridas e removidas do fluxo após validação, empurrando os campos seguintes. | Cada campo reserva uma linha tipográfica para erro; mensagens maiores quebram linha e expandem naturalmente. A mensagem continua associada ao controle e não é anunciada quando vazia. |

### Critério aplicado

Os ajustes mantêm estáveis as posições dos dados essenciais e os espaços de estados que surgiam apenas por recálculo ou validação. Placeholders não representam valores ausentes como zero. Mudanças causadas por selecionar um produto, abrir detalhes, escolher uma estratégia, adicionar itens ou confirmar alterações compartilhadas permanecem intencionais e acompanham o conteúdo real. Não foram introduzidas alturas fixas para painéis ou formulários.

## Validação em navegador

Foi adicionado um cenário Playwright com latência simulada, resposta de erro, edição inválida, foco, rolagem, modo econômico, largura desktop (1440 px), notebook (1024 px) e mobile, além de temas claro e escuro. A execução direcionada passou nos projetos desktop e mobile. As capturas geradas em `front/test-results/` foram inspecionadas: o notebook conserva as duas colunas, o mobile empilha os painéis sem rolagem horizontal, e o tema escuro mantém o resultado anterior marcado durante a falha de atualização.

Também passaram os fluxos existentes de agrupamento de preços e despesas, cadastro/duplicação de composição e manutenção do histórico de preços. Os seletores desses testes foram alinhados aos nomes e à navegação atuais da interface.

## Últimos ajustes após validação manual

- As barras de busca não reservam a linha destinada às mensagens de validação dos formulários. Isso corrige o alinhamento do campo com o botão Buscar e o checkbox Mostrar desativados, sem remover a reserva dos demais campos. A mesma correção vale para as barras de busca de materiais, etapas, catálogo e precificação.
- O título “Custo do produto” permanece em uma linha no resumo lateral; em larguras estreitas, o total pode ocupar a linha seguinte sem cortar o conteúdo. O valor monetário de ganho negativo recebe a mesma indicação visual de prejuízo usada nos outros pontos.
- `scrollbar-gutter: stable` foi aplicado ao contêiner de rolagem do documento somente quando há interface operacional (`html:has(.op)`). Assim, a largura de conteúdo não muda quando a barra vertical aparece ou desaparece, e a interface administrativa não recebe a regra.
- O painel de resultado do simulador personalizado mantém uma área compacta de estado em todas as condições. Ela distingue resultado atualizado, carregamento efetivo, parâmetros incompletos, dados anteriores desatualizados, falha e espera por cálculo. O spinner aparece apenas durante requisição ativa; `aria-busy` também reflete somente trabalho em andamento. O modo econômico e `prefers-reduced-motion` desativam a animação.
- Foi criado `docs/ux-guidelines.md` com os padrões de estrutura, conteúdo, atualização, acessibilidade, formatação e linguagem. A convenção diferencia Cadastrar, Alterar, Excluir, Remover e Arquivar pelo efeito de cada ação. O documento toma a simulação personalizada como referência e não propõe refatorar as demais telas.

## Correções residuais após nova validação manual

- A faixa reservada pela rolagem do documento herdava o fundo claro global. O documento e o `body` agora acompanham as cores operacionais nos temas claro, escuro e sistema; `color-scheme` também acompanha o tema para a barra nativa. `scrollbar-gutter: stable` continua ativo, sem ocultar a barra.
- O componente compartilhado `Status` agora renderiza o mesmo spinner visível usado pela simulação personalizada: 20 px, traço mais forte e cor de destaque do tema. Os dois fluxos continuam mostrando-o somente durante requisições reais; a animação é desativada no modo econômico e com movimento reduzido. Os testes usam latência artificial apenas no interceptador Playwright.
- A prévia do cadastro mantém um slot de estado permanente no resumo lateral. A validação em navegador também encontrou variação no cabeçalho quando o placeholder do custo era substituído pelo valor monetário; título e total agora ocupam linhas estruturais estáveis, e a coluna dos valores das métricas reserva espaço desde o primeiro render. Os dados e placeholders continuam visíveis durante recálculos.
- O cenário direcionado do Playwright passou nos projetos desktop e mobile. Com atrasos artificiais de 700 ms na prévia do produto e 900 ms na simulação, verificou spinner e contraste, fundo do gutter e esquema de cores nos dois temas, além da altura do resumo antes/depois da resposta. Também confirmou animação desativada no modo econômico e com movimento reduzido.

## Verificações destes ajustes

- Testes automatizados do frontend: 134 aprovados em 13 arquivos. Incluem o espaço de validação das buscas e os estados de resultado durante atualização e após recálculo.
- TypeScript (`npm run typecheck`): passou.
- ESLint (`npm run lint`): passou.
- Build de produção (`npm run build`): passou.
- `git diff --check`: passou.
- Os 8 cenários Playwright registrados acima pertencem à validação anterior do TECH-01.3; não foram reexecutados neste adendo. A validação visual continua a cargo do responsável pelo projeto.

## Arquivos alterados

- `front/src/operational/ui.tsx`
- `docs/ux-guidelines.md`
- `front/src/operational/Pricing.tsx`
- `front/src/operational/Products.tsx`
- `front/src/operational/Supplies.tsx`
- `front/src/operational/Settings.tsx`
- `front/src/operational/catalog.tsx`
- `front/src/operational/RuleEditor.tsx`
- `front/src/operational/strategies.ts`
- `front/src/operational/operational.css`
- `front/src/operational/pricing.css`
- `front/src/operational/operational.test.tsx`
- `front/src/operational/pricing.test.tsx`
- `front/src/operational/RuleEditor.test.tsx`
- `front/e2e/operational.spec.ts`
- `api/doc/audits/tech-01-3-operational-interface.md`

## Testes e verificações

- Backend `pytest`: 315 aprovados, 2 ignorados; 1 aviso.
- Ruff (`python -m ruff check app tests`): passou.
- Frontend (`npm test -- --reporter=dot`): 134 aprovados em 13 arquivos após os últimos ajustes.
- TypeScript (`npm run typecheck`): passou.
- ESLint (`npm run lint`): passou.
- Build (`npm run build`): passou.
- E2E (`operational.spec.ts` e `pricing.spec.ts`): 8 aprovados em desktop e mobile.
- `git diff --check`: passou.

## Riscos e pendências

A retenção de resultado está limitada à mesma origem de consulta; consultas de produtos ou recursos diferentes não compartilham dados. O resultado retido é sempre sinalizado como desatualizado. A estabilidade foi verificada nos fluxos cobertos pelos testes e em larguras representativas; a validação visual ampla de interface continua a cargo do responsável pelo projeto.
