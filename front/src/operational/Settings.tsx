import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { ApiError } from '../api/client'
import { useFormAction } from '../api/hooks'
import type { Rule } from '../pages/trading/types'
import { strategyName } from '../pages/trading/PricingCalculator'
import { discountSteps, usePreferences } from './preferences'
import { RuleDrawer } from './RuleEditor'
import { Button, CurrencyInput, Pager, PercentageInput, Status, TextInput, canonicalDecimal, useQuery, type Page } from './ui'
import { requestBody, type Band, type Expense, type FeeProfile } from './simulation'

const tabs = [
  ['taxas', 'Taxas de venda'], ['regras', 'Regras de preço'], ['simulacoes', 'Simulações'],
  ['aparencia', 'Aparência'], ['desempenho', 'Desempenho'],
] as const

const initialBand: Band = { minimum_price: '0', maximum_price: null, commission_percent: '', fixed_fee: '' }
const initialExpense: Expense = { name: '', percent: '0', fixed_amount: '0', percent_cap: null }
const emptyProfile = { mandatory_percent: '0', mandatory_fixed_fee: '0', mandatory_percent_cap: null, bands: [initialBand], conditional_expenses: [] as Expense[] }
type FeeDraft = Omit<FeeProfile, 'id' | 'marketplace_key'>
const feeErrors: Record<string, string> = {
  band_start_at_zero: 'A primeira faixa deve começar em R$ 0,00.',
  band_max_greater_than_min: 'O limite superior deve ser maior que o valor inicial.',
  last_band_open_ended: 'Deixe a última faixa sem limite superior.',
  bands_contiguous: 'Use o mesmo valor no fim desta faixa e no início da próxima.',
  combined_rate_less_than_100: 'A comissão e a taxa percentual obrigatória somadas devem ficar abaixo de 100%.',
}

