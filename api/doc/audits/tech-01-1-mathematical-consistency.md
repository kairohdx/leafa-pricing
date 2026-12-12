# TECH-01.1 — Consistência matemática do motor de precificação

Data: 12/12/2026. Branch: audit/pricing-engine. Implementação limitada aos achados F-01, F-02, F-05 e F-06. Sem mudanças no frontend, contratos HTTP tipados, banco, persistência ou backlog. O relatório TECH-01 original permanece preservado como registro histórico.

## Resumo das alterações

- F-01: metas deixaram de ser elevadas a centavos antes do cálculo. O critério usa recebimento efetivo em centavos menos custo interno exato e despesas condicionais fixas/percentuais já calculadas conforme as regras de taxa. Ganho arredondado continua sendo apenas apresentação. A comparação é compartilhada entre recomendação, desconto máximo e “meets target” do catálogo.
- F-02: ending_90 agora admite centavos 90–99; ending_99 admite apenas 99. Ambas elevam valores abaixo do limite dentro do mesmo real e nunca reduzem nem avançam de real só para obter terminação. Solvers comerciais encontram o menor preço elegível.
- F-05: product_cost passou a multiplicar custos de etapa no mesmo contexto Decimal local de precisão 50 empregado por product_costs e pela prévia operacional.
- F-06: os diagnósticos evoluíram de verificações locais para referências matemáticas independentes e enumerações limitadas que verificam o mínimo global, inversão com desconto, caps, despesas, faixas e limites.
- O fator de escala percentual do solver agora é nomeado uma vez (_RATE_SCALE); o denominador de taxa deriva dele, evitando repetir 10**12 separadamente da escala total 10**14.

## Padrões matemáticos e responsabilidades

| Representação | Responsabilidade recomendada e uso preservado |
| --- | --- |
| Decimal | Valores de domínio/API, custos com subcentavos, parâmetros, divisão com contexto explícito, comparação de metas e apresentação monetária. A entrada ainda rejeita float, valores fora de limite e precisão acima do permitido. |
| Fraction | Equações racionais do solver comercial (razão retida, custo e tarifas exatos) sem depender de contexto Decimal nem converter para binário. Mantido onde frações exatas simplificam a prova/contagem dos candidatos. |
| Inteiros | Centavos efetivamente cobrados, taxas percentuais individualmente arredondadas, faixas monetárias e grades discretas. O solver usa inteiros para procurar preços e percentuais em suas grades finitas. |
| Strings decimais | Transporte e persistência JSON dos parâmetros, sem coerção para float. Não são uma representação de cálculo. |

Essas representações não são concorrentes para todas as operações: Decimal é adequado ao domínio e suas escalas; Fraction ao cálculo racional exato; inteiros ao dinheiro efetivamente cobrado em centavos e às grades discretas. A conversão Decimal→Fraction no solver é exata, pois usa a fração racional do decimal. Não substituí uma representação pela outra indiscriminadamente.

Escalas relevantes: percentual Decimal do domínio aceita até 12 casas, então solver usa _RATE_SCALE=10^12 para percentual em pontos percentuais e _RATE_DENOMINATOR=100*_RATE_SCALE para percentual convertido em taxa. O meio denominador é derivado da segunda constante. O custo em centavos decorre da multiplicação por 100 e do tipo de persistência em escala 2; percentuais inteiros do solver usam o fator de escala acima. Conversão de unidade/custo continua com contexto 50; liquidação e comparação exata com contexto 60. Os valores persistidos continuam nas escalas existentes.

## F-01 — Comparação de metas com precisão interna

A condição adotada é:

    ganho exato = recebimento efetivamente arredondado a centavos
                  − custo interno exato
                  − despesas condicionais exatas

A condição é satisfeita quando ganho exato >= meta exata. O recebimento permanece em centavos porque esse é o valor monetário após as taxas efetivamente arredondadas; custo e meta não são arredondados para forçar comparação. Comissão, percentual obrigatório e percentual de cada despesa continuam sendo arredondados individualmente por HALF_UP conforme a política comercial existente. O ganho exposto continua a ser arredondado para centavos por _gain/money_text; essa saída não decide elegibilidade.

PricingEngine.target_gain agora mantém a meta fixa e metas percentuais derivadas em sua precisão calculada (contexto 50), em vez de aplicar teto para centavos. first_gain_cents calcula o primeiro centavo cujo recebimento supera custo + meta + tarifas fixas: goal é ceil(100 * (cost + target + fixed)). Não há mais a exceção de meta zero baseada em ROUND_HALF_UP do ganho apresentado. A busca de preços comerciais já comparava a razão/fees sem arredondar o ganho intermediário; seus critérios permanecem exatos.

