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