function FeesForm({ initial, onSaved }: { initial?: FeeProfile; onSaved: (profile: FeeProfile) => void }) {
  const { api, identity } = useAuth()
  const admin = identity?.user.role === 'admin'
  const [draft, setDraft] = useState<FeeDraft>(initial || emptyProfile)
  const [error, setError] = useState('')
  const [specificFields, setSpecificFields] = useState<Record<string, string>>({})
  const form = useFormAction()
  const fields = { ...form.fields, ...specificFields }
  const change = <K extends keyof FeeDraft>(field: K, value: FeeDraft[K]) => setDraft(current => ({ ...current, [field]: value }))
  const bandChange = (index: number, part: Partial<Band>) => change('bands', draft.bands.map((band, row) => row === index ? { ...band, ...part } : band))
  const expenseChange = (index: number, part: Partial<Expense>) => change('conditional_expenses', draft.conditional_expenses.map((expense, row) => row === index ? { ...expense, ...part } : expense))
  const cash = (value: string) => canonicalDecimal(value, { scale: 2, allowZero: true })
  const rate = (value: string) => canonicalDecimal(value, { scale: 6, max: '100', allowZero: true })

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!admin) return
    setError('')
    setSpecificFields({})
    const mandatoryPercent = rate(draft.mandatory_percent)
    const mandatoryFixed = cash(draft.mandatory_fixed_fee)
    const cap = draft.mandatory_percent_cap ? cash(draft.mandatory_percent_cap) : null
    const bands = draft.bands.map(band => ({
      minimum_price: cash(band.minimum_price),
      maximum_price: band.maximum_price === null ? null : cash(band.maximum_price),
      commission_percent: rate(band.commission_percent),
      fixed_fee: cash(band.fixed_fee),
    }))
    const expenses = draft.conditional_expenses.map(expense => ({
      name: expense.name.trim(),
      percent: rate(expense.percent),
      fixed_amount: cash(expense.fixed_amount),
      percent_cap: expense.percent_cap ? cash(expense.percent_cap) : null,
    }))
    if (mandatoryPercent === null || mandatoryFixed === null || (draft.mandatory_percent_cap && cap === null)
        || bands.some((band, i) => band.minimum_price === null || band.commission_percent === null || band.fixed_fee === null || (i < bands.length - 1 && band.maximum_price === null))
        || expenses.some((expense, i) => !expense.name || expense.percent === null || expense.fixed_amount === null || (draft.conditional_expenses[i].percent_cap && expense.percent_cap === null))) {
      setError('Confira os valores destacados e preencha as taxas de cada faixa.')
      return
    }
    const body = { mandatory_percent: mandatoryPercent, mandatory_fixed_fee: mandatoryFixed, mandatory_percent_cap: cap, bands, conditional_expenses: expenses }
    await form.run(async () => {
      const path = '/marketplace-fee-profiles' + (initial ? '/' + initial.id : '')
      let profile: FeeProfile
      try {
        profile = await api<FeeProfile>(path, requestBody(initial ? body : { ...body, marketplace_key: 'tiktok_shop' }, initial ? 'PATCH' : 'POST'))
      } catch (cause) {
        if (cause instanceof ApiError) setSpecificFields(Object.fromEntries(cause.fields.filter(field => feeErrors[field.code])
          .map(field => [field.field.replace(/^body\./, ''), feeErrors[field.code]])))
        throw cause
      }
      setDraft(profile)
      onSaved(profile)
    }, { success: 'Alterações salvas.' })
  }

  function addBand() {
    const last = draft.bands.at(-1)!
    change('bands', [...draft.bands.slice(0, -1), { ...last, maximum_price: '' }, { ...initialBand, minimum_price: '' }])
  }
  function removeBand(index: number) {
    const bands = draft.bands.filter((_, row) => row !== index)
    change('bands', bands.map((band, row) => ({ ...band, maximum_price: bands[row + 1]?.minimum_price ?? null })))
  }

  return <form className="op-panel op-settings-form" onSubmit={submit}>
    <h2>TikTok Shop</h2>
    <p className="op-muted">Alterar as taxas atualiza os cálculos no Leafa. Os anúncios na sua loja permanecem como estão.</p>
    {!initial && <p className="op-notice">Configure as taxas da sua loja para calcular o ganho estimado por venda.</p>}
    <Status error={error || form.error || undefined} />
    {form.success && <p role="status">{form.success}</p>}
    <fieldset disabled={!admin || form.busy} className="op-fee-fieldset">
      <legend>Despesas obrigatórias</legend>
      <div className="op-grid op-simulation-fields">
        <PercentageInput label="Taxa percentual obrigatória" value={draft.mandatory_percent} onChange={value => change('mandatory_percent', value)} required error={fields.mandatory_percent} />
        <CurrencyInput label="Taxa fixa obrigatória" value={draft.mandatory_fixed_fee} onChange={value => change('mandatory_fixed_fee', value)} required error={fields.mandatory_fixed_fee} />
        <CurrencyInput label="Limite da taxa percentual (opcional)" value={draft.mandatory_percent_cap || ''} onChange={value => change('mandatory_percent_cap', value || null)} error={fields.mandatory_percent_cap} />
      </div>
    </fieldset>
    <fieldset disabled={!admin || form.busy} className="op-fee-fieldset">
      <legend>Faixas de preço com desconto</legend>
      <p className="op-muted">A primeira faixa começa em R$ 0,00. A última fica sem limite superior.</p>
      {draft.bands.map((band, index) => <section className="op-fee-row" key={index} aria-label={'Faixa ' + (index + 1)}>
        <div className="op-grid op-simulation-fields">
          <CurrencyInput label="A partir de" value={band.minimum_price} onChange={value => {
            const bands = draft.bands.map((row, i) => i === index ? { ...row, minimum_price: value } : i === index - 1 ? { ...row, maximum_price: value } : row)
            change('bands', bands)
          }} disabled={index === 0} required error={fields['bands.' + index + '.minimum_price']} />
          {index < draft.bands.length - 1 ? <CurrencyInput label="Até (limite exclusivo)" value={band.maximum_price || ''} onChange={value => {
            const bands = draft.bands.map((row, i) => i === index ? { ...row, maximum_price: value } : i === index + 1 ? { ...row, minimum_price: value } : row)
            change('bands', bands)
          }} required error={fields['bands.' + index + '.maximum_price']} /> : <p className="op-muted">Sem limite superior</p>}
          <PercentageInput label="Comissão" value={band.commission_percent} onChange={commission_percent => bandChange(index, { commission_percent })} required error={fields['bands.' + index + '.commission_percent']} />
          <CurrencyInput label="Tarifa fixa" value={band.fixed_fee} onChange={fixed_fee => bandChange(index, { fixed_fee })} required error={fields['bands.' + index + '.fixed_fee']} />
        </div>
        {admin && draft.bands.length > 1 && index > 0 && <Button tone="secondary" onClick={() => removeBand(index)}>Remover faixa</Button>}
      </section>)}
      {admin && <Button tone="secondary" disabled={draft.bands.length >= 50} onClick={addBand}>Adicionar faixa</Button>}
    </fieldset>
    <fieldset disabled={!admin || form.busy} className="op-fee-fieldset">
      <legend>Despesas adicionais</legend>
      <p className="op-muted">Cadastre somente despesas que variam conforme a venda. Se o frete já entra nas taxas obrigatórias, deixe esse valor apenas lá.</p>
      {draft.conditional_expenses.map((expense, index) => <section className="op-fee-row" key={index} aria-label={'Despesa ' + (index + 1)}>
        <div className="op-grid op-simulation-fields op-conditional-expenses-grid">
          <TextInput label="Nome da despesa" value={expense.name} maxLength={180} onChange={name => expenseChange(index, { name })} required error={fields['conditional_expenses.' + index + '.name']} />
          <PercentageInput label="Percentual sobre o preço com desconto" value={expense.percent} onChange={percent => expenseChange(index, { percent })} required />
          <CurrencyInput label="Valor fixo" value={expense.fixed_amount} onChange={fixed_amount => expenseChange(index, { fixed_amount })} required />
          <CurrencyInput label="Limite percentual (opcional)" value={expense.percent_cap || ''} onChange={value => expenseChange(index, { percent_cap: value || null })} />
        </div>
        {admin && <Button tone="secondary" onClick={() => change('conditional_expenses', draft.conditional_expenses.filter((_, row) => row !== index))}>Remover despesa</Button>}
      </section>)}
      {admin && <Button tone="secondary" disabled={draft.conditional_expenses.length >= 10}
        onClick={() => change('conditional_expenses', [...draft.conditional_expenses, initialExpense])}>Adicionar despesa</Button>}
    </fieldset>
    {admin && <div className="op-actions"><Button tone="primary" type="submit" disabled={form.busy}>{form.busy ? 'Salvando...' : 'Salvar taxas'}</Button></div>}
  </form>
}

