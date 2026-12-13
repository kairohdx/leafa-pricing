# TECH-03 — Correções após validação manual

Data da rodada: 2026-12-12. Este relatório complementa [tech-03-data-integrity.md](tech-03-data-integrity.md) e não declara a TECH-03 aprovada. A validação manual final continua pendente com o responsável pelo projeto.

## Escopo e evidência

Os 21 achados descritos no pedido de correção foram tratados como requisitos desta rodada. Os relatos vieram da validação manual fornecida pelo projeto; nesta execução, os fluxos foram inspecionados no código e cobertos por testes automatizados. Não fiz inspeção visual manual nem conferi imagens do navegador. A suíte E2E percorreu os fluxos no navegador automatizado; a execução completa chegou ao caso 48/48, mas o processo não encerrou nem emitiu um resumo final no Windows. Por isso, não atribuo contagem de aprovação a essa execução.

## Achados, causas e correções

### Ciclo de vida, edição e SKU

- Materiais passaram a expor arquivamento, listagem de arquivados, edição e restauração. Dependências operacionais ativas impedem arquivamento; a resposta identifica os registros impeditivos. Arquivar preserva vínculos e histórico.
- Produtos, materiais, etapas e regras seguem a mesma semântica operacional de arquivar/restaurar. A exclusão definitiva não é oferecida na área operacional. Produtos arquivados podem ser corrigidos sem serem reativados; dependências arquivadas ficam identificadas e podem ser removidas ou substituídas antes da restauração.
- Erros de edição descritiva tinham causas distintas: comparação de versão, checagem de unicidade que não excluía a própria entidade e mapeamento genérico de integridade/conflito. As atualizações agora mantêm as proteções concorrentes, excluem a entidade editada nas verificações de unicidade e traduzem falhas a códigos específicos.
- A disponibilidade do SKU é consultada durante a etapa de identificação, no escopo da empresa e excluindo o produto em edição. Conflitos finais preservam o rascunho e direcionam a pessoa ao campo. Produtos arquivados podem manter um SKU em rascunho; a restauração continua sujeita à checagem definitiva de SKU e dependências.

### Impacto, dependências e confirmação

- Alterações operacionais de materiais, etapas, regras e taxas consultam dependências antes de persistir. Zero produtos ativos afetados salva diretamente; de um a três mostra a contagem e os nomes; acima de três mostra até três nomes, o total e acesso à consulta paginada. Alterações apenas descritivas não pedem confirmação.
- A consulta de dependências mantém a consulta no mesmo contexto e oferece retorno à listagem/formulário sem descartar os dados ainda não salvos. A taxa comercial conserva o formulário enquanto a confirmação está aberta. Não há diálogo empilhado na navegação paginada.
- A revisão do conjunto afetado acompanha a consulta. A persistência revalida essa revisão sob o bloqueio transacional por empresa; alteração do conjunto entre conferência e confirmação retorna conflito em vez de executar uma operação diferente silenciosamente.
- A restauração bloqueada identifica tipo, nome e estado da dependência, orienta como resolver e não oferece uma confirmação que aparentaria concluir uma operação sabidamente impedida.
- Os serviços não reescrevem snapshots históricos de vendas. Vínculos não são removidos nem dependências restauradas automaticamente.

### Estrutura de confirmação e concorrência

- Confirmações reutilizam a estrutura compartilhada com cabeçalho, corpo rolável e rodapé de ações. Ações permanecem no rodapé; o diálogo é centralizado no desktop e vira bottom sheet no mobile. Casos simples permanecem compactos; os de impacto reservam espaço para até três registros. Conteúdo incompleto, carregamento e retorno da consulta são cobertos por testes.
- Em SQLite, `tenant_write.py` serializa operações de escrita por empresa. Testes com arquivo temporário e sessões/conexões independentes cobrem criação de dependência durante arquivamento, colisões de SKU, preservação do último administrador ativo e rollback sem estado intermediário inválido.
- A migração que reconstrói `products` agora desativa a checagem de FK somente durante a reconstrução, valida o resultado com `foreign_key_check` e restaura a checagem. O teste migra um produto que já possui vínculo e confirma a integridade após a operação.

