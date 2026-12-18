import { useEffect, useState, type FormEvent } from 'react'
import { Calculator, ChevronDown, ChevronRight, Receipt, Search, Settings2 } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { configurationErrors } from '../pages/trading/PricingCalculator'
import { MoneyValue } from '../components/MoneyValue'
import type { RuleConfiguration } from '../pages/trading/types'
import { discountSteps, usePreferences } from './preferences'
import { RuleFields } from './RuleEditor'
import { Button, CopyPrice, CurrencyInput, LoadingSpinner, Pager, PercentageInput, SearchInput, SelectInput, Status, canonicalDecimal, decimal, money, useDebounced, useQuery, QueryTabs, type Page } from './ui'
import { comparisons, hasAmount, sameDiscount, type AppliedScenario, type Expense, type FeeProfile, type Group, type PreviewItem, type Settlement } from './simulation'
import './pricing.css'

const withoutFees = 'Configure as taxas da sua loja para calcular o ganho estimado por venda.'
const withoutRule = 'Selecione uma regra de preço para calcular o preço de referência.'
const unavailable = 'Não foi possível calcular o preço com os dados atuais. Confira os custos e a regra de preço.'
const pendingMessage = 'Você alterou alguns valores. Calcule novamente para atualizar o resultado.'
const loss = 'Com esse preço, você terá prejuízo por unidade vendida, considerando os custos e taxas informados.'
const gainHelp = 'Valor estimado após descontar o custo do produto e as taxas e despesas consideradas nesta simulação.'
const percent = (value: string) => canonicalDecimal(value, { scale: 6, max: '100', allowZero: true })
function percentage(value: string) {
  const normalized = canonicalDecimal(value, { scale: 12, max: '92233720368547758.07', allowZero: true })
  if (normalized == null) return decimal(value) + '%'
  const [whole, fraction = ''] = normalized.split('.')
  const hundredths = BigInt(whole) * 100n + BigInt((fraction + '00').slice(0, 2)) + ((fraction[2] ?? '0') >= '5' ? 1n : 0n)
  const cents = (hundredths % 100n).toString().padStart(2, '0').replace(/0+$/, '')
  return decimal((hundredths / 100n).toString() + (cents ? '.' + cents : '')) + '%'
}
function hasExtendedPrecision(value: string) {
  const fraction = value.split('.')[1] || ''
  return /[1-9]/.test(fraction.slice(2))
}
const truncatedPercentage = (value: string) => {
  const [whole, fraction = ''] = value.split('.')
  return decimal(whole + (fraction ? '.' + fraction.slice(0, 2) : '')) + '%'
}

type ProductChoice = { id: string; name: string; sku: string | null; pricing_rule_id: string | null }
type GroupPage = Page<Group> & { total_products: number; marketplace_profile_id: string | null }
type Preview = { items: PreviewItem[]; marketplace_profile_id: string | null }

function Gain({ value }: { value: string | null }) {
  if (value == null) return <span>—</span>
  const nonzero = value && hasAmount(value)
  const negative = nonzero && value.startsWith('-')
  return <span className={negative ? 'op-loss' : nonzero ? 'op-profit' : undefined}>
    <MoneyValue>{money(value)}</MoneyValue>{negative && <small> · Prejuízo</small>}
  </span>
}

function ExpenseChoices({ options, names, setNames }: { options: Expense[]; names: string[]; setNames: (names: string[]) => void }) {
  if (!options.length) return null
  return <fieldset className="op-expenses"><legend>Despesas adicionais</legend>
    {options.map(expense => <label key={expense.name}>
      <input type="checkbox" checked={names.includes(expense.name)}
        onChange={event => setNames(event.target.checked ? [...names, expense.name] : names.filter(name => name !== expense.name))} />
      <span>{expense.name} <small>{expenseLabel(expense)}</small></span>
    </label>)}
  </fieldset>
}

function expenseLabel(expense: Expense) {
  const parts = []
  if (hasAmount(expense.percent)) parts.push(percentage(expense.percent))
  if (hasAmount(expense.fixed_amount) || !parts.length) parts.push(money(expense.fixed_amount))
  if (expense.percent_cap !== null) parts.push('até ' + money(expense.percent_cap))
  return parts.join(' · ')
}

