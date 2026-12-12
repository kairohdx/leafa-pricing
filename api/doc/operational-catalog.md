# Catálogo operacional

A interface operacional usa a sessão e o isolamento por empresa da API existente. Consultas e prévias exigem autenticação. Alterações de catálogo e de taxas exigem perfil de administrador.

## Produtos

| Rota | Resultado |
|---|---|
| `GET /operational/products` | Página com os campos de `ProductSummary`, custo unitário em `total_cost`, `reference_price` e `can_delete`. Aceita `page`, `page_size`, `search` (nome ou SKU) e `archived` (padrão `false`). |
| `GET /operational/products/{id}` | Detalhe com os campos de `ProductRead`, as fichas dos materiais em `material_records` e a regra em `pricing_rule`. |
| `POST /operational/products` | Cria identificação, regra e composição em uma transação. Responde com `ProductRead` e HTTP 201. |
| `PUT /operational/products/{id}` | Atualiza o produto ativo e substitui sua composição em uma transação. Preserva os IDs dos vínculos mantidos. Responde com `ProductRead`. |
| `POST /operational/products/preview` | Simula a composição recebida e retorna totais e custo de cada item. |
| `DELETE /operational/products/{id}` | Exclui o produto e seus vínculos de composição quando nenhuma linha de venda o referencia. Retorna HTTP 204 ou 409 caso exista referência. |

Cadastro e atualização recebem um corpo completo:

```json
{
  "name": "Camiseta tradicional M",
  "sku": "CAM-M",
  "description": null,
  "pricing_rule_id": null,
  "materials": [
    {"material_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "quantity": "125", "unit_code": "g"}
  ],
  "production_stages": [
    {"production_stage_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "quantity": "1"}
  ]
}
```

`sku`, `description` e `pricing_rule_id` são opcionais. Os dois arrays são obrigatórios e podem ser vazios. Uma prévia aceita o mesmo corpo com `discount` opcional (padrão `0`). Ao pré-visualizar uma edição, use também `product_id` para informar o produto em edição. A atualização permite conservar uma regra desativada ou um material desativado já vinculado com a mesma quantidade e unidade. Vincular novamente um registro desativado em outra composição é rejeitado.

A resposta da prévia contém `total_cost`, `reference_price`, `effective_price` (após o desconto), `estimated_gain`, `reason`, `materials[{material_id,cost}]` e `production_stages[{production_stage_id,cost}]`. Campos monetários são strings decimais ou `null` quando indisponíveis. A ausência de perfil comercial só impede o ganho estimado. A prévia usa o catálogo atual e a regra recebida, sem criar registros. A referência usa a regra explicitamente selecionada. O perfil vigente fornece as taxas deduzidas no ganho. Os parâmetros da estratégia `margin_fees` continuam afetando a formação da referência.

Para duplicar um produto, consulte `GET /operational/products/{id}`, copie os valores de composição, limpe o SKU e envie um novo cadastro. Para desativar ou reativar, use `POST /products/{id}/archive` ou `POST /products/{id}/restore`. O histórico de vendas usa os snapshots gravados na venda.

Uma lista ou vínculo de material inválido retorna HTTP 422. Os erros específicos seguem `field_errors`, com caminhos como `body.materials.0.unit_code` e códigos como `incompatible_unit`, `not_found`, `duplicate` e `archived`. Valores de compra, de composição ou de taxa inválidos são rejeitados pela validação decimal dos contratos.

## Insumos

- `GET /operational/materials` acrescenta `unit_cost` e `product_count` à página de materiais. Aceita `page`, `page_size`, `search` (nome ou SKU) e `archived` (padrão `false`).
- `GET /operational/production-stages` acrescenta `product_count` à página de etapas. Aceita `page`, `page_size` e `search` (nome).
- `POST /operational/materials/preview` recebe `purchase_unit_code`, `purchase_quantity` e `purchase_cost` e retorna `{unit_cost}`. Por exemplo, R$ 25,30 por 100 unidades retorna `"0.253"` por unidade. A resposta preserva frações de centavo.

Contagens incluem produtos desativados que ainda têm o vínculo. As rotas existentes de criação e edição de materiais, embalagens e etapas continuam sendo usadas. Use a unidade real da compra mesmo quando a quantidade for fornecida em um pacote. O cadastro da embalagem de compra é opcional. Ele serve para descrever uma apresentação do material e tem custo proporcional, calculado separadamente do custo da composição.

## Despesas adicionais

O perfil em `/marketplace-fee-profiles` inclui `conditional_expenses`. Cada entrada usa `{name,percent,fixed_amount,percent_cap}`, com valores monetários e percentuais enviados em texto decimal. Uma parcela percentual incide sobre o preço com desconto e aceita teto opcional. Até dez despesas com nomes únicos podem ser configuradas por empresa. Inclua cada cobrança em apenas uma categoria, obrigatória ou adicional. Os campos obrigatórios do perfil são valores agregados e a API não identifica quais cobranças comerciais os compõem.

`PATCH` substitui toda a lista quando recebe `conditional_expenses`. Omitir o campo mantém a lista. Enviar `[]` a limpa. Os valores ficam no perfil existente, são registrados na auditoria e ficam disponíveis para a interface selecionar em cenários. O cadastro de uma despesa não a aplica automaticamente à simulação.

Erros de faixas indicam o índice enviado em `body.bands.N`. Os códigos incluem `band_start_at_zero`, `band_max_greater_than_min`, `last_band_open_ended`, `bands_contiguous` e `combined_rate_less_than_100` para a soma de percentuais.

## Catálogo de unidades

Para instalar as unidades padrão sem ativar dados de demonstração, rode a partir de `api` após as migrations:

```sh
python -m app.scripts.units_catalog seed
```

A operação é idempotente. Reutilize `/units` e `/unit-dimensions` para filtros por dimensão. O backend converte quantidades compatíveis no cálculo proporcional do custo, por exemplo 125 g de uma compra de 1 kg por R$ 70,00 custam R$ 8,75.
