# Simulação de catálogo e custo de produção

> Rascunho de escopo discutido. Este arquivo é local e permanece fora do commit.

## Problema

Uma loja precisa saber quanto cobrar por um produto depois de considerar os custos para produzi-lo, o desconto que pretende oferecer e uma estimativa das taxas do canal de venda. O foco inicial é a loja TikTok da mãe do usuário, especialmente produtos como camisetas.

O simulador deve facilitar uma resposta prática: **que preço anunciado preciso colocar para que, depois do desconto e das taxas estimadas, sobrem o lucro fixo ou o acréscimo sobre o custo que defini?**

## Escopo inicial

### Custos do produto

O custo unitário do produto será formado por componentes de materiais e etapas de produção:

- Material: camisa sem estampa, tecido, embalagem ou outro item consumido.
- Etapa de produção: corte, costura, estamparia e outros trabalhos necessários para concluir o produto.

Cada etapa terá um custo monetário por peça na primeira versão. O cadastro de materiais continuará descrevendo itens e unidades de medida. As etapas de produção serão um conceito separado, pois representam trabalho ou processamento. Os serviços que já existem no app continuam representando serviços vendidos ao cliente.

Exemplo:

| Componente | Custo por peça |
| --- | ---: |
| Camisa sem estampa | R$ 30,00 |
| Costura | R$ 8,00 |
| Estamparia | R$ 6,00 |
| **Custo total estimado** | **R$ 44,00** |

Custos por lote, tempo de máquina/trabalho, perdas de produção e estoque de materiais podem ser avaliados depois.

### Perfil de venda TikTok

O primeiro perfil de canal será um perfil TikTok estático e editável. Ele guardará as regras usadas na estimativa; não depende de conectar a conta da loja.

Como referência inicial, a documentação pública do TikTok Shop informa a seguinte estrutura brasileira, calculada sobre o preço após o desconto do vendedor:

| Preço após desconto do vendedor | Comissão de referência | Taxa fixa de referência |
| --- | ---: | ---: |
| Abaixo de R$ 50,00 | 10% | R$ 4,00 por item |
| A partir de R$ 50,00 | 6% | R$ 6,00 por item |

O TikTok informa que o desconto financiado pela plataforma fica fora dessa base de cálculo. A tabela pode mudar; como o perfil é estático, seus valores devem ser editáveis. Esta referência deve ser conferida novamente no momento de implementar a funcionalidade. Fonte: [regras de comissão do TikTok Shop](https://seller-br.tiktok.com/university/essay?knowledge_id=24428156307201).

Taxas opcionais de programas, frete ou afiliados ficam fora do cálculo inicial, a menos que sejam explicitamente adicionadas ao perfil mais adiante. O resultado é uma estimativa; diferenças para a liquidação real são aceitáveis.

### Meta de lucro

O usuário poderá escolher uma destas metas:

- **Lucro fixo:** por exemplo, R$ 4,00 líquidos por peça depois do desconto e das taxas estimadas.
- **Acréscimo percentual sobre o custo (markup):** por exemplo, custo de R$ 100,00 com 25% de acréscimo resulta em preço-base de R$ 125,00 antes de desconto e taxas.

O significado do percentual está definido como markup sobre o custo, não como margem percentual da venda.

### Desconto e cálculo

O cenário informa um desconto financiado pelo vendedor, como 25%. O simulador procura o menor preço anunciado que atinge a meta escolhida depois do desconto e das taxas do perfil.

Para cada preço possível:

```text
preço após desconto = preço anunciado × (1 − desconto)
taxa estimada = preço após desconto × comissão da faixa + taxa fixa da faixa
lucro estimado = preço após desconto − taxa estimada − custo total do produto
meta percentual de lucro = custo total do produto × percentual de markup
```

Como a taxa fixa e a comissão podem mudar por faixa de preço, o cálculo deve verificar a faixa aplicável ao preço após o desconto. O preço sugerido será arredondado para cima ao centavo para não ficar abaixo da meta por arredondamento.

### Tela de simulação

Nova tela de simulação do catálogo com uma visão em tabela dos produtos e dos resultados do cenário. Para cada item, apresentar:

- preço atual de referência do catálogo, quando disponível;
- preço anunciado recomendado;
- preço estimado após o desconto;
- custo total unitário e composição dos custos;
- comissão e taxa fixa estimadas;
- lucro estimado por peça e acréscimo percentual sobre o custo.

A tela permite informar a meta de lucro e o desconto do cenário, usando o perfil TikTok. O resultado mostra a comparação de preço “de/para” e permite inspecionar como cada custo e taxa contribuiu para a estimativa.

## Fora do escopo inicial

- Integração OAuth/API com TikTok ou Shopee.
- Importação de pedidos, extratos ou liquidações.
- Atualização automática de taxas.
- Publicação ou sobrescrita de preços no marketplace.
- Sincronização de catálogo, estoque, campanhas ou promoções.
- Painel BI/telemetria própria, análise de vendas reais e conciliação de lucro.
- Regras de custo por lote, mão de obra por tempo, perdas ou estoque avançado.

Uma futura integração TikTok poderá ser avaliada para consultar dados financeiros por transação e compará-los com estimativas. A API financeira documentada fornece valores associados a pedidos pendentes ou liquidados; não será tratada nesta entrega como fonte de uma tabela geral de taxas para vendas futuras.

## Critérios de aceite propostos

1. É possível associar a um produto materiais e mais de uma etapa de produção.
2. O sistema calcula o custo total unitário somando esses componentes.
3. É possível simular o catálogo com meta de lucro fixo ou markup percentual e um desconto do vendedor.
4. Para cada produto, o resultado estima o preço anunciado necessário, o preço após desconto, as taxas e o lucro por peça.
5. As faixas de taxa são aplicadas com base no preço pós-desconto informado pelo perfil TikTok.
6. A tela deixa claro que os valores são estimativas e exibe a regra de taxa usada.
7. Nenhum preço é enviado ou alterado na loja.

## Questões para detalhar no desenho de interface

- Como tratar tamanhos ou variações que tenham custos diferentes.
- Como editar o custo de uma etapa de produção depois de já associá-la a produtos.
- Se a tabela do catálogo deve permitir salvar cenários ou apenas recalcular em tempo real.
- Qual preço do produto existente será usado como “preço atual” de comparação, caso haja mais de uma referência.