function SettlementDetails({ settlement, title, totalCost, showGainHelp = true }: {
  settlement: Settlement
  title?: string
  totalCost?: string | null
  showGainHelp?: boolean
}) {
  const costHasExtendedPrecision = totalCost != null && hasExtendedPrecision(totalCost)
  const costs = [
    { name: 'Comissão', amount: settlement.commission },
    { name: 'Tarifa fixa', amount: settlement.fixed_fee },
    { name: 'Taxa percentual obrigatória', amount: settlement.mandatory_percent_fee },
    { name: 'Taxa fixa obrigatória', amount: settlement.mandatory_fixed_fee },
    ...settlement.conditional_expenses,
  ].filter(row => hasAmount(row.amount))
  return <details className="op-settlement"><summary>{title || 'Entender o cálculo'}</summary>
    <dl className="op-calculation">{costs.map((row, index) => <div key={index}><dt>{row.name}</dt><dd><MoneyValue>{money(row.amount)}</MoneyValue></dd></div>)}
      {totalCost != null && <div><dt>Custo do produto</dt><dd><MoneyValue>{money(totalCost)}</MoneyValue></dd></div>}
      <div><dt>Recebimento após comissão e taxas obrigatórias</dt><dd><MoneyValue>{money(settlement.estimated_receipt)}</MoneyValue></dd></div></dl>
    <p className="op-muted">O recebimento após comissão e taxas obrigatórias não desconta o custo do produto nem as despesas adicionais.</p>
    {costHasExtendedPrecision && <p className="op-muted">Os valores exibidos são arredondados para facilitar a leitura. Os cálculos utilizam a precisão original dos custos.</p>}
    {showGainHelp && <p className="op-muted">{gainHelp}</p>}
  </details>
}

function DiscountLimits({ item }: { item: PreviewItem }) {
  const { simulation } = usePreferences()
  const limits = item.discount_limits
  if (!limits || (!simulation.showBreakEven && !simulation.showTarget)) return null
  return <div className="op-limits">
    {simulation.showBreakEven && limits.break_even && <p><strong>Maior desconto sem prejuízo</strong>
      <span>{limits.break_even.maximum_discount_percent !== null ? truncatedPercentage(limits.break_even.maximum_discount_percent) : 'Nenhum desconto viável'}</span></p>}
    {simulation.showTarget && <p><strong>Maior desconto mantendo o ganho desejado</strong>
      <span>{!limits.target_gain ? 'A regra atual não define uma meta aplicável.' : limits.target_gain.maximum_discount_percent !== null ? truncatedPercentage(limits.target_gain.maximum_discount_percent) : 'Nenhum desconto viável'}</span></p>}
    <small>Ao mudar de faixa de taxas, um desconto menor também pode deixar de cobrir os custos ou a meta.</small>
  </div>
}

