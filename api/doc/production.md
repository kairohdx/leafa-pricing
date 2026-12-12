# Etapas de produção

Etapas de produção são cadastros reutilizáveis por empresa com custo fixo por unidade do produto, como corte, costura ou estamparia. Cada produto pode ter várias etapas e uma mesma etapa pode ser vinculada a vários produtos. Materiais representam insumos consumidos; serviços representam itens vendidos ao cliente.

## Rotas

Todas as rotas exigem autenticação. Administradores podem cadastrar e editar etapas, vinculá-las e desvinculá-las de produtos. Operadores podem consultar o catálogo e os vínculos.

| Método | Rota | Resultado |
| --- | --- | --- |
| GET | `/production-stages` | Catálogo paginado; aceita `search`, `page` e `page_size` |
| GET | `/production-stages/{stage_id}` | Consulta uma etapa da empresa autenticada |
| POST | `/production-stages` | Cadastra uma etapa e retorna 201 |
| PATCH | `/production-stages/{stage_id}` | Atualiza os campos enviados |
| DELETE | `/production-stages/{stage_id}` | Exclui etapa sem vínculos; retorna 409 se algum produto ainda a usa |
| GET | `/products/{product_id}/production-stages` | Lista vínculos e dados atuais das etapas |
| POST | `/products/{product_id}/production-stages` | Vincula uma etapa existente ao produto; duplicatas retornam 409 |
| DELETE | `/products/{product_id}/production-stages/{link_id}` | Desvincula do produto sem excluir o cadastro |

Exemplo de cadastro:

```json
{
  "name": "Estamparia",
  "cost_per_unit": "6.00",
  "description": "Aplicação da estampa frontal"
}
```

`name` e `cost_per_unit` são obrigatórios; o custo aceita valor não negativo com até duas casas decimais. No PATCH, enviar `null` para campo obrigatório é rejeitado; `description` aceita `null` para limpar a observação.

## Cálculo e histórico

`GET /products/{product_id}/cost` soma o custo proporcional dos materiais e os custos atuais das etapas vinculadas. Alterar o custo de uma etapa afeta os cálculos futuros de todos os produtos vinculados.

Vendas capturam nome e custo da etapa no snapshot de precificação. Alterações, vínculos ou desvínculos posteriores não alteram vendas existentes. O custo não é multiplicado por quantidade de lote: cada valor informado corresponde a uma unidade do produto.


Os v?nculos de etapa aceitam quantidade decimal positiva, padr?o 1, que multiplica o custo por pe?a. Isso representa etapas repetidas em kits sem duplicar o cadastro. Consulte o [simulador de cat?logo](catalog-simulation.md).