function FeesSettings() {
  const result = useQuery<FeeProfile[]>('/marketplace-fee-profiles')
  const [saved, setSaved] = useState<FeeProfile>()
  return <><Status loading={result.loading} error={result.error} retry={result.reload} loadingMessage="Carregando taxas..." />
    {result.data && <FeesForm initial={saved || result.data[0]} onSaved={setSaved} />}</>
}

function RulesSettings() {
  const { identity } = useAuth()
  const { economy } = usePreferences()
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<Rule | 'new'>()
  const result = useQuery<Page<Rule>>('/pricing-rules?' + new URLSearchParams({ page: String(page), page_size: economy ? '10' : '20' }))
  const admin = identity?.user.role === 'admin'
  return <section className="op-panel">
    <div className="op-panel-heading"><h2>Regras de preço</h2>{admin && <Button tone="primary" onClick={() => setEditing('new')}>Nova regra de preço</Button>}</div>
    <Status loading={result.loading} error={result.error} retry={result.reload} loadingMessage="Carregando regras..." />
    {result.data && <>
      {!result.data.items.length && <p className="op-muted">Cadastre uma regra para calcular os preços de referência dos produtos.</p>}
      <ul className="op-settings-list">{result.data.items.map(rule => <li key={rule.id}>
        <div><strong>{rule.name}</strong><p className="op-muted">{strategyName(rule.strategy_key)}{rule.is_default ? ' · Regra padrão' : ''}</p></div>
        {admin && <Button tone="secondary" onClick={() => setEditing(rule)}>Editar regra</Button>}
      </li>)}</ul>
      <Pager page={result.data} onChange={setPage} />
    </>}
    {editing && <RuleDrawer item={editing === 'new' ? undefined : editing} onClose={() => setEditing(undefined)}
      onSaved={() => { setEditing(undefined); result.reload() }} />}
  </section>
}

