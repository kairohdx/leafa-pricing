# TECH-03 — Integridade dos dados, dependências e isolamento operacional

**Data:** 2026-12-12  
**Branch:** `audit/data-integrity`  
**Escopo:** API, banco de dados e interface operacional/administração de catálogo; sem alterações ao backlog externo.

## Resumo

O isolamento por empresa já era reforçado por filtros de tenant e chaves estrangeiras compostas. A auditoria encontrou lacunas em dependências de cadastros compartilhados, restauração de produtos, edição de registros arquivados, proteção contra remoção do último administrador e reutilização de SKU após arquivamento. Foram adicionadas validações transacionais, uma migração para SKU ativo e arquivamento de etapas, respostas estruturadas de conflito e uma tela paginada de dependências.

## Inventário e política observada

| Entidade | Escopo/identidade | Política de encerramento | Dependências e histórico |
| --- | --- | --- | --- |
| Empresa | Empresa; `slug` global | Desativação pelo fluxo host; revoga sessões | Desativação não exclui dados. Login revalida o estado sob bloqueio da empresa. |
| Usuário | Empresa; e-mail global e `username` por empresa | Desativação; não há rota de exclusão | Alteração de acesso e senha revoga sessões. O último administrador ativo é protegido. |
| Unidade e dimensão | Catálogo global compartilhado | Catálogo de escrita apenas por ferramenta host | Códigos globais; FKs impedem remover unidades referenciadas. Não são isoladas por tenant. |
| Produto | Empresa; SKU | Arquivamento | SKU único entre produtos ativos da mesma empresa. Vendas impedem exclusão física e mantêm snapshots. |
| Material | Empresa; SKU | Arquivamento | Produtos ativos bloqueiam arquivamento. Produtos arquivados e vendas históricas não bloqueiam. |
| Embalagem de material | Empresa e material pai | Arquivamento | Restauração exige material pai ativo. Não há cascata automática de estado. |
| Etapa de produção | Empresa | Arquivamento | Produtos ativos bloqueiam arquivamento; vínculos arquivados não bloqueiam. Exclusão física segue protegida por FKs. |
| Regra de preço | Empresa e versão otimista | Arquivamento; restauração não a define como padrão | Produtos ativos bloqueiam arquivamento. Snapshots de venda preservam a versão usada. |
| Serviço | Empresa | Arquivamento | Vendas mantêm suas referências e valores históricos. |
| Composição e vínculo de etapa | Empresa e entidade pai | Remoção do vínculo | Operações são auditadas; registros vinculados não são arquivados em cascata. |
| Perfil de taxas/faixas | Empresa | Atualização atômica do perfil | Faixas e despesas são gravadas juntas; snapshots de vendas preservam o cálculo histórico. |
| Venda/itens | Empresa | Cancelamento; venda concluída não é reaberta | Descrição, custo, preço, totais e versão de regra são fotografados na venda. |
| Sessão de autenticação | Usuário | Revogação/expiração | Sessões não atravessam empresas; mudança de acesso revoga as sessões do usuário. |

As chaves estrangeiras compostas (`company_id`, `id`) protegem referências entre registros de uma empresa. FKs de unidades apontam para o catálogo global. O SQLite da aplicação ativa `PRAGMA foreign_keys=ON`; PostgreSQL recebe as mesmas restrições por migração.

## Achados e alterações

### Integridade e concorrência

