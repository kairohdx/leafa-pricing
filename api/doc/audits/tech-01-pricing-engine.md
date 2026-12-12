# TECH-01 — Auditoria matemática e técnica do motor de precificação

Data: 12/12/2026. Auditoria de leitura: nenhuma regra de produção, fórmula, contrato, persistência ou interface foi alterada. Evidências adicionadas apenas em api/tests/test_tech01_pricing_audit.py; benchmark em api/doc/audits/benchmark_pricing_solver.py.

## Síntese

O motor usa Decimal para os cálculos de negócio e Fraction/aritmética inteira para as buscas de preço. Os solvers comerciais evitam varredura centavo a centavo: subdividem intervalos e usam somas de pisos para contar os efeitos de arredondamentos. Nos diagnósticos limitados comparados à enumeração independente, os resultados foram mínimos e corretos. O benchmark local permaneceu abaixo de 1 ms para todos os casos.

Há uma divergência confirmada no ganho zero: o solver inverso e fixed_gain aceitam recebimento líquido negativo por menos de meio centavo porque o ganho exposto é arredondado para R$ 0,00; markup_fees e margin_fees exigem ganho exato suficiente. Há também incompatibilidade entre as terminações comerciais atuais e a regra futura aprovada no pedido: os cálculos atuais avançam ao próximo real se a terminação exata não for atingida, mesmo quando os centavos já são iguais ou superiores ao sufixo escolhido.

O contrato da prévia operacional do cadastro fornece custo total e linhas de materiais/produção, mas não fornece seus subtotais. O backend já agrega esses valores para simulação de catálogo. A tela de cadastro não consegue exibir subtotais corretos usando apenas o contrato atual sem somar linhas monetárias já arredondadas.

## 1. Estratégias, contratos e execução

domain.py tipa sete chaves persistidas e oito variantes de parâmetros, pois margin_fees aceita origem manual ou perfil:

| Estratégia | Fórmula / alvo | Taxas | Execução |
| --- | --- | --- | --- |
| markup_percent | custo * (1 + percentual/100) | Sem perfil comercial | Fórmula direta; commercial_round |
| target_margin | custo / (1 - margem/100) | Sem perfil comercial | Fórmula direta; margem <100% |
| margin_fees manual | (custo + custo fixo)/(1 - (margem + taxas)/100) | Percentual manual não arredondado como comissão | Fórmula direta; soma <100% |
| margin_fees perfil | Preço mínimo que atende à margem após taxas | Comissão por faixa, percentual obrigatório capado e tarifas fixas | resolve_commercial_price → _first_commercial_cents |
| markup_fees | Preço mínimo que atende ao acréscimo sobre custo total com taxas | Mesmo perfil comercial | resolve_commercial_price → _first_commercial_cents |
| cost_multiplier | custo * multiplicador | Sem perfil comercial | Fórmula direta; multiplicador >0 |
| fixed_addition | custo + acréscimo | Acréscimo antes das taxas; não garante ganho após taxas | Fórmula direta |
| fixed_gain | minimum_announced_price(custo, 0, fixed, ganho, perfil) | Taxas obrigatórias do perfil; requer perfil; despesas condicionais não formam preço | first_gain_cents; repete busca para a política de arredondamento |

validation.py valida a chave e o conjunto estrito de parâmetros. strategy_key_for e serialize_strategy_parameters preservam nomes internos. PricingRule armazena strategy_key em String(60), parameters em JSON e version inteiro. service.py valida criação/edição e atualiza versão; vendas restauram chave e parâmetros do snapshot pelo parser compartilhado. Não foi necessária migração de banco para fixed_gain. Não encontrei segundo algoritmo financeiro para essas estratégias.

Pontos centrais: PricingEngine.calculate, _calculate_with_profile, settlement, minimum_announced_price, maximum_discount em engine.py; resolve_commercial_price, _first_commercial_cents, _first_net_cents, _split_capped_rates e first_gain_cents em solver.py. Simulação de catálogo reutiliza motor e solvers. Limite de desconto procura a grade percentual de seis casas por busca binária e confirma o candidato pela liquidação real.

