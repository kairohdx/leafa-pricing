# Simulador de catálogo

Feat 02 adiciona cálculo em runtime de custos, preço de referência e cenários comerciais. Nenhum preço derivado é persistido. Alterações nos materiais, etapas, composição, regra ou perfil de taxas afetam o próximo cálculo. Vendas e snapshots históricos mantêm o comportamento anterior.

## Perfil comercial

Cada empresa pode manter um perfil `tiktok_shop` com taxa percentual obrigatória, valor fixo obrigatório, teto opcional dessa parcela percentual e faixas de preço. Cada faixa tem limite inferior inclusivo, limite superior exclusivo (a última faixa não tem limite superior), comissão percentual e tarifa fixa. As faixas devem começar em zero, ser contíguas e ter percentuais combinados abaixo de 100%. Não há configuração inicial embutida. Administradores mantêm o perfil em `/marketplace-fee-profiles`; usuários autenticados podem consultá-lo.

As taxas de referência encontradas no Seller Center não são aplicadas automaticamente. O cadastro é editável, pois condições comerciais variam por conta e podem mudar. A API usada aqui não consulta o marketplace.

## Rotas e entradas

- `GET /catalog-simulation`: resumo paginado de produtos ativos, com `page`, `page_size`, `search` e `reference_discount` (percentual, padrão 25). Calcula custo, preço da regra associada e ganho estimado sem desconto e com o desconto de referência.
- `POST /catalog-simulation/preview`: simulação de 1 a 100 produtos em lote. `products` contém `product_id` e, opcionalmente, `announced_price`. `discounts` informa de 1 a 50 descontos diferentes. `promotion_discount_percent` é o desconto usado na recomendação de preço.
- `POST /marketplace-fee-profiles`: cria o perfil comercial e sua lista completa de `bands`.
- `PATCH /marketplace-fee-profiles/{id}`: altera parâmetros; quando `bands` é enviado, ele substitui a lista inteira.
- `GET /marketplace-fee-profiles` e `GET /marketplace-fee-profiles/{id}` consultam os perfis; `DELETE /marketplace-fee-profiles/{id}` remove o perfil.

Exemplo de criação de perfil:

```json
{
  "marketplace_key": "tiktok_shop",
  "mandatory_percent": "0",
  "mandatory_fixed_fee": "0",
  "bands": [
    {"minimum_price": "0", "maximum_price": "50", "commission_percent": "10", "fixed_fee": "4"},
    {"minimum_price": "50", "maximum_price": null, "commission_percent": "6", "fixed_fee": "6"}
  ]
}
```

Exemplo de prévia:

```json
{
  "products": [{"product_id": "00000000-0000-0000-0000-000000000001"}],
  "discounts": ["0", "25"],
  "promotion_discount_percent": "25",
  "target_gain": {"kind": "fixed", "value": "4"},
  "conditional_scenarios": [{"name": "Live e afiliado", "expenses": [
    {"name": "Live", "fixed_amount": "1"},
    {"name": "Afiliado", "percent": "10"}
  ]}]
}
```

`target_gain.kind` aceita `fixed` (valor de ganho unitário) ou `markup_percent` (percentual sobre o custo). `pricing_override` aceita `strategy_key` e `parameters` para testar uma estratégia temporária. O preço utilizado na prévia é escolhido nesta ordem: preço anunciado enviado para o produto, preço da regra temporária, preço calculado pela regra associada ao produto. `reference_price` continua sendo sempre a saída da regra associada, permitindo comparar os cenários com ela.

## Consulta operacional

- `POST /operational/pricing/groups` recebe `page`, `page_size`, `search`, `discount` e `expenses`. Busca encontra grupos em que pelo menos um produto ativo corresponde ao nome ou código e mantém a contagem de todos os membros. Retorna `total` de grupos e `total_products` dos grupos encontrados. O produto de menor UUID representa o grupo. A página é ordenada pelo nome do representante e UUID.
- `GET /operational/pricing/groups/{group_id}/members` lista os membros, com `page` e `page_size`. Grupos com assinatura ou representante obsoleto retornam 404. Alterar apenas o custo de um insumo atualiza o resultado sem mudar a identidade estrutural do grupo.
- `POST /operational/pricing/groups/{group_id}/preview` recebe o contrato de prévia com apenas o produto representante. Também retorna 404 quando o grupo mudou.