- **SKU de produto:** a restrição anterior também reservava SKUs arquivados. A migração `a41c8d7f2a10` substitui essa restrição por índice único parcial em `(company_id, sku)` quando `sku IS NOT NULL` e `archived_at IS NULL`. SKUs podem ser reutilizados após arquivamento e uma restauração conflitante retorna 409. A migração verifica duplicidades ativas antes da alteração. O downgrade também verifica duplicidades antes de restabelecer a restrição antiga.
- **Etapas de produção:** agora têm `archived_at`, listagem de arquivadas e rotas de arquivar/restaurar. Não há arquivamento em cascata.
- **Dependências de material, etapa e regra:** arquivamento é bloqueado quando produtos ativos apontam para o cadastro. O bloqueio retorna `details.type`, contagem exata e até três produtos com nomes/links. A relação inclui apenas produtos ativos. O endpoint autenticado `/dependencies/{kind}/{id}` oferece consulta paginada e busca, sempre limitada à empresa autenticada.
- **Restauração de produto:** rejeita restauração enquanto composição, etapa ou regra apontar para cadastro arquivado; a resposta enumera as dependências para correção.
- **Produtos arquivados:** podem ser editados e corrigidos por administradores antes da restauração. Novas relações continuam sujeitas às validações de tenant, unidade e estado dos cadastros relacionados.
- **Concorrência por tenant:** verificações de dependência e gravações relevantes usam um bloqueio transacional na linha da empresa. O mecanismo compartilhado é usado por cadastro/edição/arquivamento de produtos, materiais, etapas, regras, alterações de acesso, login e desativação host. A unicidade de SKU permanece garantida pelo banco, mesmo em gravações concorrentes.
- **Último administrador:** desativação ou rebaixamento consulta a quantidade de administradores ativos sob o bloqueio da empresa. A regra existente que impede autoalteração de acesso continua ativa.
- **Sessões:** o login relê usuário e empresa depois de adquirir o bloqueio, evitando emitir sessão baseada em estado anterior à desativação ou mudança de senha/acesso.

### Interface

- A confirmação de arquivamento existente usa o mesmo diálogo; ao receber conflito, preserva a ação e mostra contagem e nomes dos produtos. Acima de três itens há link para a tela paginada de dependências.
- A tela `/dependencias/:kind/:id` consulta o contrato da API, oferece busca e paginação e não calcula relações localmente.
- A lista operacional de materiais e etapas apresenta contagens como links para dependências.
- Etapas operacionais podem ser arquivadas/restauradas e a lista permite incluir registros arquivados.
- Cadastros arquivados de produto, material, serviço, pacote, etapa e regra continuam editáveis quando autorizado e quando suas dependências permitem.
- Confirmações existentes para atualização de custo de material e etapa continuam usando as contagens fornecidas pela API, agora considerando apenas produtos ativos.
- `docs/ux-guidelines.md` recebeu diretrizes para dependências, bloqueios, confirmação e restauração.

## Transações, histórico e preservação

- Escritas do perfil de taxas mantêm a transação atômica já existente para perfil, faixas e despesas.
- Arquivar não apaga nem desassocia vínculos. Exclusão física continua limitada pelas FKs e regras existentes.
- Vendas e snapshots não são atualizados por edições posteriores de produtos, materiais, serviços, etapas, regras ou taxas. A suíte existente cobre preservação de snapshots de produção e venda.
- Operações de vínculo, edição e arquivamento continuam gerando eventos de auditoria pelos serviços existentes.
- Índices parciais e chaves compostas deixam as regras de identidade e tenant garantidas pelo banco, em vez de depender somente de pré-consultas da interface.

## Validação e ambiente

| Verificação | Resultado |
| --- | --- |
| Testes automatizados da API | 320 passaram, 2 ignorados; 1 aviso de depreciação do Starlette/httpx. |
| Testes automatizados do frontend | 135 passaram em 14 arquivos. |
| TypeScript | Passou. |
| ESLint | Passou. |
| Build de produção | Passou. |
| E2E desktop e mobile | 40 passaram, 2 falharam e 2 foram ignorados. Os dois failures são o mesmo teste do simulador de regras, que não recebeu resultado da prévia dentro do tempo de espera; o fluxo não foi alterado nesta auditoria. |
| Ruff | Passou. |
| Alembic upgrade/check em SQLite descartável | Migração aplicada; `alembic check` sem operações pendentes. |
| `git diff --check` | Passou; o Git exibiu apenas aviso de normalização CRLF para um arquivo TypeScript. |
| PostgreSQL | Não configurado no ambiente (`TEST_POSTGRES_URL` ausente); os dois testes PostgreSQL da suíte são ignorados. |

A configuração local da aplicação aponta para SQLite. Migrações e testes executados nesta auditoria usaram bancos SQLite temporários/em memória; nenhum banco de produção foi alterado. A validação de PostgreSQL e de concorrência real entre conexões PostgreSQL permanece pendente.

## Limitações e pendências