function SimulationSettings() {
  const { simulation, setSimulation } = usePreferences()
  const [draft, setDraft] = useState(simulation)
  const [message, setMessage] = useState('')
  const change = <K extends keyof typeof draft>(key: K, value: typeof draft[K]) => {
    setDraft(current => ({ ...current, [key]: value }))
    setMessage('')
  }
  const fields = [
    ['referenceDiscount', 'Desconto de referência'],
    ['startDiscount', 'Desconto inicial da tabela'],
    ['endDiscount', 'Desconto final da tabela'],
    ['stepDiscount', 'Intervalo entre descontos'],
  ] as const
  const discounts = discountSteps(draft.startDiscount, draft.endDiscount, draft.stepDiscount, draft.referenceDiscount)
  return <form className="op-panel op-settings-form" onSubmit={event => {
    event.preventDefault()
    if (!discounts) return
    setSimulation(draft)
    setMessage('Alterações salvas.')
  }}>
    <h2>Simulações</h2>
    <div className="op-grid op-simulation-fields">{fields.map(([key, label]) => <PercentageInput key={key} label={label}
      value={draft[key]} onChange={value => change(key, value)} required allowZero={key !== 'stepDiscount'} />)}</div>
    {!discounts && <p className="op-notice" role="alert">Use descontos entre 0% e 100%, com início menor ou igual ao fim. Aumente o intervalo para manter até 50 descontos, incluindo os extremos e o desconto de referência.</p>}
    <label className="op-checkbox"><input type="checkbox" checked={draft.showBreakEven} onChange={event => change('showBreakEven', event.target.checked)} />Mostrar limite sem prejuízo</label>
    <label className="op-checkbox"><input type="checkbox" checked={draft.showTarget} onChange={event => change('showTarget', event.target.checked)} />Mostrar limite mantendo o ganho desejado</label>
    <div className="op-actions"><Button tone="primary" type="submit" disabled={!discounts}>Salvar preferências</Button>{message && <span role="status">{message}</span>}</div>
  </form>
}

function Appearance() {
  const { theme, setTheme } = usePreferences()
  return <section className="op-panel"><h2>Aparência</h2>
    <fieldset className="op-fee-fieldset"><legend>Tema</legend>
      {([['light', 'Claro'], ['dark', 'Escuro'], ['system', 'Usar configuração do computador']] as const).map(([value, label]) =>
        <label className="op-checkbox" key={value}><input type="radio" name="op-theme" checked={theme === value} onChange={() => setTheme(value)} />{label}</label>)}
    </fieldset>
  </section>
}

function Performance() {
  const { economy, setEconomy } = usePreferences()
  return <section className="op-panel"><h2>Desempenho</h2>
    <label className="op-checkbox"><input type="checkbox" checked={economy} onChange={event => setEconomy(event.target.checked)} />Modo econômico</label>
    <p className="op-muted">Reduz animações e atualizações automáticas para melhorar o funcionamento em computadores mais lentos.</p>
  </section>
}

export function Settings() {
  const [params] = useSearchParams()
  const active = tabs.find(([key]) => key === params.get('aba'))?.[0] || 'taxas'
  return <div className="op-settings">
    <header className="op-heading"><h1>Configurações</h1></header>
    <nav className="op-tabs" aria-label="Configurações operacionais">{tabs.map(([key, label]) =>
      <Link to={'?aba=' + key} key={key} aria-current={active === key ? 'page' : undefined}>{label}</Link>)}</nav>
    {active === 'taxas' && <FeesSettings />}
    {active === 'regras' && <RulesSettings />}
    {active === 'simulacoes' && <SimulationSettings />}
    {active === 'aparencia' && <Appearance />}
    {active === 'desempenho' && <Performance />}
  </div>
}