function GroupDetails({ group, applied, expenses, stale, onStartSimulation }: { group: Group; applied: AppliedScenario; expenses: Expense[]; stale: () => void; onStartSimulation: (productId: string) => void }) {
  const [tab, setTab] = useState<'discounts' | 'expenses'>('discounts')
  const [detailDiscount, setDetailDiscount] = useState<string>()
  const [detailScenario, setDetailScenario] = useState<string>()
  const { simulation, economy } = usePreferences()
  const discounts = discountSteps(simulation.startDiscount, simulation.endDiscount, simulation.stepDiscount, applied.discount)
  const comparing = tab === 'expenses'
  const scenarios = comparisons(expenses)
  const body = comparing || discounts ? JSON.stringify({
    products: [{ product_id: group.product_id }],
    discounts: comparing ? [applied.discount] : discounts,
    calculate_limits: !comparing && (simulation.showBreakEven || simulation.showTarget),
    use_rule_target: !comparing && simulation.showTarget,
    applied_expenses: comparing ? [] : applied.expenses,
    conditional_scenarios: comparing ? scenarios : [],
  }) : undefined
  const path = '/operational/pricing/groups/' + encodeURIComponent(group.group_id)
  const preview = useQuery<Preview>(path + '/preview', body, Boolean(body))
  const groupChanged = preview.status === 404
  useEffect(() => { if (groupChanged && !economy) stale() }, [groupChanged, economy, stale])
  const item = preview.data?.items[0]
  const selected = item?.scenarios.find(row => sameDiscount(row.discount_percent, detailDiscount || applied.discount))
  const compareRow = item?.scenarios[0]
  const selectedScenario = detailScenario === 'normal' ? compareRow : compareRow?.conditional_scenarios.find(row => row.name === detailScenario)
  const isApplied = (scenario: Expense[]) => scenario.length === applied.expenses.length
    && scenario.every(expense => applied.expenses.some(active => active.name === expense.name))
  return <div className="op-group-details" aria-busy={Boolean(preview.loading || preview.stale)}>
    <div className="op-actions op-group-controls">
      <div className="op-tabs" aria-label="Detalhes do cálculo">
        <button type="button" aria-pressed={!comparing} onClick={() => setTab('discounts')}>Descontos</button>
        <button type="button" aria-pressed={comparing} onClick={() => setTab('expenses')}>Comparar despesas</button>
      </div>
      <Link className="op-button op-tertiary op-table-action" to={'?aba=personalizada&produto=' + group.product_id} onClick={event => { event.preventDefault(); onStartSimulation(group.product_id) }}>
        <Calculator size={14} aria-hidden="true" />Simular preço
      </Link>
    </div>
    {!comparing && !discounts && <p className="op-notice">Ajuste o intervalo em <Link to="/operacao/configuracoes?aba=simulacoes">Configurações</Link> para mostrar até 50 descontos.</p>}
    <Status loading={Boolean(body && preview.loading && !preview.stale)} error={preview.error} retry={preview.status === 404 ? stale : preview.reload}
      stale={preview.stale} staleMessage="O resultado anterior não corresponde aos parâmetros atuais." loadingMessage="Calculando cenários..." />
    {item && !item.scenarios.length && <p className="op-notice">{item.reason || group.reason || (!preview.data?.marketplace_profile_id ? withoutFees : !group.pricing_rule_id ? withoutRule : unavailable)}
      {!preview.data?.marketplace_profile_id && <> <Link to="/operacao/configuracoes?aba=taxas">Configurar taxas de venda</Link></>}</p>}
    {comparing && compareRow && <>
      <h3>Resultado com {percentage(applied.discount)} de desconto</h3>
      <div className="op-table-wrap"><table className="op-table op-compare-table"><thead><tr><th>Cenário</th><th>Ganho estimado por unidade</th></tr></thead>
        <tbody><tr tabIndex={0} aria-selected={detailScenario === 'normal'}
          className={['op-scenario-row', isApplied([]) && 'op-applied-row', detailScenario === 'normal' && 'op-selected-row'].filter(Boolean).join(' ')}
          onClick={() => setDetailScenario(detailScenario === 'normal' ? undefined : 'normal')}
          onKeyDown={event => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault()
              setDetailScenario(detailScenario === 'normal' ? undefined : 'normal')
            }
          }}><td>Venda normal{isApplied([]) && <small> · Cenário aplicado</small>}</td>
          <td><Gain value={compareRow.estimated_gain} /></td></tr>
          {compareRow.conditional_scenarios.map(row => {
            const appliedRow = isApplied(scenarios.find(scenario => scenario.name === row.name)?.expenses || [])
            const selectedRow = detailScenario === row.name
            return <tr key={row.name} tabIndex={0} aria-selected={selectedRow}
              className={['op-scenario-row', appliedRow && 'op-applied-row', selectedRow && 'op-selected-row'].filter(Boolean).join(' ')}
              onClick={() => setDetailScenario(selectedRow ? undefined : row.name)}
              onKeyDown={event => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  setDetailScenario(selectedRow ? undefined : row.name)
                }
              }}><td>{row.name}{appliedRow && <small> · Cenário aplicado</small>}</td>
              <td><Gain value={row.gain_after_all_conditional_expenses} /></td></tr>
          })}
        </tbody></table></div>
      {selectedScenario && <SettlementDetails key={detailScenario} settlement={selectedScenario} totalCost={item?.costs?.total_cost} />}
      {!expenses.length && <p className="op-muted">Configure despesas adicionais para comparar outros cenários.</p>}
    </>}
    {!comparing && item && item.scenarios.length > 0 && <>
      <h3>Resultado por desconto</h3><p className="op-muted">Por unidade</p>
      <div className="op-table-wrap"><table className="op-table"><thead><tr><th>Desconto</th><th>Preço com desconto</th><th>Taxas e extras (total)</th><th>Ganho estimado</th></tr></thead>
        <tbody>{item.scenarios.map(row => {
          const appliedRow = sameDiscount(row.discount_percent, applied.discount)
          const selectedRow = detailDiscount != null && sameDiscount(row.discount_percent, detailDiscount)
          return <tr key={row.discount_percent} tabIndex={0} aria-selected={selectedRow}
            className={['op-scenario-row', appliedRow && 'op-applied-row', selectedRow && 'op-selected-row'].filter(Boolean).join(' ')}
            onClick={() => setDetailDiscount(row.discount_percent)}
            onKeyDown={event => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault()
                setDetailDiscount(row.discount_percent)
              }
            }}>
          <td>{percentage(row.discount_percent)}{appliedRow && <small> · Aplicado</small>}</td>
          <td><MoneyValue>{money(row.effective_price)}</MoneyValue></td><td><MoneyValue>{money(row.total_fees_with_conditional_expenses ?? row.total_fees)}</MoneyValue></td>
          <td><Gain value={row.gain_after_all_conditional_expenses} /></td>
        </tr>})}</tbody></table></div>
      {selected && <SettlementDetails key={selected.discount_percent} settlement={selected} title={'Entender o cálculo · ' + percentage(selected.discount_percent)} totalCost={item.costs?.total_cost} />}
      <DiscountLimits item={item} />
    </>}
  </div>
}