- A validação de concorrência foi coberta estruturalmente por bloqueio de tenant e índice único no banco, mas não foi executado teste de corrida multiconexão em PostgreSQL por falta de URL descartável.
- O fluxo de confirmação prévia de impacto já existe para custos compartilhados de materiais e etapas. Os formulários de edição de estratégia/regra e de taxas ainda não apresentam uma confirmação de impacto alimentada por contagem antes do envio; o endpoint paginado permite consultar dependências de regras, mas a confirmação nesses formulários requer ajuste posterior.
- Os dois E2E que falharam ficaram presos no estado "Calculando…" da prévia da estratégia de margem no simulador de regras. O teste falha tanto no desktop quanto no mobile; esta auditoria não alterou esse fluxo de precificação.
- Não foi feita inspeção visual manual; a revisão visual final permanece com a pessoa responsável pelo projeto.

## Arquivos alterados

- **API e migração:** `api/app/core/errors.py`, `api/app/core/data_dependencies.py`, `api/app/core/tenant_write.py`, `api/app/main.py`, `api/app/modules/companies/service.py`, `api/app/modules/identity/service.py`, `api/app/modules/identity/users_service.py`, `api/app/modules/materials/service.py`, `api/app/modules/pricing/service.py`, `api/app/modules/production/models.py`, `api/app/modules/production/router.py`, `api/app/modules/production/schemas.py`, `api/app/modules/production/service.py`, `api/app/modules/products/models.py`, `api/app/modules/products/operational_router.py`, `api/app/modules/products/operational_service.py`, `api/app/modules/products/service.py`, `api/app/modules/services/service.py`, `api/app/modules/dependencies/`, `api/migrations/versions/a41c8d7f2a10_active_product_sku_and_stage_archive.py`.
- **Interface e testes:** `front/src/App.tsx`, `front/src/api/client.ts`, `front/src/api/hooks.ts`, `front/src/components/ConfirmButton.tsx`, `front/src/components/ConfirmButton.test.tsx`, `front/src/operational/Products.tsx`, `front/src/operational/Supplies.tsx`, `front/src/pages/Dependencies.tsx`, `front/src/pages/catalog/CatalogPages.tsx`, `front/src/pages/catalog/Composition.tsx`, `front/src/pages/catalog/Packages.tsx`, `front/src/pages/catalog/Production.tsx`, `front/src/pages/catalog/types.ts`, `front/src/pages/trading/Rules.tsx`, `front/src/styles.css`, `front/e2e/catalog.spec.ts`.
- **Documentação e testes da API:** `docs/ux-guidelines.md`, `api/doc/audits/tech-03-data-integrity.md`, `api/tests/test_materials.py`, `api/tests/test_operational_products.py`, `api/tests/test_pricing.py`, `api/tests/test_production.py`, `api/tests/test_products.py`, `api/tests/test_services.py`, `api/tests/test_users.py`.

## Complemento P01–P04 — investigação e validação final (2026-12-12)

Esta seção substitui, para o encerramento do marco, os resultados e pendências descritos na validação inicial acima.

### P01 — Prévia do simulador de regras

As duas falhas desktop/mobile eram o mesmo cenário: a margem configurada em 100% é rejeitada localmente por `configurationErrors`, portanto a consulta de prévia fica corretamente desabilitada e nenhuma requisição chega ao cliente/API. A tela, porém, continuava exibindo “Calculando…”, sem refletir a validação local. Classificação: defeito funcional de apresentação do estado inválido reproduzível nos dois projetos E2E; não foi regressão do serviço, hook ou cliente compartilhado, nem instabilidade de rede. A interface agora exibe o erro específico de margem e desmarca o estado de carregamento; o teste espera essa validação local em vez de um resultado impossível da prévia.

Na primeira repetição completa do E2E houve uma falha isolada de conexão ao carregar materiais no teste de catálogo. O mesmo teste passou em repetição dirigida desktop e mobile e na suíte completa final; classificamos esse evento como instabilidade transitória do teste/servidor, distinta da causa P01. Não houve aumento de timeout nem teste desativado.

### P02 — Confirmação prévia de impacto

Regras de preço, taxas comerciais, materiais e etapas produtivas consultam a relação de produtos ativos antes de persistir mudanças operacionais. A confirmação apresenta contagem exata, até três nomes e, acima disso, consulta paginada. Alterações exclusivamente descritivas não pedem confirmação. A consulta e a volta mantêm o formulário montado, sem gravar o rascunho; alterações de produtos/vendas não reescrevem snapshots históricos.