### Valores monetários indivisíveis

- O componente operacional compartilhado `MoneyValue` mantém o valor inteiro na mesma linha e aplica `white-space: nowrap` somente ao trecho monetário, permitindo que as células e os containers continuem responsivos.
- O formatador compartilhado `moneyText` usa espaço não separável entre símbolo e quantia e separador não quebrável entre sinal negativo e símbolo. Assim, tabelas, cards, resumos, detalhes e resultados que usam o formatador preservam a unidade visual sem fixar a célula inteira.
- `docs/ux-guidelines.md` agora registra o padrão e orienta o uso do componente/formatador compartilhado.
- Regressões unitárias verificam moeda positiva/negativa, moedas distintas e a aplicação de `nowrap` no valor, não no container.

## Contratos, persistência e componentes

Foram adicionados/estendidos contratos operacionais para consulta de disponibilidade de SKU, dependências paginadas e revisão de impacto usada para validar a confirmação. Não houve mudança nas fórmulas ou snapshots financeiros. A migração `a41c8d7f2a10` acrescenta restrições/índices de integridade de SKU e arquivamento de etapa. O mecanismo compartilhado `ImpactConfirm` é usado nas confirmações; `Dependencies` mantém a consulta contextual; `MoneyValue` concentra a apresentação indivisível dos valores.

## Testes e verificações

| Verificação | Resultado desta rodada |
| --- | --- |
| Suíte backend (Pytest) | 328 passaram, 2 ignorados; aviso de depreciação Starlette/httpx. |
| Suíte frontend (Vitest) | 145 passaram em 15 arquivos, incluindo a regressão monetária. |
| TypeScript | Passou (`npm run typecheck`). |
| ESLint | Passou (`npm run lint`). |
| Build de produção | Passou (`npm run build`). |
| Ruff | Passou (`api/.venv/Scripts/python.exe -m ruff check .`). |
| Playwright desktop/mobile | Execução completa iniciou 48 casos e chegou a 48/48; o processo ficou sem resumo ao encerrar no Windows. Sem evidência suficiente para declarar a suíte completa aprovada. A execução percorreu os casos de impacto, retorno da consulta, tema, modo econômico, movimento reduzido, simulação mobile e formatação monetária sem registrar falha antes de ser interrompida. |
| E2E anteriores | O relatório TECH-03 registra 44 aprovados e 2 ignorados em 46 casos antes destes ajustes; isso não substitui o resultado inconclusivo da execução atual de 48 casos. |
| Migração SQLite | Upgrade e `alembic check` passaram em banco descartável vazio e clone descartável com dependências existentes; nenhum banco local/produtivo foi migrado. |
| `git diff --check` | Passou; Git mostrou somente aviso de normalização CRLF em `front/src/pages/catalog/Production.tsx`. |

O PostgreSQL não está configurado. Concorrência real nessa plataforma permanece pendente antes da implantação comercial. Os testes com SQLite demonstram somente os cenários locais descritos.

## Artefatos e QA manual

O Playwright produziu screenshots de confirmações em `front/test-results/operational-mantém-estável-a4e3a-ntre-zero-e-quatro-produtos-{desktop,mobile}/` e da simulação em `front/test-results/operational-preserva-a-sim-c0944-mas-e-larguras-operacionais-{desktop,mobile}/`. São artefatos de automação, não inspeção visual aprovada. O responsável deve revalidar manualmente:

1. Arquivar/editar/restaurar materiais e produtos, incluindo dependência arquivada e conflito de SKU, confirmando que o rascunho e o contexto sobrevivem ao retorno.
2. Alterar material, etapa, regra e taxa com zero, um, três e quatro ou mais produtos ativos; consultar a lista paginada e verificar que mudança de impacto exige nova conferência.
3. Conferir modais no desktop e bottom sheets no mobile, carregamento, ações no rodapé e temas claro/escuro, com modo econômico e movimento reduzido.
4. Conferir valores positivos e negativos em tabelas, cards, resumos e simulações em larguras estreitas.

## Arquivos modificados

**API e migração:** `api/app/core/errors.py`, `api/app/core/data_dependencies.py`, `api/app/core/tenant_write.py`, `api/app/main.py`, `api/app/modules/companies/service.py`, `api/app/modules/identity/service.py`, `api/app/modules/identity/users_service.py`, `api/app/modules/materials/schemas.py`, `api/app/modules/materials/service.py`, `api/app/modules/pricing/fee_schemas.py`, `api/app/modules/pricing/fees_service.py`, `api/app/modules/pricing/schemas.py`, `api/app/modules/pricing/service.py`, `api/app/modules/production/models.py`, `api/app/modules/production/router.py`, `api/app/modules/production/schemas.py`, `api/app/modules/production/service.py`, `api/app/modules/products/models.py`, `api/app/modules/products/operational_router.py`, `api/app/modules/products/operational_service.py`, `api/app/modules/products/service.py`, `api/app/modules/services/service.py`, `api/app/modules/dependencies/`, `api/migrations/versions/a41c8d7f2a10_active_product_sku_and_stage_archive.py`.

**Testes da API:** `api/tests/test_initialization.py`, `api/tests/test_materials.py`, `api/tests/test_operational_products.py`, `api/tests/test_pricing.py`, `api/tests/test_pricing_engine.py`, `api/tests/test_production.py`, `api/tests/test_products.py`, `api/tests/test_sales_calculation_precision.py`, `api/tests/test_services.py`, `api/tests/test_tenant_write_sqlite.py`, `api/tests/test_users.py`.

**Frontend operacional e compartilhado:** `front/src/App.tsx`, `front/src/api/client.ts`, `front/src/api/client.test.ts`, `front/src/api/hooks.ts`, `front/src/components/ConfirmButton.tsx`, `front/src/components/ConfirmButton.test.tsx`, `front/src/components/MoneyValue.tsx`, `front/src/components/ValueFields.test.tsx`, `front/src/operational/OperationalRoutes.tsx`, `front/src/operational/Dependencies.tsx`, `front/src/operational/ImpactConfirm.tsx`, `front/src/operational/Pricing.tsx`, `front/src/operational/Products.tsx`, `front/src/operational/RuleEditor.test.tsx`, `front/src/operational/RuleEditor.tsx`, `front/src/operational/Settings.tsx`, `front/src/operational/Supplies.tsx`, `front/src/operational/catalog.tsx`, `front/src/operational/operational.css`, `front/src/operational/operational.test.tsx`, `front/src/operational/ui.tsx`, `front/src/pages/Dependencies.tsx`, `front/src/pages/catalog/CatalogPages.tsx`, `front/src/pages/catalog/Composition.tsx`, `front/src/pages/catalog/Packages.tsx`, `front/src/pages/catalog/Production.tsx`, `front/src/pages/catalog/decimals.test.ts`, `front/src/pages/catalog/decimals.ts`, `front/src/pages/catalog/types.ts`, `front/src/pages/trading/PricingCalculator.tsx`, `front/src/pages/trading/Rules.tsx`, `front/src/styles.css`.

**E2E e documentação:** `front/e2e/catalog.spec.ts`, `front/e2e/operational.spec.ts`, `front/e2e/pricing.spec.ts`, `front/e2e/trading.spec.ts`, `docs/ux-guidelines.md`, este relatório.

Não houve commit ou merge. A revisão visual e a aprovação final da TECH-03 permanecem com o responsável pelo projeto.
