# TECH-01.2 — Contratos e integração do motor de precificação

Data: 12/12/2026. Branch: `audit/pricing-engine`.

## Resumo

- F-03 acrescenta à prévia operacional os subtotais `material_cost` e `production_cost`, além de preservar `total_cost`. Os três valores são calculados no backend a partir dos custos internos exatos e serializados como valores monetários com duas casas.
- A simulação de catálogo agora deriva a meta da regra temporária ativa quando ela define ganho, inclusive zero. Uma meta explícita continua tendo prioridade. A regra associada ao produto permanece como origem do preço de referência.
- F-07 amplia os testes de integração existentes para alterações de composição, regra e taxas, simulação temporária, descontos, despesas condicionais e preservação do snapshot histórico de venda.
- A investigação da simulação personalizada identificou causas para o desaparecimento dos resultados e a instabilidade vertical. A correção de estado e qualquer reorganização visual permanecem para TECH-01.3.

## F-03 — Subtotais da composição

`preview_product` já convertia cada componente pelos mecanismos compartilhados `CostEngine.component` e `CostEngine.total`. A prévia, porém, agregava materiais e produção em uma única lista e o contrato expunha somente o total. Agora o serviço mantém listas internas separadas, soma cada uma com `CostEngine.total` e continua calculando o total a partir de todas as linhas não arredondadas. A serialização é feita por `money_text`; nenhum subtotal é calculado no frontend ou pela soma das linhas exibidas.

O contrato operacional fornece os subtotais como strings decimais e devolve `0.00` para um subtotal vazio. `total_cost` permanece `null` quando não existe composição alguma, preservando a distinção entre custo agregado zero e custo total indisponível. A tipagem local TypeScript da prévia foi atualizada. Os mesmos valores foram comparados nos fluxos de criação, edição e simulação do catálogo.

## BUG — Meta de regra temporária

### Causa

O payload de `CustomPricing` envia `pricing_override` e pode deixar `use_rule_target` falso; sem meta digitada explicitamente, `target_gain` é `null`. O backend já resolvia a meta pela estratégia efetivamente simulada em `_rule_simulation_options`, mas só selecionava esse resultado quando `use_rule_target` era verdadeiro. Por isso o preço anunciado podia vir corretamente da regra temporária enquanto a recomendação de preço mínimo, o limite de desconto e `meets_target` não recebiam a meta dela. A escolha anterior também tratava um alvo explícito zero como ausente em um ramo por usar avaliação de veracidade.

### Correção

`simulate_batch` agora distingue ausência de meta de valor zero com `is not None`. Uma meta explicitamente informada pelo usuário prevalece. Sem ela, a meta resolvida da regra temporária é aplicada quando há override; sem override, o comportamento existente continua dependendo de `use_rule_target`. Se a estratégia não define uma meta financeira, a resolução continua `None` e não é criado um alvo artificial.

A meta selecionada é reutilizada pelo mecanismo existente `PricingEngine.target_gain`, pelos limites e recomendação já baseados no solver do motor, e por `PricingEngine.exact_gain_after_expenses` para `meets_target`. Assim, descontos e despesas condicionais verificam a mesma meta financeira. A regra salva não é alterada pela simulação.

## F-07 — Integração de `fixed_gain`

Foram ampliados testes existentes para verificar prévia operacional e reprecificação após mudança no custo do material, nos parâmetros versionados da regra e nas faixas/taxas do perfil comercial. A cobertura de catálogo verifica meta positiva, zero, prioridade de alvo explícito, estratégia temporária sem meta financeira, preço de referência separado, recomendação, limites, desconto e despesa condicional. Um teste de interface confirma que a simulação operacional envia o override `fixed_gain` sem exigir um alvo adicional.

O teste existente de persistência/versionamento e venda foi reforçado: após registrar a venda e atualizar regra, custo e taxas, a leitura e edição descritiva da venda mantêm o snapshot original. A integração reutiliza as rotas, os solvers, a serialização e os fixtures já existentes; não foi necessário alterar fórmulas, schema de banco ou persistência.

## Diagnóstico para TECH-01.3

Arquivos e fluxo observados: `front/src/operational/Pricing.tsx` (`CustomPricing`, montagem condicional da seção de resultado), `front/src/operational/ui.tsx` (`useDebounced`, `useQuery`) e `front/src/operational/pricing.css` (estilos do formulário e resultado).

- No modo automático, cada alteração produz um novo corpo após debounce de 350 ms. Ao mudar a chave/corpo da consulta, `useQuery.current` fica falso até a resposta correspondente. `CustomPricing` condiciona `item` a `result.current`, então a seção de resultados desaparece durante cada recálculo e reaparece quando a resposta chega.
- Se uma edição intermediária torna o formulário inválido, `request` e `applied` ficam vazios, desmontando também a seção de resultados.
- A seção inteira é condicional. Sua remoção e reinserção altera a altura do documento; perto do limite da viewport, a barra de rolagem pode aparecer/desaparecer e deslocar o conteúdo.
- O hook aborta a requisição anterior quando muda a chave/corpo. Portanto, durante digitação contínua pode haver uma tentativa por cada valor que permanece estável por 350 ms; as tentativas substituídas são abortadas. O formulário em modo economia aguarda ação explícita; reenviar o mesmo corpo solicita recarga. Não foi feita medição de perfil de renderização no navegador, portanto a demora percebida de renderização não pode ser quantificada apenas por esta inspeção.

Essas causas foram registradas para orientar TECH-01.3. Não houve mudança de estado, layout ou estilo do simulador nesta etapa.

## Arquivos modificados

- `api/app/modules/products/operational_schemas.py`
- `api/app/modules/products/operational_service.py`
- `api/app/modules/pricing/catalog_simulation.py`
- `api/tests/test_operational_products.py`
- `api/tests/test_catalog_simulation.py`
- `api/tests/test_pricing_engine.py`
- `front/src/operational/Products.tsx`
- `front/src/operational/operational.test.tsx`
- `front/src/operational/pricing.test.tsx`
- `api/doc/audits/tech-01-2-contracts-and-integration.md`

## Validação

- Backend: `pytest` — 314 aprovados, 2 ignorados e 1 falha em `test_local_command_starts_and_stops[False]`, cujo subprocesso local não encerrou dentro do timeout no Windows. A repetição isolada do teste passou (1 aprovado). Os testes de funcionalidade alterados passaram na execução da suíte.
- Frontend: `npm test -- --reporter=dot` — 128 aprovados em 13 arquivos.
- TypeScript: `npm run typecheck` — passou.
- ESLint: `npm run lint` — passou.
- Build: `npm run build` — passou.
- Ruff: `python -m ruff check app tests` — passou.
- `git diff --check` — passou.

## Limitações e pendências

A suíte completa do backend teve uma falha transitória aparente de encerramento de subprocesso no teste de comando local; sua repetição isolada passou. O diagnóstico visual é estático e não mede tempo de renderização no navegador. Ajustes para manter resultados visíveis durante recálculo e estabilizar a altura pertencem ao TECH-01.3. Nenhum schema de banco, contrato não relacionado, backlog externo ou interface administrativa foi alterado.