PricingEngine.exact_gain_after_expenses centraliza a verificação pós-simulação e é reutilizado por preço mínimo, limite máximo de desconto e catalog_simulation.meets_target. O cálculo de exposição SettlementResult.estimated_gain/gain_after_all_conditional_expenses não mudou.

Caso obrigatório: custo 16.712805309734513, comissão 10%, tarifa fixa 4.00 e meta zero agora escolhe 23.02. A R$ 23.01, recebimento é 16.71 e ganho exato é -0.002805309734513 embora o valor mostrado seja 0.00; por isso o candidato é rejeitado. Metas como 0.004321 também permanecem nessa precisão na busca. A representação textual dos campos existentes permanece string; serialização preserva o arredondamento/teto de apresentação anterior dos alvos. Nenhum campo ou contrato HTTP foi adicionado.

## F-02 — Terminações e minimalidade do solver

commercial_round primeiro eleva o preço a centavos sem reduzi-lo. Para ending_90, se o centavo for menor que 90, fixa em 90 no mesmo real; senão preserva. Para ending_99, fixa em 99 somente abaixo de 99; caso contrário preserva. Exemplo: 32.00→32.90/32.99; 32.91→32.91/32.99; 32.99→32.99/32.99.

O solver comercial preserva step/offset para none e integer. A política ending_99 é uma progressão de centavos com offset 99. ending_90 é a união de dez progressões, offsets 90 até 99. Em cada trecho limitado por faixa/cap, _first_commercial_cents encontra o primeiro candidato em cada progressão e o solver escolhe o menor de todos. Faixas continuam examinadas em ordem crescente; dentro de cada faixa, limites de taxas capadas continuam dividindo o domínio. Assim, o centavo final é elegível sem sacrificar o menor preço; preço seguinte em real é aceito quando necessário para a meta, mudança de banda ou taxa.

Não houve mudança nas chaves persistidas nem nos identificadores. As explicações da interface ficam para TECH-01.3.

## F-05 — Contextos de custo

product_cost agora envolve a multiplicação de custo de produção por quantidade em localcontext de precisão 50, como product_costs e preview_product. Conversion, custo de componente e totais já adotavam esse contexto. Não criei uma abstração de composição: a normalização pontual remove a divergência sem alterar a arquitetura ou escalas persistidas.

## F-06 — Referências independentes e cobertura

test_tech01_pricing_audit.py contém 12 testes diagnósticos. As referências usam Fraction e arredondamento HALF_UP implementado por quociente/resto; não usam PricingEngine.settlement como fonte única de verdade. Os testes enumeram centavos e comparam o primeiro preço global dentro de domínios limitados.

Cobertura acrescentada/alterada:
- A regressão obrigatória de ganho zero agora espera R$ 23,02 e comprova que o R$ 23,01 exposto como R$ 0,00 tem ganho exato negativo.
- Custos com subcentavos e metas zero/positivas, incluindo meta de mais de duas casas.
- Taxas simultâneas, cap obrigatório e cap de despesa condicional, tarifa fixa e custo interno fracionário.
- Duas bandas e transição de faixa com comparação contra enumeração independente.
- Busca de preço mínimo global, com e sem desconto, incluindo transição de faixa e terminação.
- Busca de desconto máximo conferida enumerando cada preço efetivo possível e derivando, para cada preço, o limite exato na grade de 6 casas; validado contra o solver.
- Todas as 100 combinações de centavos para as duas terminações; preservação e não redução.
- Estratégias fixed_gain e markup_fees com alvo zero sob mesmas condições.
- Casos inviáveis continuam cobertos pela suíte e pelo benchmark com resultado validado.
- Solver de taxas e solver comercial continuam comparados a enumeração exaustiva em intervalos limitados.

A referência exaustiva é deliberadamente limitada em valor máximo para manter os testes rápidos e determinísticos. Ela valida todos os centavos abaixo da solução para os casos definidos, mas não substitui uma prova formal para qualquer conjunto arbitrário de faixas/caps.

## Benchmarks comparativos

Executados com Python 3.13.3, Windows 11, Decimal default precision 28. Nove amostras após validar a saída antes da medição; cada saída cronometrada também foi validada. Comparação com os números do benchmark TECH-01 anterior, no mesmo ambiente:

