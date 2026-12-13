# Diretrizes de interface operacional

Este documento registra os padrões consolidados durante o TECH-01.3. O simulador personalizado de preços é a referência inicial para aplicá-los em novas telas e em refatorações pontuais. As diretrizes não implicam uma refatoração geral da interface.

## Estrutura e atualização

- Prefira **estrutura permanente, conteúdo variável e expansão intencional**. Indicadores, métricas principais e posições de resumo devem continuar previsíveis quando os dados mudam.
- Agrupe informações relacionadas em layouts compactos, com hierarquia visual clara e sem repetir a mesma explicação em vários lugares.
- Durante carregamentos e recálculos, preserve os dados e o conteúdo já apresentados para a mesma consulta. Marque explicitamente resultados antigos para que não pareçam atuais.
- Reserve uma área compacta para estados de carregamento, atualização, ausência de parâmetros e falha. Use spinner discreto apenas enquanto uma requisição está efetivamente em andamento.
- Use placeholders neutros para informações indisponíveis. Diferencie ausência de informação de valores numéricos iguais a zero.
- Mantenha resumos curtos e previsíveis. Evite que painéis laterais cresçam continuamente à medida que formulários são preenchidos.
- Apresente detalhamentos extensos em áreas recolhíveis. A abertura ou o fechamento deve resultar de uma ação intencional e o estado aberto deve sobreviver a atualizações do mesmo conteúdo.
- Preserve foco, posição do cursor e rolagem durante alterações de estado. Não remonte controles editáveis sem necessidade.
- Evite mudanças de altura provocadas apenas por validação ou estados transitórios. Reserve espaço quando a informação previsivelmente aparecer; deixe textos maiores quebrarem e expandirem naturalmente.

## Números e linguagem

- Remova zeros decimais finais que não alteram o valor exibido, sem modificar os dados mantidos nem a precisão enviada ao serviço.
- Exiba valores monetários com duas casas decimais. Percentuais e quantidades podem omitir apenas casas finais insignificantes.
- Trate cada valor monetário como uma unidade visual indivisível: símbolo, sinal negativo e quantia permanecem na mesma linha. Use o componente compartilhado `MoneyValue` (ou o equivalente do contexto) com `white-space: nowrap` aplicado somente ao valor, além de espaço não separável entre símbolo e quantia. Não aplique `nowrap` à célula ou ao contêiner inteiro; deixe tabela, card ou resumo adaptar o restante do layout.
- Use linguagem operacional, direta e didática. Explique o efeito para a pessoa usuária e evite referências a backend, API, contratos ou detalhes internos.
- Diferencie ganho estimado, custos, taxas, recebimento e valores após despesas conforme o significado real dos dados disponíveis. Não apresente um valor como lucro líquido se ele não representar esse conceito.
- Não replique cálculos financeiros já fornecidos pelo fluxo de dados. Se uma informação necessária não estiver disponível, indique a limitação em vez de inventá-la.

## Componentes, responsividade e acessibilidade

- Prefira componentes pequenos e componíveis, com responsabilidades claras e sem duplicar regras de negócio.
- Use Grid e Flexbox para alinhar conteúdo e permitir que textos quebrem naturalmente. Evite alturas fixas arbitrárias e cortes de conteúdo.
- Mantenha a hierarquia e a ordem de leitura em larguras menores; controles devem continuar legíveis e utilizáveis por toque.
- Associe mensagens de erro aos campos e mantenha o foco direcionado ao primeiro campo inválido. Evite mensagens duplicadas do navegador e da aplicação sem enfraquecer a validação.
- Anuncie estados assíncronos com regiões acessíveis e `aria-live` apropriado; use `aria-busy` somente enquanto o trabalho está em andamento.
- Respeite as preferências de movimento reduzido e o modo econômico. Animações devem ser discretas e nunca necessárias para compreender um estado.

## Nomenclatura de ações

Escolha o verbo pelo efeito real da operação. A convenção orienta novas implementações e alterações pontuais; não exige renomear indiscriminadamente toda a interface existente.

| Verbo | Significado |
| --- | --- |
| **Cadastrar** | Criar e registrar uma nova entidade. |
| **Alterar** | Modificar os dados de uma entidade existente. |
| **Excluir** | Apagar uma entidade, encerrando sua existência no sistema conforme as regras aplicáveis. |
| **Remover** | Desvincular ou retirar um item de uma seleção ou composição, sem afirmar que a entidade de origem foi apagada. |
| **Arquivar** | Desativar ou retirar do uso corrente preservando a entidade e seu histórico. |

Use rótulos específicos para o objeto e para o resultado esperado quando isso ajudar a evitar ambiguidade, por exemplo, “Remover etapa do produto” ou “Arquivar material”.


## Dependencias e operacoes compartilhadas

- Antes de arquivar, remover ou alterar um cadastro compartilhado, explique quais registros ativos serao afetados e ofereca consulta paginada quando a lista for extensa.
- Use as dependencias retornadas pelo servico. Nao estime contagens no navegador nem interprete mensagens de erro para reconstruir relacoes.
- Apresente bloqueios e confirmacoes na mesma camada de dialogo da acao. Mantenha a mensagem, os nomes relacionados e as acoes visiveis sem abrir um dialogo aninhado.
- O arquivamento preserva o historico e nao deve remover dependencias automaticamente. Oriente a pessoa a corrigir ou desvincular as dependencias primeiro.
- Permita corrigir cadastros arquivados quando a permissao permitir; valide novamente as relacoes antes de restaura-los.
- Mostre dependencias operacionais ativas como bloqueios. Registros arquivados e snapshots historicos devem permanecer consultaveis sem impedir a manutencao do catalogo.

## Confirmações, dependências e ciclo de vida

- Reutilize a mesma estrutura de confirmação operacional, com cabeçalho, corpo e rodapé separados. No desktop, centralize o modal; em telas pequenas, adapte-o como bottom sheet.
- Mantenha as ações na região inferior do diálogo durante carregamentos, erros e mudanças no conteúdo. Confirmações simples devem ocupar apenas o espaço necessário; diálogos de impacto reservam espaço para até três registros e rolam o corpo quando necessário.
- Use as variantes semânticas existentes: cancelar e voltar são neutros, salvar e restaurar são primários, arquivar usa atenção ou perigo conforme o padrão operacional.
- Diferencie seletores exclusivos de estado, como abas “Ativos” e “Arquivados”, de checkboxes que incluem uma opção adicional. O rótulo deve corresponder ao efeito do controle.
- Preserve consulta, filtros, paginação e formulários ainda não salvos ao abrir uma consulta auxiliar. A consulta deve permanecer no mesmo contexto operacional e oferecer retorno explícito.
- Contextualize listas vazias conforme o estado e a pesquisa atuais; não convide a cadastrar quando a pessoa está consultando registros arquivados.
- Verifique restrições de unicidade antes de avançar quando isso reduzir retrabalho, sem substituir a validação transacional do serviço. Mostre o erro no campo e direcione o foco.
- Use códigos de erro estruturados para distinguir conflitos de SKU, dependências arquivadas, versões concorrentes e falhas de integridade. Mensagens devem explicar a causa e orientar a resolução.
- Apresente valores monetários como unidades visuais indivisíveis: símbolo, sinal negativo e quantia devem ficar na mesma linha, inclusive em tabelas, cards, resumos e resultados de simulação. Use separadores não quebráveis entre o sinal e o símbolo e entre o símbolo e a quantia; prefira o componente compartilhado de valor monetário quando houver controles ou conteúdo adjacente. Evite aplicar `white-space: nowrap` à célula ou ao contêiner inteiro.