function ProductsPricing({ profile, onStartSimulation }: { profile?: FeeProfile; onStartSimulation: (productId: string) => void }) {
  const { economy, simulation } = usePreferences()
  const [search, setSearch] = useState('')
  const [manualSearch, setManualSearch] = useState('')
  const [page, setPage] = useState(1)
  const [discount, setDiscount] = useState(simulation.referenceDiscount)
  const [names, setNames] = useState<string[]>([])
  const [manual, setManual] = useState<AppliedScenario>({ discount: simulation.referenceDiscount, expenses: [] })
  const [selected, setSelected] = useState<string>()
  const [expandedMembers, setExpandedMembers] = useState<string>()
  const [memberPage, setMemberPage] = useState(1)
  const [groupMessage, setGroupMessage] = useState('')
  const expenses = profile?.conditional_expenses || []
  const valid = percent(discount)
  const draft = valid === null ? '' : JSON.stringify({ discount: valid, expenses: expenses.filter(expense => names.includes(expense.name)) })
  const automatic = useDebounced(draft)
  const automaticSearch = useDebounced(search)
  const applied = economy ? manual : automatic ? JSON.parse(automatic) as AppliedScenario : manual
  const query = economy ? manualSearch : automaticSearch
  const pageSize = economy ? 10 : 20
  const body = JSON.stringify({ page, page_size: pageSize, search: query.trim(), ...applied })
  const result = useQuery<GroupPage>('/operational/pricing/groups', body)
  const memberPath = expandedMembers
    ? '/operational/pricing/groups/' + encodeURIComponent(expandedMembers) + '/members?' + new URLSearchParams({
      page: String(memberPage), page_size: economy ? '10' : '20',
    })
    : null
  const memberList = useQuery<Page<ProductChoice>>(memberPath)
  const [visible, setVisible] = useState<{ data: GroupPage; body: string }>()
  if (result.data && !result.loading && !result.error && visible?.data !== result.data) setVisible({ data: result.data, body })
  const pageData = result.data || visible?.data
  const shown = visible && (result.loading || result.error) ? JSON.parse(visible.body) as AppliedScenario & { search: string } : { ...applied, search: query }
  const waiting = result.loading || draft !== JSON.stringify(applied) || search !== query
  const totals = pageData ? `${pageData.total} ${pageData.total === 1 ? 'composição' : 'composições'} · ${pageData.total_products} ${pageData.total_products === 1 ? 'produto' : 'produtos'}` : ''
  const refreshGroups = () => {
    setExpandedMembers(undefined)
    setGroupMessage('A composição mudou. A lista de preços foi atualizada.')
    result.reload()
  }

  function apply(event: FormEvent) {
    event.preventDefault()
    if (draft) setManual(JSON.parse(draft) as AppliedScenario)
  }
  return <>
    <form className="op-search-bar" onSubmit={event => { event.preventDefault(); setPage(1); setManualSearch(search) }}>
      <SearchInput label="Buscar produto ou SKU" placeholder="Buscar produto ou SKU..." value={search} maxLength={180}
        onChange={value => { setSearch(value); if (!economy) setPage(1) }} />
      <Button tone="secondary" type="submit">Buscar</Button>
    </form>
    <section className="op-panel op-sale-scenario">
      <form className="op-scenario-controls" onSubmit={apply}>
        <div className="op-scenario-title"><h2>Simulação de venda</h2>
          <Link to="/operacao/configuracoes?aba=simulacoes" aria-label="Configurações de simulação" title="Configurações de simulação"><Settings2 size={18} /></Link>
        </div>
        <PercentageInput label="Desconto global" value={discount} onChange={setDiscount}
          error={valid === null ? 'Informe um desconto de 0% a 100%.' : undefined} />
        {expenses.length > 0 && <details className="op-expense-disclosure">
          <summary><Receipt size={16} aria-hidden="true" /><span>Despesas</span>
            {expenses.filter(expense => names.includes(expense.name)).length > 0 &&
              <small>{expenses.filter(expense => names.includes(expense.name)).length}</small>}
          </summary>
          <ExpenseChoices options={expenses} names={names} setNames={setNames} />
        </details>}
        {economy && <Button tone="primary" type="submit" disabled={!draft || draft === JSON.stringify(manual)}>Aplicar</Button>}
      </form>
      {profile && <p className="op-muted">As taxas obrigatórias já estão incluídas nos cálculos.</p>}
      {economy && draft !== JSON.stringify(manual) && <p className="op-notice" role="status">{pendingMessage}</p>}
    </section>
    <div className="op-group-heading" aria-busy={Boolean(waiting || result.stale)}><span>{totals}</span>
      {economy && <Button tone="secondary" onClick={result.reload}>Atualizar</Button>}
    </div>
    <Status loading={Boolean(result.loading && !result.stale)} error={result.error} retry={result.reload} stale={Boolean(result.stale || (waiting && pageData))}
      staleMessage="A lista abaixo mostra os últimos dados carregados enquanto a atualização não termina." loadingMessage="Calculando preços..." />
    {groupMessage && <Status message={groupMessage} />}
    {pageData && !pageData.marketplace_profile_id && <p className="op-notice">{withoutFees} <Link to="/operacao/configuracoes?aba=taxas">Taxas de venda</Link></p>}
    {pageData && !pageData.items.length && <p className="op-panel">{shown.search ? 'Não encontramos produtos com esse nome ou código.' : 'Você ainda não cadastrou nenhum produto.'}</p>}
    {pageData && <div className="op-groups" aria-busy={Boolean(waiting || result.stale)}>
      {pageData.items.map(group => {
        const open = selected === group.group_id
        return <article className="op-group" key={group.group_id}>
          <div className="op-group-row">
            <div className="op-group-product">
              <button type="button" className="op-group-title" aria-expanded={open} onClick={() => { setGroupMessage(''); setSelected(open ? undefined : group.group_id) }}>
                {open ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
                <strong>{group.product_name}</strong>
              </button>
              <div className="op-group-product-meta"><small>{group.product_count} {group.product_count === 1 ? 'produto vinculado' : 'produtos vinculados'}</small>
                {group.reason && <small className="op-group-reason">{group.reason}</small>}
                {group.product_count > 1 && <Button tone="tertiary" className="op-members-toggle"
                  aria-expanded={expandedMembers === group.group_id}
                  onClick={() => {
                    setMemberPage(1)
                    setExpandedMembers(expandedMembers === group.group_id ? undefined : group.group_id)
                  }}>{expandedMembers === group.group_id ? 'Ocultar produtos' : 'Ver produtos'}</Button>}
              </div>
            </div>
            <div className="op-group-value"><small>Custo do produto</small><strong><MoneyValue>{money(group.total_cost)}</MoneyValue></strong></div>
            <div className="op-group-value"><small>Ganho com {percentage(shown.discount)}</small><strong><Gain value={group.estimated_gain} /></strong></div>
            <div className="op-group-value"><small>Preço de referência</small><strong><MoneyValue>{money(group.reference_price)}</MoneyValue>{group.reference_price !== null && <CopyPrice value={group.reference_price} />}</strong></div>
            {expandedMembers === group.group_id && <section className="op-members op-group-members" aria-label="Produtos vinculados">
              <Status loading={memberList.loading} error={memberList.error}
                retry={memberList.status === 404 ? refreshGroups : memberList.reload} loadingMessage="Carregando produtos..." />
              {memberList.data && !memberList.error && <><ul>{memberList.data.items.map(product => <li key={product.id}>
                <span>{product.name}{product.sku && <small> · {product.sku}</small>}</span>
                <Link to={'?aba=personalizada&produto=' + product.id} onClick={event => { event.preventDefault(); onStartSimulation(product.id) }}>Simular preço</Link>
              </li>)}</ul><Pager page={memberList.data} onChange={setMemberPage} /></>}
            </section>}
          </div>
          {open && <GroupDetails group={group} applied={shown} expenses={expenses} stale={() => {
            setSelected(undefined)
            setGroupMessage('A composição mudou. A lista de preços foi atualizada.')
            result.reload()
          }} onStartSimulation={onStartSimulation} />}
        </article>
      })}
    </div>}
    {pageData && <Pager page={pageData} onChange={value => { if (waiting && result.loading) return; setSelected(undefined); setPage(value) }} />}
  </>
}

function ProductPicker({ onPick }: { onPick: (product: ProductChoice) => void }) {
  const { economy } = usePreferences()
  const [search, setSearch] = useState('')
  const [manual, setManual] = useState<string>()
  const [page, setPage] = useState(1)
  const automatic = useDebounced(search)
  const query = economy ? manual : automatic
  const result = useQuery<Page<ProductChoice>>(query === undefined ? null : '/products?' + new URLSearchParams({ search: query, page: String(page), page_size: '10' }))
  return <div className="op-picker">
    <form className="op-search-bar" onSubmit={event => { event.preventDefault(); setManual(search); setPage(1) }}>
      <SearchInput label="Buscar produto ou SKU" value={search} onChange={value => { setSearch(value); if (!economy) setPage(1) }} />
      <Button tone="secondary" type="submit">Buscar</Button>
    </form>
    <Status loading={Boolean(query !== undefined && result.loading && !result.stale)} error={result.error} retry={result.reload} stale={result.stale}
      staleMessage="Resultados da busca anterior enquanto a atualização termina." loadingMessage="Carregando produtos..." />
    {result.data && <><div className="op-picker-options" aria-busy={Boolean(result.stale || result.loading)}>{result.data.items.map(product =>
      <Button key={product.id} tone="secondary" onClick={() => onPick(product)}>{product.name}{product.sku ? ' · ' + product.sku : ''}</Button>)}</div>
      {!result.data.items.length && <p>Não encontramos produtos com esse nome ou código.</p>}
      <Pager page={result.data} onChange={setPage} /></>}
  </div>
}

type CustomPricingDraft = {
  objective: 'estimate_gain' | 'find_price'
  announced: string
  discount: string
  goal: string
  kind: 'fixed' | 'markup_percent'
  names: string[]
  override: boolean
  rule: RuleConfiguration
}

function customDraftKey(productId: string) { return `leafa.operational.custom-pricing.${productId}` }

function readCustomDraft(productId: string, empty: CustomPricingDraft): { draft: CustomPricingDraft; explicit: string } {
  try {
    const saved = JSON.parse(sessionStorage.getItem(customDraftKey(productId)) || 'null') as (Partial<CustomPricingDraft> & { explicit?: unknown }) | null
    if (!saved || typeof saved !== 'object') return { draft: empty, explicit: '' }
    const { explicit, ...draft } = saved
    return { draft: { ...empty, ...draft }, explicit: typeof explicit === 'string' ? explicit : '' }
  } catch {
    return { draft: empty, explicit: '' }
  }
}

function writeCustomDraft(productId: string, draft: CustomPricingDraft, explicit: string) {
  try { sessionStorage.setItem(customDraftKey(productId), JSON.stringify({ ...draft, explicit })) }
  catch { /* Keep the draft in component state for the current visit. */ }
}

type ResultStateKind = 'updated' | 'loading' | 'incomplete' | 'stale' | 'error' | 'ready'
function ResultState({ state, message, retry }: { state: ResultStateKind; message: string; retry?: () => void }) {
  return <div className={'op-result-state op-result-state-' + state} role={state === 'error' ? 'alert' : 'status'}
    aria-live={state === 'error' ? 'assertive' : 'polite'} aria-atomic="true" aria-busy={state === 'loading'}>
    {state === 'loading' && <LoadingSpinner />}
    <span>{message}</span>
    {state === 'error' && retry && <Button tone="tertiary" className="op-result-retry" onClick={retry}>Tentar novamente</Button>}
  </div>
}

function CustomPricingPending({ loading, error, retry }: { loading: boolean; error?: string; retry: () => void }) {
  const state: ResultStateKind = error ? 'error' : loading ? 'loading' : 'ready'
  const message = error || (loading ? 'Carregando produto...' : 'Aguardando seleção de produto.')
  return <>
    <section className="op-panel op-custom-summary" aria-label="Resumo do produto" aria-busy={loading}>
      <div><h2>Produto selecionado</h2><p>As informações do produto serão exibidas após o carregamento.</p></div>
      <dl><div><dt>SKU</dt><dd>—</dd></div><div><dt>Custo do produto</dt><dd>—</dd></div>
        <div><dt>Preço de referência</dt><dd>—</dd></div></dl>
    </section>
    <div className="op-custom-layout">
      <section className="op-panel op-custom-form" aria-busy={loading}>
        <h2>Parâmetros da simulação</h2>
      </section>
      <section className="op-panel op-custom-result" aria-label="Resultado da simulação" aria-busy={loading}>
        <h2>Resultado da simulação</h2>
        <ResultState state={state} message={message} retry={retry} />
        <dl className="op-result-primary">
          <div><dt>Ganho estimado por unidade</dt><dd className="op-result-highlight">—</dd></div>
          <div><dt>Preço anunciado</dt><dd className="op-result-highlight">—</dd></div>
          <div><dt>Preço após desconto</dt><dd className="op-result-highlight">—</dd></div>
          <div><dt>Preço mínimo para anunciar</dt><dd className="op-result-highlight">—</dd></div>
        </dl>
        <dl className="op-result-details">
          <div><dt>Taxas e despesas da venda</dt><dd>—</dd></div><div><dt>Desconto aplicado</dt><dd>—</dd></div>
        </dl>
      </section>
    </div>
  </>
}

function CustomPricing({ product, profile, onChooseAnother }: {
  product: ProductChoice
  profile?: FeeProfile
  onChooseAnother: () => void
}) {
  const { economy, simulation } = usePreferences()
  const empty: CustomPricingDraft = {
    objective: 'estimate_gain',
    announced: '',
    discount: simulation.referenceDiscount,
    goal: '',
    kind: 'fixed',
    names: [],
    override: false,
    rule: { strategy_key: 'markup_percent', parameters: { percentage: '', rounding: 'none' } },
  }
  const [saved] = useState(() => readCustomDraft(product.id, empty))
  const [draft, setDraft] = useState<CustomPricingDraft>(saved.draft)
  const [explicit, setExplicit] = useState(saved.explicit)
  useEffect(() => { writeCustomDraft(product.id, draft, explicit) }, [product.id, draft, explicit])
  const change = <K extends keyof typeof draft>(key: K, value: typeof draft[K]) => setDraft(current => ({ ...current, [key]: value }))
  const options = profile?.conditional_expenses || []
  const estimatingGain = draft.objective === 'estimate_gain'
  const discount = percent(draft.discount)
  const announced = draft.announced ? canonicalDecimal(draft.announced, { scale: 2, allowZero: true }) : ''
  const target = draft.goal ? canonicalDecimal(draft.goal, { scale: draft.kind === 'fixed' ? 2 : 6, max: '1000000000000', allowZero: true }) : ''
  const ruleErrors = draft.override ? configurationErrors(draft.rule) : {}
  const validRule = !Object.keys(ruleErrors).length
  const valid = discount !== null && (estimatingGain ? announced !== null : target !== null) && validRule
  const request = valid ? JSON.stringify({
    products: [{ product_id: product.id, ...(estimatingGain && announced ? { announced_price: announced } : {}) }],
    discounts: [discount], promotion_discount_percent: discount,
    target_gain: !estimatingGain && target ? { kind: draft.kind, value: target } : null,
    pricing_override: draft.override ? draft.rule : null,
    applied_expenses: options.filter(expense => draft.names.includes(expense.name)),
  }) : ''
  const automatic = useDebounced(request)
  const applied = valid ? economy ? explicit : automatic || explicit : ''
  const result = useQuery<Preview>('/catalog-simulation/preview', applied || undefined, Boolean(applied))
  const item = result.data?.items[0]
  const stale = Boolean(item && (result.stale || applied !== request))
  const settlement = item?.scenarios[0]
  const rule = useQuery<{name: string; archived_at: string | null}>(product.pricing_rule_id ? '/pricing-rules/' + product.pricing_rule_id : null)
  const gain = settlement?.gain_after_all_conditional_expenses
  const resultState: ResultStateKind = result.error ? 'error' : !valid ? 'incomplete'
    : result.loading ? 'loading' : stale ? 'stale' : economy && !applied ? 'ready' : item ? 'updated' : 'ready'
  const resultMessage = result.error || (resultState === 'incomplete'
    ? item ? 'Os parâmetros atuais estão incompletos. O resultado anterior não corresponde a eles.' : 'Parâmetros incompletos. Informe valores válidos para calcular.'
    : resultState === 'loading' ? 'Atualizando resultado...'
    : resultState === 'stale' ? economy ? pendingMessage : 'Os parâmetros foram alterados. O resultado anterior está desatualizado.'
    : resultState === 'updated' ? 'Resultado atualizado.'
    : economy && !applied ? 'Pronto para calcular.' : 'Aguardando cálculo.')
  const gainMessage = gain?.startsWith('-') && hasAmount(gain) ? loss : settlement?.meets_target != null
    ? settlement.meets_target ? 'Esse preço alcança o ganho desejado considerando os custos e taxas informados.'
      : 'Esse preço cobre os custos considerados, mas não alcança o ganho desejado.'
    : gain && !hasAmount(gain) ? 'A venda cobre os custos e taxas considerados, sem ganho.' : undefined

  return <>
    <section className="op-panel op-custom-summary" aria-label="Produto selecionado">
      <div><h2>{product.name}</h2><p>{product.sku ? 'SKU · ' + product.sku : 'Sem SKU informado'}</p></div>
      <dl><div><dt>Custo do produto</dt><dd>{item?.costs?.total_cost != null ? <MoneyValue>{money(item.costs.total_cost)}</MoneyValue> : '—'}</dd></div>
        <div><dt>Preço de referência</dt><dd>{item?.reference_price != null ? <MoneyValue>{money(item.reference_price)}</MoneyValue> : '—'}</dd></div></dl>
      <Button tone="tertiary" className="op-compact-action" onClick={onChooseAnother}><Search size={14} aria-hidden="true" />Trocar produto</Button>
    </section>
    <fieldset className="op-custom-objective" aria-labelledby="op-custom-objective-title">
      <legend id="op-custom-objective-title">O que você quer descobrir?</legend>
      <label><input type="radio" name={'pricing-objective-' + product.id} checked={estimatingGain} onChange={() => change('objective', 'estimate_gain')} />Quanto ganho com determinado preço</label>
      <label><input type="radio" name={'pricing-objective-' + product.id} checked={!estimatingGain} onChange={() => change('objective', 'find_price')} />Qual preço preciso cobrar para atingir meu ganho</label>
    </fieldset>
    <div className="op-custom-layout">
    <form className="op-panel op-custom-form" onSubmit={event => { event.preventDefault(); if (request) { setExplicit(request); if (request === applied) result.reload() } }}>
      <h2>Parâmetros da venda</h2>
      {estimatingGain
        ? <CurrencyInput label="Preço anunciado" value={draft.announced} onChange={value => change('announced', value)} help="Preço temporário. Se vazio, a regra define o preço." />
        : <div className="op-grid op-simulation-fields">
          <SelectInput label="Tipo de ganho desejado" value={draft.kind} onChange={kind => {
            if (kind === 'fixed' || kind === 'markup_percent') change('kind', kind)
          }}>
            <option value="fixed">Ganho fixo</option><option value="markup_percent">Percentual de acréscimo sobre o custo</option>
          </SelectInput>
          {draft.kind === 'fixed' ? <CurrencyInput label="Ganho desejado" value={draft.goal} onChange={value => change('goal', value)} />
            : <PercentageInput label="Ganho desejado" value={draft.goal} max="1000000000000" onChange={value => change('goal', value)} />}
        </div>}
      <div className="op-custom-shared-fields">
        <PercentageInput label="Desconto da promoção" value={draft.discount} onChange={value => change('discount', value)} error={discount === null ? 'Informe um desconto de 0% a 100%.' : undefined} />
        <ExpenseChoices options={options} names={draft.names} setNames={value => change('names', value)} />
        <div className="op-custom-rule">
          <label className="op-checkbox"><input type="checkbox" checked={draft.override} onChange={event => change('override', event.target.checked)} />Usar uma regra temporária</label>
          <p className="op-muted op-custom-form-description">Regra de preço · {rule.data?.name || (product.pricing_rule_id ? 'Carregando regra...' : 'Nenhuma selecionada')}</p>
          {draft.override && <RuleFields value={draft.rule} errors={ruleErrors} onChange={value => change('rule', value)} />}
        </div>
      </div>
      <div className="op-actions"><Button tone="primary" type="submit" disabled={!valid}>Calcular</Button>
        <Button tone="secondary" onClick={() => { setDraft(empty); setExplicit('') }}>Restaurar valores</Button></div>
    </form>
    <section className="op-panel op-custom-result" aria-label="Resultado da simulação" aria-busy={Boolean(result.loading)}>
      <h2>{estimatingGain ? 'Resultado da venda' : 'Preço para atingir seu ganho'}</h2>
      <ResultState state={resultState} message={resultMessage} retry={result.reload} />
      {estimatingGain ? <dl className="op-result-primary">
        <div><dt>Ganho ou prejuízo estimado</dt><dd className="op-result-highlight"><Gain value={gain ?? null} /></dd></div>
        <div><dt>Preço após desconto</dt><dd className="op-result-highlight">{settlement?.effective_price != null ? <MoneyValue>{money(settlement.effective_price)}</MoneyValue> : '—'}</dd></div>
        <div><dt>Preço anunciado</dt><dd className="op-result-highlight">{item?.announced_price_used != null
          ? <><MoneyValue>{money(item.announced_price_used)}</MoneyValue>{item.announced_price_used !== item.reference_price && <CopyPrice value={item.announced_price_used} />}</>
          : '—'}</dd></div>
        <div><dt>Taxas e despesas</dt><dd className="op-result-highlight">{settlement ? <MoneyValue>{money(settlement.total_fees_with_conditional_expenses ?? settlement.total_fees)}</MoneyValue> : '—'}</dd></div>
      </dl> : <dl className="op-result-primary">
        <div><dt>Preço mínimo anunciado</dt><dd className="op-result-highlight">{item?.recommendation?.announced_price
          ? <><MoneyValue>{money(item.recommendation.announced_price)}</MoneyValue><CopyPrice value={item.recommendation.announced_price} /></>
          : item?.recommendation ? 'Nenhum preço viável' : item ? 'Não calculado' : '—'}</dd></div>
        <div><dt>Ganho estimado neste preço</dt><dd className="op-result-highlight"><Gain value={item?.recommendation?.promotion?.gain_after_all_conditional_expenses ?? null} /></dd></div>
      </dl>}
      {estimatingGain && gainMessage && <p className="op-result-status">{gainMessage}</p>}
      {item && !settlement && <p className="op-notice op-result-status" role="status">{item.reason
        || (!result.data?.marketplace_profile_id ? withoutFees
          : !product.pricing_rule_id && !item.announced_price_used ? withoutRule : unavailable)}</p>}
      {item && !settlement && !result.data?.marketplace_profile_id && <Link to="/operacao/configuracoes?aba=taxas">Configurar taxas de venda</Link>}
      <dl className="op-result-details">
        {!estimatingGain && <div><dt>Ganho desejado calculado</dt><dd>{item?.recommendation?.target_gain != null ? <MoneyValue>{money(item.recommendation.target_gain)}</MoneyValue> : '—'}</dd></div>}
        {estimatingGain && <div><dt>Desconto aplicado</dt><dd>{settlement ? percentage(settlement.discount_percent) : '—'}</dd></div>}
      </dl>
      {estimatingGain && settlement && <SettlementDetails settlement={settlement} totalCost={item?.costs?.total_cost} showGainHelp={false} />}
      {!estimatingGain && item?.recommendation?.promotion && <SettlementDetails settlement={item.recommendation.promotion} title="Detalhamento do preço recomendado" totalCost={item.costs?.total_cost} showGainHelp={false} />}
      {estimatingGain && item?.discount_limits?.break_even && <div className="op-limits"><p><strong>Maior desconto sem prejuízo</strong><span>{item.discount_limits.break_even.maximum_discount_percent !== null ? truncatedPercentage(item.discount_limits.break_even.maximum_discount_percent) : 'Nenhum desconto viável'}</span></p></div>}
    </section>
    </div>
  </>
}

export function Pricing() {
  const [params, setParams] = useSearchParams()
  const productId = params.get('produto')
  const custom = params.get('aba') === 'personalizada'
  const profile = useQuery<FeeProfile[]>('/marketplace-fee-profiles')
  const product = useQuery<ProductChoice>(productId ? '/products/' + encodeURIComponent(productId) : null)
  function startSimulation(id: string) {
    try { sessionStorage.removeItem(customDraftKey(id)) } catch { /* Continue navigation when storage is unavailable. */ }
    setParams({ aba: 'personalizada', produto: id })
  }
  return <div className="op-pricing">
    <header className="op-heading"><h1>Precificação</h1><p>Consulte os preços calculados e os ganhos estimados.</p></header>
    <QueryTabs
      label="Simulações de preço"
      param="aba"
      defaultValue=""
      tabs={[
        { value: '', label: 'Preços dos produtos' },
        { value: 'personalizada', label: 'Simulação personalizada' },
      ]}
    />
    <Status error={profile.error} retry={profile.reload} />
    {custom ? <>
      <p className="op-muted">Use o preço de referência como ponto de partida ou informe o preço anunciado.</p>
      {productId
        ? product.data ? <CustomPricing key={productId} product={product.data} profile={profile.data?.[0]}
          onChooseAnother={() => setParams({ aba: 'personalizada' })} />
          : <CustomPricingPending loading={product.loading} error={product.error} retry={product.reload} />
        : <ProductPicker onPick={choice => setParams({ aba: 'personalizada', produto: choice.id })} />}
    </> : <ProductsPricing profile={profile.data?.[0]} onStartSimulation={startSimulation} />}
  </div>
}