Taxas individuais percentuais (comissão, taxa obrigatória e despesas condicionais) são arredondadas separadamente a centavos por ROUND_HALF_UP. Caps são aplicados depois do arredondamento. Tarifas fixas somam sem arredondamento adicional. O recebimento é arredondado a centavos; _gain arredonda também recebimento menos custo e normaliza zero arredondado. A meta fixa da simulação inversa sobe para centavos com ROUND_CEILING. Faixas são escolhidas pelo preço efetivo; recomendações com desconto revalidam preço e faixa e podem continuar buscando se o candidato não atender.

## 2. Precisão, persistência e serialização

1. Persistência: ScaledDecimal armazena inteiros escalados. Custos de material/produção e tarifas fixas têm escala 2; quantidades, escala 6; percentuais do perfil, escala 6. O tipo rejeita valores que não cabem exatamente na escala e no inteiro assinado de 64 bits. Parâmetros de regra ficam em JSON como strings.
2. Entrada: money.decimal rejeita float, bool, valores negativos, NaN/infinito, valores acima de MAX_MONEY e escala acima de 12. Os caminhos analisados não convertem dinheiro para float.
3. Composição: conversão de unidades preserva razão inteira e divide com contexto local 50; custo de componentes e totais também usa contexto 50. Multiplicação do custo por quantidade de etapa é coberta por contexto 50 em product_costs e na prévia operacional, mas em product_cost é executada fora de localcontext. As escalas persistidas atuais limitam o risco, mas os caminhos deveriam permanecer consistentes caso as escalas mudem.
4. Motor: fórmulas diretas usam contexto 50, liquidação 60. Solver usa Fraction e inteiros em centavos; percentual com precisão até 12 casas é convertido para escala 10^14, evitando aproximação binária.
5. API: resultados comuns preservam Decimals como strings. Ganho, taxas e valores monetários de leitura são serializados com duas casas em money_text. Alguns custos base e parâmetros permanecem strings com precisão. Na simulação de catálogo, exact_base_cost é interno e não faz parte do resumo usado pela UI.
6. Frontend: canonicalDecimal mantém texto e escala, decimal remove zeros insignificantes finais (10.000000 → 10, 10.120000 → 10,12); money exibe duas casas usando dígitos inteiros/BigInt. Pricing.tsx trunca o limite de desconto para duas casas em vez de arredondar para cima. Outros percentuais de simulação podem exibir as casas significativas recebidas. Não observei recálculo financeiro no frontend desses fluxos.

Custos convertidos e compostos podem ter subcentavos e o motor os utiliza internamente. A prévia de cadastro, entretanto, serializa total e custos de cada linha a duas casas. Somar essas linhas no frontend pode divergir do total calculado antes de arredondar.

## 3. Auditoria dos solvers

test_tech01_pricing_audit.py adiciona cinco testes determinísticos que comparam _first_net_cents e _first_commercial_cents com referência exaustiva independente em intervalos pequenos, verificam minimalidade local e preservam a evidência de ganho zero. Todos passaram. Isso é evidência reproduzível nos domínios finitos testados, não prova formal para o intervalo até MAX_MONEY.

_first_net_cents usa um limite agregado e limita a diferença entre taxas separadamente arredondadas; _floor_sum conta os carregamentos de arredondamento e permite descartar intervalos sem solução. _first_commercial_cents aplica o mesmo princípio a razão retida e custos fracionários e pode pesquisar grades por step/offset. _split_capped_rates cria fronteiras nos centavos em que cada taxa atinge o cap arredondado. O solver percorre faixas comerciais por intervalo; recomendações com desconto confirmam o resultado com a liquidação real.

### F-01 — Divergência confirmada na semântica de ganho zero (média)

Reprodução em test_fixed_gain_zero_exposes_cent_rounded_target_semantics:

- Custo interno: R$ 16.712805309734513.
- Comissão: 10%; tarifa fixa: R$ 4,00; alvo: R$ 0,00.
- fixed_gain retorna R$ 23,01. Comissão arredondada: R$ 2,30; recebimento: R$ 16,71.
- Recebimento menos custo: -R$ 0,002805309734513; _gain expõe R$ 0,00.
- markup_fees com percentual zero retorna R$ 23,02.

first_gain_cents usa condição especial floor(threshold)+1 para alvo zero, correspondendo ao ganho arredondado/não negativo de _gain. _first_commercial_cents exige ganho agregado exato não negativo. Assim, o primeiro satisfaz a convenção monetária exibida, mas não a desigualdade exata “preço − custo − taxas >= 0” quando o custo contém subcentavos. Alvo positivo também é elevado ao próximo centavo por target_gain. Isso deve ser tratado como decisão de domínio: comparar meta com ganho exibido em centavos ou com ganho exato. Não alterar sem decisão. Depois, uniformizar e testar limites abaixo/acima de meio centavo em todas as estratégias.

### F-02 — Terminações comerciais divergentes da regra aprovada

money.commercial_round usa floor(valor)+.90/.99 e avança um real se o candidato for menor que o preço. Logo ending_90 leva 32,91 e 32,99 a 33,90; ending_99 leva 32,90 e 32,91 a 32,99. O requisito futuro diz preservar centavos que já satisfazem a terminação selecionada. A grade step=100, offset=90/99 de solver.py representa somente finais exatos, não uma faixa elegível.

Proposta futura: representar terminações elegíveis como classes de centavos — 90 a 99 para ending_90 e 99 para ending_99 — e encontrar o primeiro candidato em cada classe, segmento de taxa e faixa; escolher o menor que satisfaça a meta, validando-o pela liquidação. Em mudança de faixa, continuar para a seguinte. Nenhuma correção foi implementada nesta auditoria.

## 4. Benchmarks reproduzíveis

Executado de api/ com python doc/audits/benchmark_pricing_solver.py; Python 3.13.3, Windows 11 10.0.26300, Decimal default precision 28. Cada caso teve aquecimento excluído e nove medições com perf_counter:

| Caso | Mediana | Min–máx |
| --- | ---: | ---: |
| Perfil comum, custo 47,83, taxa 10% e tarifa 4 | 0,158 ms | 0,149–0,183 ms |
| fixed_gain com cap percentual | 0,395 ms | 0,391–0,416 ms |
| Perfil de 11 faixas, perto de transição | 0,121 ms | 0,118–0,139 ms |
| Intervalo de 2.000.000 centavos, percentual 99,999999% | 0,001 ms | 0,001–0,002 ms |
| Intervalo até MAX_MONEY em centavos | 0,056 ms | 0,054–0,059 ms |
| Impossível: custo MAX_MONEY + ganho 1 | 0,015 ms | 0,015–0,022 ms |
| Busca de desconto máximo | 0,185 ms | 0,176–0,195 ms |

Benchmark sintético, processo aquecido, sem DB, rede ou concorrência. Não representa percentis de serviço. Casos abaixo de milissegundo sofrem influência de overhead e resolução do relógio.

## 5. UX-07, UX-10/11 e UX-14

UX-07: product_costs agrega material_cost, production_cost e base_cost para a simulação de catálogo. Já OperationalProductCosts em products/operational_schemas.py só declara total_cost, preços, ganho, motivo e listas de linhas. operational_service.preview_product retorna linhas e total, sem subtotais agregados. Somar as linhas no browser seria uma segunda agregação com valores já arredondados. A extensão mínima do contrato, se a tela de cadastro deve mostrar os subtotais, é fornecer material_cost e production_cost calculados no backend pelo mesmo caminho de custo. Sem esses dados, a UI não pode atender com exatidão; não foi inventado campo nem modificado backend.
UX-14: custo exato permanece interno em exact_base_cost na simulação de catálogo; cadastro recebe total_cost a duas casas. Preview de regra preserva base_cost como string, embora a tela possa exibir via money(), com duas casas. Para explicar a diferença, a frase pedida é apropriada: “Os valores exibidos são arredondados para facilitar a leitura. Os cálculos utilizam a precisão original dos custos.” Exibir maior precisão requer que a tela receba o valor interno por contrato aplicável.
UX-10/11: decimal remove somente zeros finais; dinheiro permanece em duas casas. O limite máximo de desconto é truncado na exibição, evitando sugerir percentual acima do permitido. Não foi encontrada segunda lógica financeira na interface.