As assinaturas são calculadas em CTEs por empresa. O grupo diferencia material, quantidade física, dimensão, etapa, quantidade e ID/versão da regra efetiva. SQLite usa uma função escalar de inteiros para reduzir a fração sem overflow. PostgreSQL usa multiplicação `numeric`, `gcd` e `div` com o mesmo resultado exato. A consulta processa os candidatos antes da paginação e carrega custos apenas dos representantes da página. A chave derivada contém UUID do representante e hash da assinatura. [Funções numéricas do PostgreSQL 17](https://www.postgresql.org/docs/17/functions-math.html).

Na prévia, `applied_expenses` inclui despesas selecionadas no ganho, nos limites e na recomendação do cenário. `conditional_scenarios` compara até 12 cenários absolutos no mesmo preço e desconto. `estimated_gain` considera as taxas obrigatórias e `gain_after_all_conditional_expenses` incorpora as despesas selecionadas. `total_fees_with_conditional_expenses` fornece o total de deduções em uma única parcela. `calculate_limits: false` permite dispensar limites em consultas de comparação.

`use_rule_target: true` deriva a meta do ganho fixo por unidade, do acréscimo fixo ou percentual, do multiplicador a partir de 1, ou da margem aplicada ao preço de referência antes da promoção. Uma meta explícita tem prioridade. A resposta inclui `target_gain` e `meets_target`. Os parâmetros de `margin_fees` formam o preço de referência. A liquidação estimada usa apenas as taxas efetivas do perfil e as despesas selecionadas.

O limite de desconto é pesquisado em passos de um milionésimo de ponto percentual conforme o contrato. O cálculo trata saltos entre faixas e pequenas quedas de ganho dentro de uma faixa quando duas cobranças arredondadas sobem juntas. O limite indica o maior desconto viável e pode haver descontos inferiores que não satisfaçam a meta. A recomendação aplica o arredondamento comercial da regra temporária ou associada ao preço anunciado. Preços promocionais continuam sendo arredondados a centavos.

Medição sintética local em SQLite em memória: 5.000 produtos com um material e uma etapa cada, distribuídos em 50 grupos. As três páginas de 20 grupos tiveram mediana de 99,2 ms e 10 consultas por página. A consulta de membros teve mediana de 63,6 ms com uma consulta SQL. O pico de alocações Python em uma chamada de lista foi 215,7 KiB, medido com `tracemalloc`. Essa medição cobre o backend e não inclui renderização, memória nativa do SQLite ou equipamento de baixa capacidade.

## Cálculo

O módulo `pricing/engine.py` centraliza o cálculo efetivo após desconto, seleção da faixa, comissão, recebimento, ganho, recomendação do menor preço anunciado e desconto máximo para equilíbrio ou meta. A aplicação carrega produtos, regras, materiais, unidades, etapas e perfil em lote, depois agrega por produto em memória. Um produto inválido ou sem regra/composição/perfil recebe `status=unavailable` e uma razão; isso não interrompe os outros itens.

Taxas do perfil são despesas obrigatórias no ganho padrão. Despesas como live, afiliados ou frete podem ser enviadas em `conditional_scenarios`; as respostas mostram a variação de ganho, sem incluí-las na recomendação padrão de preço.

Os preços efetivos e valores de taxa são arredondados a centavos com `ROUND_HALF_UP`. A busca de preço recomendado examina cada faixa separadamente para tratar saltos na mudança de faixa e valida novamente o resultado após descontos e arredondamentos. Isso é uma estimativa matemática; regras exatas de arredondamento ou elegibilidade do Seller Center devem ser verificadas e refletidas manualmente no perfil.

## Limites desta entrega

Não há integração externa, importação automática de taxas, variantes/SKUs externos, estoque, cache, anúncio ou persistência de preço calculado. A simulação não cria regra nem venda. Custos exibidos separam materiais e etapas de produção; etapa vinculada pode ter quantidade decimal positiva (padrão 1), multiplicando seu custo por peça.


## Refer?ncias comerciais consultadas

O Seller Center publicou a [tarifa de comiss?o da plataforma](https://seller-br.tiktok.com/university/essay?course_type=1&from=search%7BcontentIdParams%7D&identity=1&knowledge_id=24428156307201&role=1), com vig?ncia informada a partir de 15/07/2026 e c?lculo por faixa sobre o pre?o ap?s desconto do vendedor. O [programa de taxas de envio](https://seller-br.tiktok.com/university/essay?knowledge_id=5665577566734097&lang=pt-BR) ? uma condi??o comercial separada e n?o deve ser aplicada como taxa obrigat?ria universal. Estes materiais n?o substituem a confer?ncia das condi??es habilitadas para cada conta. A configura??o inicial, portanto, permanece vazia e edit?vel.