A API fornece uma revisão do conjunto impactado; o envio da atualização compara essa revisão novamente sob o bloqueio transacional da empresa. Mudanças/adições/remoções de dependências entre a consulta e a confirmação retornam conflito (409), exigindo nova consulta, em vez de aplicar silenciosamente um impacto diferente.

### P03 — Interface e evidências E2E

A implementação usa uma única superfície de confirmação/consulta, sem sobreposição de modais. Ações permanecem no rodapé; o modal é centralizado no desktop e assume formato bottom sheet em telas móveis. O E2E com latência artificial cobriu contagens 0, 1, 2, 3 e 4+, dimensões e estado de carregamento, posição das ações, consulta paginada e retorno ao formulário. Também percorreu temas claro/escuro, modo econômico e movimento reduzido. Os cenários desktop e mobile passaram na execução completa final (46 testes coletados, 44 aprovados e 2 ignorados por configuração do projeto). Evidência demonstrada por Playwright; a inspeção visual manual permanece a cargo do responsável.

### P04 — SQLite e segurança transacional

Testes com arquivo SQLite temporário e conexões/sessões independentes demonstraram serialização das escritas por empresa, rollback sem gravação intermediária, colisão de SKU com resultado único, proteção concorrente do último administrador ativo e serialização entre criação de dependência e arquivamento. Os estados finais da corrida dependência/arquivamento são válidos em ambos os ordenamentos observados.

A validação adicional encontrou que a migração `a41c8d7f2a10` reconstruía `products` com a checagem de FKs ativa e falhava em SQLite com registros filhos existentes. A migração agora desativa a checagem apenas durante a reconstrução, executa `foreign_key_check` antes de concluir e restaura a checagem; um teste de regressão cria vínculo produto/material na revisão anterior e confirma que ele permanece íntegro após a migração. A atualização e `alembic check` passaram tanto em banco vazio descartável quanto em clone descartável do SQLite local com registros dependentes. O banco local não foi migrado; um artefato temporário vazio deixado pela primeira tentativa malsucedida foi removido após backup, preservando cinco produtos, a revisão anterior e `foreign_key_check` limpo.

### Validação final

| Verificação | Resultado |
| --- | --- |
| Suíte backend | 327 passaram, 2 ignorados; 1 aviso de depreciação Starlette/httpx. |
| Suíte frontend (Vitest) | 135 passaram em 14 arquivos. |
| E2E Playwright desktop/mobile | 44 passaram, 2 ignorados (46 coletados); inclui cobertura P03 e a regressão P01. |
| TypeScript | Passou via `npm run build` (`tsc --noEmit`). |
| ESLint | Passou. |
| Ruff | Passou. |
| Build de produção | Passou. |
| Migração e `alembic check` em SQLite descartável | Passaram; teste automatizado com dependência existente passou. |
| `git diff --check` | Passou; Git apenas avisou que normalizará CRLF em `front/src/pages/catalog/Production.tsx`. |
| PostgreSQL | Não disponível/configurado; os dois testes correspondentes foram ignorados. Concorrência real PostgreSQL continua pendente antes da implantação comercial. |

### Arquivos adicionais/corrigidos neste complemento

- `api/migrations/versions/a41c8d7f2a10_active_product_sku_and_stage_archive.py` e `api/tests/test_initialization.py` — migração SQLite segura com dependências e teste de regressão.
- `api/app/core/data_dependencies.py`, `api/app/core/tenant_write.py`, `api/app/modules/dependencies/`, schemas e serviços de materiais, regras, taxas, etapas e produtos — snapshot/revisão de impacto e bloqueio de concorrência.
- `api/tests/test_tenant_write_sqlite.py` — concorrência e rollback com conexões independentes.
- `front/src/operational/ImpactConfirm.tsx`, `RuleEditor.tsx`, `Settings.tsx`, `Supplies.tsx`, `Products.tsx`, `operational.css`, `front/src/pages/Dependencies.tsx` — confirmação, consulta paginada e adaptação responsiva.
- `front/src/pages/trading/PricingCalculator.tsx`, `front/src/api/client.ts`, `front/src/api/hooks.ts` e `front/src/App.tsx` — estado inválido da prévia e integração.
- `front/e2e/operational.spec.ts`, `front/e2e/catalog.spec.ts`, `front/e2e/trading.spec.ts` — regressões de interface, impacto e simulador.
- `docs/ux-guidelines.md` e este relatório.