## 6. Achados e correções recomendadas

| ID / severidade | Evidência e impacto | Correção mínima / regressão |
| --- | --- | --- |
| F-01 / Média, decisão pendente | _gain e first_gain_cents aceitam perda subcentavo arredondada para zero; _first_commercial_cents não. Pode diferir em um centavo. | Definir comparação exata ou monetária; uniformizar solvers. Testar limites negativos/positivos de meio centavo em preço direto e desconto. |
| F-02 / Média, regra futura | commercial_round e _commercial_price_grid só modelam finais exatos; preços elegíveis avançam até R$ 0,99. | Modelar classes de centavos aceitas e validar candidato por faixa/liquidação. Testar 00–99, cap e transições. |
| F-03 / Média, contrato indisponível | Preview operacional não tem subtotais agregados; frontend não pode reconstruí-los precisamente das linhas. | Adicionar dois valores calculados pelo backend no contrato operacional quando autorizado. Testar itens subcentavos em payload e tela. |
| F-04 / Baixa | Custos exatos internos nem sempre chegam à UI; UX-14 pode exibir apenas valor arredondado. | Explicar arredondamento; expor custo exato só por contrato apropriado. Testar custo composto com precisão >2. |
| F-05 / Baixa defensiva | product_cost multiplica etapa fora de contexto 50; preview e product_costs usam contexto local 50. | Unificar cálculo se escalas mudarem; testar escala/magnitude máximas persistíveis. |
| F-06 / Cobertura | Enumeração é limitada e determinística, sem prova completa/global das combinações de cap/faixas. | Gerador determinístico limitado comparando com referência para caps sobrepostos, faixas, despesas e descontos. |
| F-07 / Cobertura | fixed_gain usa integrações genéricas de parser/serialização/snapshot; casos dedicados devem assegurar a estratégia ponta a ponta. | Testar create/edit/archive/restore, vendas/snapshot, prévia, catálogo e meta fixa após mudanças de custo/taxa/desconto. |

## 7. Testes e limitações

Testes existentes relevantes: test_pricing_validation.py, test_pricing_parameters.py, test_pricing_engine.py, test_pricing_results.py e testes de catálogo/simulação. Os cinco diagnósticos novos cobrem intervalos limitados e o caso F-01.

- Diagnóstico direcionado: 5 passaram.
- Backend pytest: 305 passaram, 2 ignorados; uma advertência de depreciação do Starlette/httpx.
- Frontend Vitest: 13 arquivos, 127 testes passaram. Houve aviso não fatal de rota em teste administrativo e aviso de desempenho/isolamento do jsdom.
- TypeScript: passou.
- ESLint: passou.
- Build frontend: passou.
- Benchmark: concluído, valores acima.
- git diff --check: passou após atualização deste relatório.

Limitações: análise local sem interface visual, autenticação ou perfil real; benchmark sem DB/rede/carga; enumeração limitada; produção e contratos permaneceram intocados.

## 8. Ordem sugerida

1. Decidir semântica de ganho/meta após arredondamento e fechar F-01.
2. Implementar no escopo futuro a grade das terminações elegíveis e validar transições de faixa/cap (F-02).
3. Se UX-07 inclui cadastro, aprovar extensão mínima para subtotais calculados pelo backend (F-03).
4. Cobrir custo de alta precisão, contextos consistentes e persistência/snapshot de fixed_gain (F-04 a F-07).