| Cenário equivalente ou novo | TECH-01 anterior | TECH-01.1 | Leitura |
| --- | ---: | ---: | --- |
| Perfil comum, custo 47,83 | 0,158 ms | 0,159 ms | Sem regressão material |
| fixed_gain com cap | 0,395 ms | 0,424 ms | +0,029 ms no caso medido |
| Perfil de 11 bandas, custo de partida 89,99 | 0,121 ms | 0,125 ms | +0,004 ms |
| Intervalo centesimal ate MAX_MONEY | 0,056 ms | 0,055 ms | Sem regressao observavel |
| Sem solucao perto do limite monetario | 0,015 ms | 0,016 ms | +0,001 ms |
| Desconto maximo | 0,185 ms | 0,194 ms | +0,009 ms |
| Viavel com taxa 99,999999% | Nao medido integralmente | 0,257 ms | Novo caso, validado como disponivel |
| Percurso por dez faixas ate a faixa aberta | Nao medido | 0,342 ms | Novo caso multifaixa |
| Solver ending_90: grade antiga vs. grade nova elegivel | 0,034 ms, um offset | 1,209 ms, dez offsets (0,968-1,766 ms) | ~36x; +1,18 ms neste perfil sintetico |
| Conversão simples ending_90/99 | ~0,001 ms | ~0,001–0,002 ms | Resolução insuficiente para concluir diferença |

O aumento do solver ending_90 era esperado por executar ate dez buscas de progressao por trecho comercial. A alternativa mais curta teria de provar minimalidade sob oscilacoes de taxas arredondadas e fronteiras de faixa/cap; nao foi trocada por heuristica. A mediana ficou em ~1,2 ms neste caso sintetico. Esse aumento mensuravel foi mantido por simplicidade e correcao; considerar busca direta da uniao somente se telemetria sob carga justificar.

O benchmark inclui ainda cenário inviável no limite, custo alto em perfil de múltiplas bandas e validação de resultado/segurança antes de registrar tempos. Tempos locais não são SLO ou estimativa de latência sob concorrência/DB/rede.

## Normalizações e mecanismos preservados

Normalizações:
- Critério financeiro exato centralizado e compartilhado; a saída arredondada permanece apresentação.
- Meta não é quantizada a centavos antes do cálculo.
- Perfil de custo por etapa usa contexto Decimal igual nos três caminhos analisados.
- Escala de taxa percentual do solver nomeada uma vez e denominador derivado.

Mecanismos intencionalmente distintos:
- ROUND_HALF_UP de cada taxa representa a cobrança individual; não é substituído por taxa total arredondada.
- Decimal continua no domínio e em cálculos derivados; Fraction e inteiros atendem à busca racional/discreta.
- ROUND_HALF_UP de ganho exibido é mantido para leitura histórica/financeira; apenas comparações de meta deixaram de depender dele.
- Contextos 50 em composição e 60 em liquidação/solver foram mantidos devido à diferença de amplitude e às operações exatas nesses limites, sem evidência de que uniformizar o número criaria correção ou legibilidade adicionais.
- APIs continuam serializando strings monetárias; custo efetivamente cobrado e precisão persistida não mudaram.

## Testes e validação

Resultados:
- Diagnósticos TECH-01.1: 12 passaram.
- Backend pytest: 312 passaram, 2 ignorados; uma advertencia de depreciacao Starlette/httpx.
- Frontend Vitest: 13 arquivos e 127 testes passaram; sem mudancas no frontend.
- Ruff, TypeScript, ESLint e build de producao: passaram. git diff --check: passou.
- Benchmark: todos os casos retornaram a classe/valor esperado e passaram as validações antes da medição.

## Arquivos alterados

- api/app/modules/pricing/engine.py
- api/app/modules/pricing/serialization.py
- api/app/modules/pricing/solver.py
- api/app/modules/pricing/money.py
- api/app/modules/pricing/costs.py
- api/app/modules/pricing/catalog_simulation.py
- api/tests/test_pricing_engine.py
- api/tests/test_tech01_pricing_audit.py
- api/doc/audits/benchmark_pricing_solver.py
- api/doc/audits/tech-01-1-mathematical-consistency.md

Pendências fora desta etapa: F-03, F-04, F-07; rótulos de política no frontend (TECH-01.3); prova global para qualquer domínio arbitrário; avaliar grade de finais com telemetria de produção caso haja requisito de latência.
