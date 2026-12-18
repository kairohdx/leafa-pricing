import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Calculator, ChevronDown, Ellipsis, Pencil, Plus, Trash2 } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { MoneyValue } from '../components/MoneyValue'
import { useFormAction } from '../api/hooks'
import { ApiError } from '../api/client'
import type { Product } from '../pages/catalog/types'
import { Picker, UnitField, useList, useUnits, type OperationalMaterial, type OperationalStage } from './catalog'
import { RuleDrawer, type Rule } from './RuleEditor'
import { usePreferences } from './preferences'
import { configurationRows } from '../pages/trading/PricingCalculator'
import { MaterialDrawer, StageDrawer } from './Supplies'
import { DependencyDrawer } from './ImpactConfirm'
import { strategyDescription, strategyFieldLabel, strategyName } from './strategies'
import { Button, Dialog, GuardChanges, Pager, QuantityInput, ResultMessage, SearchInput, SkuInput, Status, TextArea, TextInput, canonicalDecimal, decimal, money, useDebounced, useQuery, QueryTabs  } from './ui'

const listPath = '/operacao/produtos'
const quantityOptions = { scale: 6, max: '9223372036854.775807', allowZero: false }
const steps = ['Identificação do produto', 'Materiais utilizados', 'Custos de produção', 'Definir preço de venda', 'Conferir produto']

type ListedProduct = Omit<Product, 'materials' | 'production_stages'> & {
  total_cost: string | null; reference_price: string | null
}
type ProductDetail = Product & { material_records: OperationalMaterial[]; pricing_rule: Rule | null }

function isZeroAmount(value: string) { return /^-?0(?:\.0+)?$/.test(value) }

function financialResultClass(value?: string | null) {
  if (value == null || isZeroAmount(value)) return 'op-neutral'
  return value.startsWith('-') ? 'op-loss' : 'op-gain'
}

function summaryRuleLabel(strategy: string, label: string) {
  if (label === 'Arredondamento comercial') return 'Ajuste comercial'
  if (strategy === 'fixed_gain') return 'Ganho desejado'
  if (strategy === 'fixed_addition') return 'Acréscimo fixo'
  if (strategy === 'cost_multiplier') return 'Multiplicador'
  if (strategy === 'markup_percent' || strategy === 'markup_fees') return 'Acréscimo'
  if (strategy === 'target_margin') return 'Margem'
  if (label === 'Taxas/comissões (%)') return 'Taxas manuais'
  if (label === 'Custo adicional fixo') return 'Custo fixo'
  if (label === 'Origem das taxas') return 'Origem'
  return label.replace(' (%)', '')
}

export function ProductList() {
  const { api, identity } = useAuth()
  const location = useLocation()
  const state = location.state as { message?: string } | null
  const [params, setParams] = useSearchParams()
  const archived = params.get('archived') === 'true'
  const initialSearch = params.get('search') || ''
  const initialPage = Math.max(1, Number(params.get('page')) || 1)
  const list = useList<ListedProduct>('/operational/products?archived=' + archived, initialSearch, initialPage)
  const [action, setAction] = useState<{ kind: 'archive' | 'restore'; row: ListedProduct; loading?: boolean; error?: string; retryCheck?: boolean; blocked?: { total: number; items: { id: string; name: string; type_name: string; state: string }[] } }>()
  const [showBlockedDependencies, setShowBlockedDependencies] = useState(false)
  const [message, setMessage] = useState(state?.message ?? '')
  const form = useFormAction()
  const admin = identity?.user.role === 'admin'
  async function confirm() {
    if (!action) return
    await form.run(async () => {
      const { row, kind } = action
      try { await api('/products/' + row.id + '/' + kind, { method: 'POST' }) }
      catch (cause) {
        if (cause instanceof ApiError && cause.code === 'archived_dependencies' && cause.details) {
          setAction({ kind, row, blocked: { total: cause.details.total ?? 0,
            items: (cause.details.items ?? []).map(item => ({ ...item, type_name: item.type_name || item.type || 'Dependência', state: item.state || 'Arquivada' })) } })
          return
        }
        if (cause instanceof ApiError && cause.code === 'sku_in_use') {
          setAction({ kind, row, error: 'Não é possível restaurar o produto: este SKU está em uso por outro produto ativo.' })
          return
        }
        throw cause
      }
      setAction(undefined)
      setMessage(kind === 'archive' ? 'Produto arquivado.' : 'Produto restaurado.')
      list.reload()
    })
  }
  async function requestAction(row: ListedProduct, kind: 'archive' | 'restore') {
    setAction({ row, kind, loading: kind === 'restore' })
    if (kind === 'archive') return
    try {
      const query = new URLSearchParams({ page: '1', page_size: '3' })
      const dependencies = await api<{ total: number; items: { id: string; name: string; type_name: string; state: string }[] }>(`/dependencies/archived_product/${row.id}?${query}`)
      setAction({ row, kind, ...(dependencies.total ? { blocked: dependencies } : {}) })
    } catch {
      setAction({ row, kind, retryCheck: true, error: 'Não foi possível verificar as dependências arquivadas. Tente novamente.' })
    }
  }
  function submitSearch(event: FormEvent) {
    list.onSubmit(event)
    const next = new URLSearchParams(params)
    if (list.input.trim()) next.set('search', list.input.trim()); else next.delete('search')
    next.delete('page'); setParams(next)
  }
  const returnTo = location.pathname + location.search
  return <>
    <header className="op-heading"><div><h1>Meus produtos</h1><p>Cadastre seus produtos e organize os custos de cada um.</p></div>
      {admin && <Link className="op-button op-primary" to={listPath + '/novo'}><Plus size={16} aria-hidden="true" />Novo produto</Link>}
    </header>
    <div className="op-stack" aria-busy={Boolean(list.loading || list.stale)}>
      <form className="op-search" onSubmit={submitSearch}>
        <SearchInput label="Buscar produtos" placeholder="Buscar por nome ou código..." value={list.input} onChange={list.setInput} />
        <Button type="submit">Buscar</Button>
      </form>
      <QueryTabs
        label="Visualização dos produtos"
        param="archived"
        defaultValue="false"
        design="secondary"
        clearParams={['page']}
        tabs={[
          { value: 'false', label: 'Ativos' },
          { value: 'true', label: 'Arquivados' },
        ]}
      />
      <Status loading={Boolean(list.loading && !list.stale)} loadingMessage="Carregando produtos..." error={list.error}
        retry={list.reload} stale={list.stale}
        staleMessage="A lista anterior permanece visível enquanto os produtos são atualizados." />
      <ResultMessage message={message} onExpire={setMessage} />
      {list.data && <>{list.data.items.length ? <div className="op-table-wrap"><table className="op-table">
        <thead><tr><th scope="col">Produto</th><th scope="col">Situação</th><th scope="col">Custo unitário</th>
          <th scope="col">Preço de referência</th><th scope="col">Ações</th></tr></thead>
        <tbody>{list.data.items.map(row => <tr key={row.id}>
          <th scope="row">{row.name}{row.sku && <small className="op-row-subtitle">{row.sku}</small>}</th>
          <td>{row.archived_at ? 'Arquivado' : 'Ativo'}</td><td className="op-amount"><MoneyValue>{money(row.total_cost)}</MoneyValue></td>
          <td className="op-amount"><MoneyValue>{money(row.reference_price)}</MoneyValue></td><td><div className="op-actions op-product-actions">
            {admin && <Link className="op-button op-table-action" to={listPath + '/' + row.id} state={{ returnTo }}><Pencil size={14} aria-hidden="true" />Editar</Link>}
            {!row.archived_at && <Link className="op-button op-table-action" to={'/operacao/precificacao?produto=' + row.id}><Calculator size={14} aria-hidden="true" />Simular</Link>}
            {admin && <ProductRowActions row={row} onAction={kind => void requestAction(row, kind)} />}
      </div></td>
        </tr>)}</tbody>
      </table></div> : <p className="op-panel">{list.stale ? 'Atualizando a lista de produtos...'
        : list.search ? 'Não encontramos produtos com esse nome ou código.'
          : archived ? 'Nenhum produto arquivado.' : 'Você ainda não cadastrou nenhum produto.'}</p>}
        <Pager page={list.data} onChange={page => { list.onChange(page); const next = new URLSearchParams(params); next.set('page', String(page)); setParams(next) }} /></>}
    </div>
    {action && <Dialog title={action.kind === 'archive' ? 'Arquivar produto' : 'Restaurar produto'}
      onClose={() => setAction(undefined)} busy={form.busy}>
      {action.loading ? <Status loading loadingMessage="Verificando se o produto pode ser restaurado..." /> : action.error ? null : action.blocked ? <section className="op-dependency-notice">
        <p>Não é possível restaurar o produto. {action.blocked.total} {action.blocked.total === 1 ? 'dependência arquivada impede' : 'dependências arquivadas impedem'} a restauração:</p>
        <ul>{action.blocked.items.slice(0, 3).map(item => <li key={item.id}><strong>{item.name}</strong><small>{item.type_name} · {item.state}</small></li>)}</ul>
        <p className="op-muted">Restaure as dependências ou remova seus vínculos no produto antes de continuar.</p>
        <Button className="op-impact-trigger" onClick={() => setShowBlockedDependencies(true)}>
          Listar dependências arquivadas ({action.blocked.total})
        </Button>
      </section> : <><p>{action.kind === 'archive' ? `Deseja arquivar ${action.row.name}?` : `Deseja restaurar ${action.row.name}?`}</p>
        <p className="op-muted">O histórico e a composição serão preservados.</p></>}
      <div className="op-product-action-feedback">
        <Status error={action.error || form.error} />
        {action.retryCheck && <Button onClick={() => void requestAction(action.row, action.kind)}>Verificar novamente</Button>}
        {action.error && action.kind === 'restore' && <Link className="op-button op-table-action" to={listPath + '/' + action.row.id} state={{ returnTo }}><Pencil size={14} aria-hidden="true" />Editar produto</Link>}
      </div>
      <div className="op-actions op-actions-end">{action.blocked && <Link className="op-button op-secondary" to={listPath + '/' + action.row.id} state={{ returnTo }}>Editar produto</Link>}
        <Button disabled={form.busy} onClick={() => setAction(undefined)}>Cancelar</Button>
        {!action.loading && !action.error && !action.blocked && <Button tone={action.kind === 'archive' ? 'danger' : 'primary'} disabled={form.busy} onClick={() => void confirm()}>
          {action.kind === 'archive' ? 'Arquivar' : 'Restaurar'}
        </Button>}
      </div>
    </Dialog>}
    {showBlockedDependencies && action?.blocked && <DependencyDrawer title="Dependências arquivadas" total={action.blocked.total} contentType="archived-dependencies"
      pathFor={(page, search) => `/dependencies/archived_product/${action.row.id}?${new URLSearchParams({ page: String(page), page_size: '20', search })}`}
      onClose={() => setShowBlockedDependencies(false)} />}
  </>
}

function ProductRowActions({ row, onAction }: {
  row: ListedProduct; onAction: (kind: 'archive' | 'restore') => void
}) {
  const menuId = useId()
  const menu = useRef<HTMLDivElement>(null)
  const [expanded, setExpanded] = useState(false)
  function closeMenu() {
    setExpanded(false)
    if (menu.current?.matches(':popover-open')) menu.current.hidePopover()
  }
  return <>
    <Button tone="tertiary" className="op-icon op-row-menu-trigger" aria-label={'Mais ações para ' + row.name}
      aria-controls={menuId} aria-expanded={expanded} popoverTarget={menuId} popoverTargetAction="toggle">
      <Ellipsis size={18} aria-hidden="true" />
    </Button>
    <div ref={menu} id={menuId} className="op-row-menu" popover="auto" role="group"
      aria-label={'Ações adicionais para ' + row.name}
      onToggle={event => setExpanded(event.currentTarget.matches(':popover-open'))}
      onClick={closeMenu}>
      <Link className="op-button op-secondary" to={listPath + '/novo?duplicar=' + row.id}>Duplicar produto</Link>
      <Button onClick={() => onAction(row.archived_at ? 'restore' : 'archive')}>
        {row.archived_at ? 'Restaurar produto' : 'Arquivar produto'}
      </Button>
    </div>
  </>
}

type MaterialRow = { item: OperationalMaterial; quantity: string; unit_code: string }
type StageRow = { item: OperationalStage; quantity: string }
type Draft = { name: string; sku: string; description: string; rule: Rule | null; materials: MaterialRow[]; stages: StageRow[] }
type WizardTableRow = {
  id: string; name: string; quantity: string; subtotal?: string; unit?: ReactNode; quantityError?: string; itemError?: string
  warning?: string; quantityDisabled?: boolean; onQuantityChange: (value: string) => void; onRemove: () => void
}

function WizardCompositionTable({ title, rows, total, unitHeading }: {
  title: string; rows: WizardTableRow[]; total: string | null | undefined; unitHeading?: string
}) {
  return <div className="op-composition-table-wrap">
    <table className={'op-composition-table ' + (unitHeading ? 'has-unit' : 'no-unit')}>
      <caption className="op-visually-hidden">{title}</caption>
      <thead><tr><th scope="col">{unitHeading ? 'Material' : 'Etapa'}</th><th scope="col">Quantidade</th>
        {unitHeading && <th scope="col">{unitHeading}</th>}<th scope="col">Subtotal</th><th scope="col"><span className="op-visually-hidden">Ação</span></th></tr></thead>
      <tbody>{rows.length ? rows.map(row => <tr key={row.id}>
        <th scope="row" data-label={unitHeading ? 'Material' : 'Etapa'}><span className="op-composition-name">{row.name}</span>
          {row.warning && <span className="op-warning op-composition-warning">{row.warning}</span>}
          {row.itemError && <span className="op-error op-composition-warning">{row.itemError}</span>}</th>
        <td data-label="Quantidade"><div className="op-table-field"><QuantityInput label={'Quantidade utilizada: ' + row.name} value={row.quantity} required
          disabled={row.quantityDisabled} onChange={row.onQuantityChange} error={row.quantityError} reserveErrorSpace={false} /></div></td>
        {unitHeading && <td data-label={unitHeading}>{row.unit}</td>}
        <td data-label="Subtotal" className="op-composition-amount">{row.subtotal != null ? <MoneyValue>{money(row.subtotal)}</MoneyValue> : '—'}</td>
        <td data-label="Ação" className="op-composition-action"><Button tone="danger" className="op-icon" aria-label={'Remover ' + row.name} onClick={row.onRemove}>
          <Trash2 size={16} aria-hidden="true" />
        </Button></td>
      </tr>) : <tr><td className="op-composition-empty" colSpan={unitHeading ? 5 : 4}>Nenhum item adicionado.</td></tr>}</tbody>
    </table>
    <p className="op-composition-total"><span>Total {unitHeading ? 'dos materiais' : 'da produção'}</span><strong>{total != null ? <MoneyValue>{money(total)}</MoneyValue> : '—'}</strong></p>
  </div>
}

type ProductPreview = {
  material_cost: string
  production_cost: string
  total_cost: string | null
  reference_price: string | null
  estimated_gain: string | null
  effective_price: string | null
  reason: string | null
  materials: { material_id: string; cost: string }[]
  production_stages: { production_stage_id: string; cost: string }[]
  pricing?: { strategy_key: string; parameters: Record<string, string>; details?: Record<string, string | null> } | null
  settlement?: { commission: string; fixed_fee: string; mandatory_percent_fee: string; mandatory_fixed_fee: string; total_fees: string; estimated_gain: string } | null
}

function newDraft(source?: ProductDetail, editing = false): Draft {
  const records = new Map(source?.material_records.map(material => [material.id, material]) ?? [])
  return {
    name: source?.name ?? '', sku: editing ? source?.sku ?? '' : '', description: source?.description ?? '',
    rule: source?.pricing_rule ?? null,
    materials: source?.materials.flatMap(row => {
      const item = records.get(row.material_id)
      return item ? [{ item, quantity: row.quantity, unit_code: row.unit_code }] : []
    }) ?? [],
    stages: source?.production_stages.map(row => ({ item: row.stage, quantity: row.quantity })) ?? [],
  }
}

function compositionErrors(draft: Draft) {
  const errors: Record<string, string> = {}
  draft.materials.forEach(({ item, quantity, unit_code }, index) => {
    if (canonicalDecimal(quantity, quantityOptions) == null) errors['materials.' + index + '.quantity'] = 'Informe uma quantidade maior que zero, com até 6 casas decimais.'
    if (!unit_code) errors['materials.' + index + '.unit_code'] = 'Selecione uma unidade de consumo.'
    if (!item.id) errors['materials.' + index + '.material_id'] = 'Selecione um material.'
  })
  draft.stages.forEach(({ quantity }, index) => {
    if (canonicalDecimal(quantity, quantityOptions) == null) errors['production_stages.' + index + '.quantity'] = 'Informe uma quantidade maior que zero, com até 6 casas decimais.'
  })
  return errors
}

function productBody(draft: Draft) {
  return {
    name: draft.name.trim(), sku: draft.sku.trim() || null, description: draft.description.trim() || null,
    pricing_rule_id: draft.rule?.id ?? null,
    materials: draft.materials.map(({ item, quantity, unit_code }) => ({
      material_id: item.id, quantity: canonicalDecimal(quantity, quantityOptions) ?? quantity, unit_code,
    })),
    production_stages: draft.stages.map(({ item, quantity }) => ({
      production_stage_id: item.id, quantity: canonicalDecimal(quantity, quantityOptions) ?? quantity,
    })),
  }
}

export function ProductEditor() {
  const { identity } = useAuth()
  const { id } = useParams()
  const location = useLocation()
  const destination = (location.state as { returnTo?: string } | null)?.returnTo
  const returnTo = destination?.startsWith(listPath) ? destination : listPath
  const [params] = useSearchParams()
  const source = id || params.get('duplicar')
  const admin = identity?.user.role === 'admin'
  const record = useQuery<ProductDetail>(source && admin ? '/operational/products/' + encodeURIComponent(source) : null)
  if (!admin) return <><h1>Acesso restrito</h1><p>Produtos podem ser cadastrados e editados por administradores da empresa.</p><Link to={listPath}>Voltar aos produtos</Link></>
  if (record.loading || record.error) return <Status loading={record.loading} loadingMessage="Carregando produtos..." error={record.error} retry={record.reload} />
  return <ProductWizard key={source || 'new'} source={record.data} editing={Boolean(id)} returnTo={returnTo} />
}

function ProductWizard({ source, editing, returnTo }: { source?: ProductDetail; editing: boolean; returnTo: string }) {
  const { api } = useAuth()
  const navigate = useNavigate()
  const { economy } = usePreferences()
  const units = useUnits()
  const [initial] = useState(() => newDraft(source, editing))
  const [draft, setDraft] = useState(initial)
  const [step, setStep] = useState(0)
  const [furthest, setFurthest] = useState(() => editing ? 4 : 0)
  const [validatedSteps, setValidatedSteps] = useState<number[]>(() => editing ? [0, 1, 2, 3, 4] : [])
  const [drawer, setDrawer] = useState<'material' | 'stage' | 'rule'>()
  const [picker, setPicker] = useState<'material' | 'stage' | 'rule'>()
  const materialPickerButtonId = useId()
  const stagePickerButtonId = useId()
  const rulePickerButtonId = useId()
  const [validation, setValidation] = useState<Record<string, string>>({})
  const [skuChecking, setSkuChecking] = useState(false)
  const [skuValid, setSkuValid] = useState(true)
  const skuDraft = useRef(initial.sku)
  const skuEdited = useRef(false)
  const skuCheckRequest = useRef(0)
  const [message, setMessage] = useState('')
  const [manualPreview, setManualPreview] = useState<string>()
  const [editingPreview, setEditingPreview] = useState(editing)
  const [mobile, setMobile] = useState(() => window.matchMedia?.('(max-width: 780px)')?.matches ?? false)
  const [detailsOpen, setDetailsOpen] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const form = useFormAction()
  const provisionalErrors = compositionErrors(draft)
  const body = productBody(draft)
  const validBody = draft.name.trim() && !Object.keys(provisionalErrors).length
  const previewBody = validBody ? JSON.stringify({ ...body, discount: '0',
    ...(editing ? { product_id: source!.id } : {}) }) : undefined
  const debouncedBody = useDebounced(previewBody)
  const activeBody = economy && !editingPreview ? manualPreview : debouncedBody
  const shouldPreview = step > 0 || editing
  const query = useQuery<ProductPreview>('/operational/products/preview', activeBody, Boolean(shouldPreview && activeBody && previewBody))
  const pending = Boolean(shouldPreview && (previewBody === undefined || activeBody !== previewBody))
  const preview = query.current && !pending ? query.data : undefined
  const displayed = query.data
  const previewStale = Boolean(displayed && shouldPreview && !preview)
  const errors = { ...form.fields, ...validation }
  const debouncedSku = useDebounced(draft.sku, 400)

  useEffect(() => {
    if (!window.matchMedia) return
    const media = window.matchMedia('(max-width: 780px)')
    const update = () => { setMobile(media.matches); if (media.matches) setDetailsOpen(false) }
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])

  function changeStep(next: number) {
    setStep(next)
    setPicker(undefined)
    setMessage('')
    requestAnimationFrame(() => heading.current?.focus())
  }
  function focusInvalidField() {
    requestAnimationFrame(() => document.querySelector<HTMLElement>('.op-product-form [aria-invalid="true"]')?.focus())
  }
  function invalidateFrom(index: number) {
    if (!editing) {
      setValidatedSteps(previous => previous.filter(validated => validated < index))
      setFurthest(previous => Math.min(previous, index))
    }
    setValidation({})
    if (editingPreview) setManualPreview(previous => previous ?? previewBody)
    setEditingPreview(false)
  }
  function issuesFor(current: number) {
    if (current === 0) return !draft.name.trim() ? { name: 'Informe o nome do produto.' } : {}
    if (current === 1 || current === 2) {
      const prefix = current === 1 ? 'materials.' : 'production_stages.'
      const issues = Object.entries(provisionalErrors).filter(([field]) => field.startsWith(prefix))
      if (!editing && current === 1) draft.materials.forEach((row, index) => {
        if (row.item.archived_at) issues.push(['materials.' + index + '.material_id', 'Remova o material desativado ou reative-o antes de salvar.'])
      })
      return Object.fromEntries(issues)
    }
    if (current === 3) {
      const issues: Record<string, string> = {}
      if (!editing && draft.rule?.archived_at) issues.pricing_rule_id = 'Selecione uma regra de preço ativa.'
      return issues
    }
    return {}
  }
  const validateSku = useCallback(async (value = draft.sku, focusInvalid = true) => {
    const sku = value.trim()
    const request = ++skuCheckRequest.current
    if (!sku) {
      setSkuChecking(false)
      setSkuValid(true)
      setValidation(previous => { const next = { ...previous }; delete next.sku; return next })
      return true
    }
    setSkuChecking(true)
    try {
      const query = new URLSearchParams({ sku, ...(editing && source ? { exclude_product_id: source.id } : {}) })
      const result = await api<{ available: boolean }>('/operational/products/sku-availability?' + query)
      if (request !== skuCheckRequest.current || sku !== skuDraft.current.trim()) return false
      if (!result.available && !source?.archived_at) {
        setSkuValid(false)
        setValidation(previous => ({ ...previous, sku: 'Este SKU já está em uso por outro produto ativo.' }))
        if (focusInvalid) requestAnimationFrame(() => document.querySelector<HTMLElement>('.op-product-form [aria-invalid="true"]')?.focus())
        return false
      }
      setSkuValid(true)
      setValidation(previous => { const next = { ...previous }; delete next.sku; return next })
      setMessage(!result.available && source?.archived_at
        ? 'Este SKU está em uso por outro produto ativo. O produto arquivado pode ser salvo, mas não poderá ser restaurado até o conflito ser resolvido.'
        : '')
      return true
    } catch {
      if (request !== skuCheckRequest.current || sku !== skuDraft.current.trim()) return false
      setSkuValid(false)
      setValidation(previous => ({ ...previous, sku: 'Não foi possível verificar este SKU. Tente novamente.' }))
      return false
    } finally { if (request === skuCheckRequest.current) setSkuChecking(false) }
  }, [draft.sku, editing, source, api])
  useEffect(() => {
    if (!skuEdited.current || debouncedSku.trim() !== skuDraft.current.trim()) return
    void validateSku(debouncedSku, false)
  }, [debouncedSku, validateSku])
  async function advance() {
    if (editing) {
      if (step === 0 && !await validateSku()) return
      changeStep(step + 1)
      return
    }
    const issues = issuesFor(step)
    setValidation(issues)
    if (Object.keys(issues).length) { focusInvalidField(); return }
    if (step === 0 && !await validateSku()) return
    const next = step + 1
    setValidatedSteps(previous => previous.includes(step) ? previous : [...previous, step])
    setFurthest(previous => Math.max(previous, next))
    changeStep(next)
  }
  async function goToCompleted(next: number) {
    if (editing) {
      changeStep(next)
      return
    }
    if (next > step) {
      for (const current of [0, 1, 2, 3, 4].slice(step, next)) {
        const issues = issuesFor(current)
        setValidation(issues)
        if (Object.keys(issues).length) { focusInvalidField(); return }
        if (current === 0 && !await validateSku()) return
        setValidatedSteps(previous => previous.includes(current) ? previous : [...previous, current])
      }
    }
    changeStep(next)
  }
  async function saveProduct() {
    for (const current of [0, 1, 2, 3]) {
      const issues = issuesFor(current)
      if (Object.keys(issues).length) { setValidation(issues); changeStep(current); focusInvalidField(); return }
    }
    if (draft.sku.trim() && !skuValid && !source?.archived_at) {
      changeStep(0)
      return
    }
    await form.run(async () => {
      try {
        await api<Product>('/operational/products' + (editing ? '/' + source!.id : ''), {
          method: editing ? 'PUT' : 'POST', body: JSON.stringify(body),
        })
        navigate(returnTo, { state: { message: editing ? 'Alterações salvas.' : 'Produto cadastrado com sucesso.' } })
      } catch (cause) {
        if (cause instanceof ApiError && cause.code === 'sku_in_use') {
          setSkuValid(false)
          setValidation(previous => ({ ...previous, sku: 'Este SKU já está em uso por outro produto ativo.' }))
          changeStep(0)
        }
        throw cause
      }
    })
  }
  function addMaterial(item: OperationalMaterial, created = false) {
    setDraft(previous => ({ ...previous, materials: [...previous.materials, { item, quantity: '1', unit_code: item.purchase_unit_code }] }))
    invalidateFrom(1); setDrawer(undefined)
    if (created) setMessage('Material salvo e adicionado ao produto.')
  }
  function addStage(item: OperationalStage, created = false) {
    setDraft(previous => ({ ...previous, stages: [...previous.stages, { item, quantity: '1' }] }))
    invalidateFrom(2); setDrawer(undefined)
    if (created) setMessage('Etapa salva e adicionada ao produto.')
  }
  function chooseRule(rule: Rule) {
    setDraft(previous => ({ ...previous, rule }))
    invalidateFrom(3); setPicker(undefined); setDrawer(undefined)
  }
  function editMaterial(index: number, changes: Partial<MaterialRow>) {
    invalidateFrom(1)
    setDraft(previous => ({ ...previous, materials: previous.materials.map((row, rowIndex) => rowIndex === index ? { ...row, ...changes } : row) }))
  }
  const materialAmount = (id: string) => preview?.materials.find(row => row.material_id === id)?.cost
  const stageAmount = (id: string) => preview?.production_stages.find(row => row.production_stage_id === id)?.cost
  const selectedStrategy = draft.rule ? strategyDescription(draft.rule) : undefined
  const previewLoss = Boolean(step >= 3 && preview?.estimated_gain?.startsWith('-'))
  const dirty = JSON.stringify(initial) !== JSON.stringify(draft)
  const hasSaveIssues = [0, 1, 2, 3].some(current => Object.keys(issuesFor(current)).length > 0)
  const canSave = Boolean(!hasSaveIssues && (!draft.sku.trim() || skuValid) && !skuChecking && !form.busy)

  return <>
    <GuardChanges dirty={!form.busy && dirty} />
    <header className="op-heading"><div><h1>{editing ? 'Editar produto' : source ? 'Duplicar produto' : 'Novo produto'}</h1>
      <p>Etapa {step + 1} de 5</p></div><Link className="op-button" to={returnTo}>Cancelar</Link>
    </header>
    <ol className="op-stepper" aria-label="Etapas do cadastro">{steps.map((name, index) => <li key={name}>
      <Button className={'op-step-button op-step-' + (index === step ? 'current' : validatedSteps.includes(index) ? 'complete' : 'pending')}
        aria-label={'Etapa ' + (index + 1) + ': ' + name + (index === step ? ', atual' : validatedSteps.includes(index) ? ', concluída' : ', pendente')}
        aria-current={index === step ? 'step' : undefined} disabled={(!editing && index > furthest) || index === step || form.busy}
        onClick={() => goToCompleted(index)}><span className="op-step-segment" aria-hidden="true" />
        <span className="op-step-label">{index + 1}. {name}</span>
      </Button>
    </li>)}</ol>
    <div className="op-wizard">
      <div className="op-panel op-stack">
        <h2 tabIndex={-1} ref={heading}>{steps[step]}</h2>
        <Status error={form.error} message={message || undefined} />
        {form.error && step === 4 && Object.keys(form.fields).length > 0 && <p role="alert">Confira a identificação, a composição e a regra antes de tentar novamente.</p>}
        <form id="product-editor-form" className="op-form op-product-form" noValidate>
          {step === 0 && <>
            <h3>Qual produto você quer cadastrar?</h3><p>Escolha um nome que facilite encontrar o produto depois.</p>
            <TextInput label="Nome do produto" value={draft.name} required maxLength={180} placeholder="Ex.: Camiseta tradicional M"
              onChange={name => { invalidateFrom(0); setDraft(previous => ({ ...previous, name })) }} error={errors.name} />
            <SkuInput label="Código ou SKU (opcional)" value={draft.sku} onChange={sku => {
              skuEdited.current = true
              skuDraft.current = sku
              skuCheckRequest.current += 1
              setSkuChecking(Boolean(sku.trim()))
              setSkuValid(!sku.trim())
              invalidateFrom(0)
              setDraft(previous => ({ ...previous, sku }))
              setMessage('')
              setValidation(previous => { const next = { ...previous }; delete next.sku; return next })
            }} help={skuChecking ? 'Verificando disponibilidade do SKU...' : 'Se você não utiliza códigos para seus produtos, deixe em branco.'}
              error={errors.sku} />
            {(editing || source?.description) && <TextArea label="Descrição (opcional)" value={draft.description}
              onChange={description => { invalidateFrom(0); setDraft(previous => ({ ...previous, description })) }} />}
          </>}
          {step === 1 && <>
            <h3>O que você utiliza neste produto?</h3><p>Inclua tudo que é consumido para preparar uma unidade para venda.</p>
            <Status loading={units.loading} loadingMessage="Carregando unidades..." error={units.error} retry={units.reload} />
            <div className="op-picker-heading">
              <Button id={materialPickerButtonId} className="op-picker-toggle" aria-expanded={picker === 'material'} aria-controls="material-picker"
                onClick={() => setPicker(previous => previous === 'material' ? undefined : 'material')}>
                Buscar e adicionar material <ChevronDown size={16} aria-hidden="true" />
              </Button>
              <Button onClick={() => setDrawer('material')} disabled={!units.data?.length}>Cadastrar material</Button>
            </div>
            <WizardCompositionTable title="Materiais utilizados" unitHeading="Unidade" total={displayed?.material_cost} rows={draft.materials.map((row, index) => ({
              id: row.item.id, name: row.item.name, quantity: row.quantity, subtotal: materialAmount(row.item.id),
              quantityError: errors['materials.' + index + '.quantity'], itemError: errors['materials.' + index + '.material_id'],
              warning: row.item.archived_at ? 'Este material est\u00e1 desativado.' : undefined,
              quantityDisabled: Boolean(editing && row.item.archived_at),
              unit: editing && row.item.archived_at ? <span aria-label={'Unidade de consumo: ' + row.unit_code}>{row.unit_code}</span>
                : <UnitField label={'Unidade de consumo: ' + row.item.name} units={units.data ?? []} value={row.unit_code} baseCode={row.item.purchase_unit_code}
                  showSingleAsText onChange={unit_code => editMaterial(index, { unit_code, quantity: '' })} error={errors['materials.' + index + '.unit_code']} />,
              onQuantityChange: quantity => editMaterial(index, { quantity }),
              onRemove: () => { invalidateFrom(1); setDraft(previous => ({ ...previous, materials: previous.materials.filter(entry => entry.item.id !== row.item.id) })) },
            }))} />
            <p className="op-muted">Você pode usar uma unidade diferente da compra. O custo será convertido automaticamente.</p>
            <p className="op-muted">Inclua como material a embalagem que vai com o produto.</p>

          </>}
          {step === 2 && <>
            <h3>Existe algum custo de produção?</h3><p>Inclua trabalhos pagos para preparar o produto, como estamparia, corte ou costura.</p>
            <div className="op-picker-heading">
              <Button id={stagePickerButtonId} className="op-picker-toggle" aria-expanded={picker === 'stage'} aria-controls="stage-picker"
                onClick={() => setPicker(previous => previous === 'stage' ? undefined : 'stage')}>
                Buscar e adicionar etapa <ChevronDown size={16} aria-hidden="true" />
              </Button>
              <Button onClick={() => setDrawer('stage')}>Cadastrar etapa de produção</Button>
            </div>
            <WizardCompositionTable title={'Custos de produ\u00e7\u00e3o'} total={displayed?.production_cost} rows={draft.stages.map((row, index) => ({
              id: row.item.id, name: row.item.name, quantity: row.quantity, subtotal: stageAmount(row.item.id),
              itemError: errors['production_stages.' + index + '.production_stage_id'], quantityError: errors['production_stages.' + index + '.quantity'],
              onQuantityChange: quantity => { invalidateFrom(2); setDraft(previous => ({ ...previous, stages: previous.stages.map((entry, rowIndex) => rowIndex === index ? { ...entry, quantity } : entry) })) },
              onRemove: () => { invalidateFrom(2); setDraft(previous => ({ ...previous, stages: previous.stages.filter(entry => entry.item.id !== row.item.id) })) },
            }))} />

            {!draft.stages.length && <Button onClick={advance}>Não tenho custos de produção</Button>}
          </>}
          {step === 3 && <>
            <h3>Quanto você quer ganhar?</h3><p>Defina o ganho desejado considerando os custos e as taxas informados.</p>
            {draft.rule ? <section className="op-composition-row">
              <div className="op-list-heading"><h3>{draft.rule.name}</h3><Button onClick={() => { invalidateFrom(3); setDraft(previous => ({ ...previous, rule: null })) }}>Remover regra</Button></div>
              {draft.rule.archived_at && <p className="op-warning">Esta regra foi desativada.</p>}
              <p>{selectedStrategy ?? 'Selecione uma regra para calcular o preço de referência.'}</p>
              {draft.rule && <dl className="op-metrics">{configurationRows(draft.rule).map(({ label, value, kind }) =>
                <div key={label}><dt>{strategyFieldLabel(draft.rule!.strategy_key, label, label)}</dt><dd>{kind === 'money' ? <MoneyValue>{money(value)}</MoneyValue>
                  : kind === 'number' ? decimal(value) + '×'
                    : kind === 'percentage' ? decimal(value) + '%' : value}</dd></div>)}</dl>}
            </section> : <p className="op-notice">Selecione uma regra de preço para calcular o preço de referência.</p>}
            {errors.pricing_rule_id && <p className="op-error">{errors.pricing_rule_id}</p>}
            <div className="op-actions"><Button id={rulePickerButtonId} aria-expanded={picker === 'rule'} aria-controls="rule-picker" onClick={() => setPicker('rule')}>Selecionar regra de preço</Button>
              <Button onClick={() => setDrawer('rule')}>Cadastrar regra</Button></div>
          </>}
          {step === 4 && <>
            <dl className="op-metrics"><div><dt>Nome do produto</dt><dd>{draft.name || 'Não informado'}</dd></div>
              <div><dt>Código ou SKU</dt><dd>{draft.sku || 'Não informado'}</dd></div>
              <div><dt>Regra de preço</dt><dd>{draft.rule?.name ?? 'Sem regra'}</dd></div></dl>
            <h3>Materiais utilizados</h3>
            {draft.materials.length ? <ul className="op-review-list">{draft.materials.map(row => <li key={row.item.id}>
              <strong>{row.item.name}</strong><span className="op-review-detail"><span>{decimal(row.quantity)} {row.unit_code}</span>
                <strong className="op-money-value"><MoneyValue>{money(materialAmount(row.item.id))}</MoneyValue></strong></span>
            </li>)}</ul> : <p>Nenhum material.</p>}
            <h3>Custos de produção</h3>
            {draft.stages.length ? <ul className="op-review-list">{draft.stages.map(row => <li key={row.item.id}>
              <strong>{row.item.name}</strong><span className="op-review-detail"><span>{decimal(row.quantity)}</span>
                <strong className="op-money-value"><MoneyValue>{money(stageAmount(row.item.id))}</MoneyValue></strong></span>
            </li>)}</ul> : <p>Nenhuma etapa de produção.</p>}
            <dl className="op-metrics op-review-totals">
              <div><dt>Subtotal de materiais</dt><dd>{displayed ? <MoneyValue>{money(displayed.material_cost)}</MoneyValue> : '—'}</dd></div>
              <div><dt>Subtotal de produção</dt><dd>{displayed ? <MoneyValue>{money(displayed.production_cost)}</MoneyValue> : '—'}</dd></div>
              <div><dt>Custo total do produto</dt><dd>{displayed?.total_cost != null ? <MoneyValue>{money(displayed.total_cost)}</MoneyValue> : '—'}</dd></div>
            </dl>
          </>}
        </form>
        {picker === 'material' && <Picker<OperationalMaterial> path="/operational/materials" label="Materiais disponíveis"
          pickerId="material-picker" presentation="popover" anchorId={materialPickerButtonId} keepOpenOnSelect
          selected={draft.materials.map(row => row.item.id)} onPick={row => addMaterial(row)} onCancel={() => setPicker(undefined)} onComplete={() => setPicker(undefined)}
          describe={row => row.purchase_unit_code} />}
        {picker === 'stage' && <Picker<OperationalStage> path="/operational/production-stages" label={'Etapas de produ\u00e7\u00e3o dispon\u00edveis'}
          pickerId="stage-picker" presentation="popover" anchorId={stagePickerButtonId} keepOpenOnSelect
          selected={draft.stages.map(row => row.item.id)} onPick={row => addStage(row)} onCancel={() => setPicker(undefined)} onComplete={() => setPicker(undefined)}
          describe={row => <MoneyValue>{money(row.cost_per_unit)}</MoneyValue>} />}
        {picker === 'rule' && <Picker<Rule> path="/pricing-rules" label={'Escolher regra de pre\u00e7o'}
          pickerId="rule-picker" presentation="popover" anchorId={rulePickerButtonId} onPick={chooseRule} onCancel={() => setPicker(undefined)}
          describe={row => row.is_default ? 'Regra padr\u00e3o' : strategyName(row.strategy_key)} />}
        {step < 4 && <div className="op-actions op-actions-end">
          <Button type="button" tone="primary" disabled={form.busy} onClick={() => void advance()}>Continuar</Button>
        </div>}
      </div>
      <aside className="op-panel op-stack op-wizard-summary" aria-label="Resumo do preço" aria-busy={Boolean(query.loading || previewStale)}>
        <h2>Resumo do preço</h2>
        {mobile && <dl className="op-metrics op-summary-key-values">
          <div><dt>Custo para produzir</dt><dd>{displayed?.total_cost != null ? <MoneyValue>{money(displayed.total_cost)}</MoneyValue> : '—'}</dd></div>
          <div><dt>Quanto sobra</dt><dd className={financialResultClass(displayed?.estimated_gain)}>{displayed?.estimated_gain != null ? <MoneyValue>{money(displayed.estimated_gain)}</MoneyValue> : '—'}</dd></div>
        </dl>}
        <details className="op-price-details" open={!mobile || detailsOpen} onToggle={event => {
          const open = event.currentTarget.open
          setDetailsOpen(open)
          if (!mobile && !open) event.currentTarget.open = true
        }}>
          <summary><span>{detailsOpen ? 'Ocultar detalhamento' : 'Ver detalhamento'}</span><ChevronDown aria-hidden="true" className={detailsOpen ? 'is-open' : undefined} /></summary>
          <section><h3>Custo para produzir</h3><dl className="op-metrics">
            <div><dt>Materiais</dt><dd>{displayed ? <MoneyValue>{money(displayed.material_cost)}</MoneyValue> : '—'}</dd></div>
            <div><dt>Produção</dt><dd>{displayed ? <MoneyValue>{money(displayed.production_cost)}</MoneyValue> : '—'}</dd></div>
            {!mobile && <div className="is-total"><dt>Total</dt><dd>{displayed?.total_cost != null ? <MoneyValue>{money(displayed.total_cost)}</MoneyValue> : '—'}</dd></div>}
          </dl></section>
          <section><h3>Como o preço é calculado</h3>{draft.rule ? <><p>{strategyName(draft.rule.strategy_key)}</p>
            <dl className="op-metrics">{configurationRows(draft.rule).filter(({ label, value }) => !(label === 'Arredondamento comercial' && value === 'Sem ajuste comercial')).map(({ label, value, kind }) => <div key={label}><dt>{summaryRuleLabel(draft.rule!.strategy_key, label)}</dt><dd>{kind === 'money' ? <MoneyValue>{money(value)}</MoneyValue> : kind === 'number' ? decimal(value) + '×' : kind === 'percentage' ? decimal(value) + '%' : label === 'Arredondamento comercial' && value === 'Terminar em ,90' ? 'Final ,90' : label === 'Arredondamento comercial' && value === 'Terminar em ,99' ? 'Final ,99' : label === 'Origem das taxas' && value === 'Perfil comercial da empresa' ? 'Perfil comercial' : value}</dd></div>)}</dl>
          </> : <p className="op-muted">Nenhuma regra selecionada.</p>}</section>
          {(displayed?.settlement && !isZeroAmount(displayed.settlement.total_fees) || displayed && !displayed.settlement || !displayed) && <section className="op-fee-section"><h3>Taxas da venda</h3>{displayed?.settlement ? <dl className="op-metrics">
            {!isZeroAmount(displayed.settlement.commission) && <div><dt>Comissão</dt><dd><MoneyValue>{money(displayed.settlement.commission)}</MoneyValue></dd></div>}
            {!isZeroAmount(displayed.settlement.fixed_fee) && <div><dt>Tarifa fixa</dt><dd><MoneyValue>{money(displayed.settlement.fixed_fee)}</MoneyValue></dd></div>}
            {!isZeroAmount(displayed.settlement.mandatory_percent_fee) && <div><dt>Taxa obrigatória</dt><dd><MoneyValue>{money(displayed.settlement.mandatory_percent_fee)}</MoneyValue></dd></div>}
            {!isZeroAmount(displayed.settlement.mandatory_fixed_fee) && <div><dt>Tarifa obrigatória</dt><dd><MoneyValue>{money(displayed.settlement.mandatory_fixed_fee)}</MoneyValue></dd></div>}
            {!isZeroAmount(displayed.settlement.total_fees) && <div className="is-total"><dt>Total</dt><dd><MoneyValue>{money(displayed.settlement.total_fees)}</MoneyValue></dd></div>}
          </dl> : displayed ? <p className="op-muted">Taxas indisponíveis sem perfil comercial.</p> : <dl className="op-metrics op-fee-placeholder" aria-hidden="true">{['Comissão', 'Tarifa fixa', 'Taxa obrigatória', 'Tarifa obrigatória', 'Total de taxas'].map(label => <div key={label}><dt>{label}</dt><dd>—</dd></div>)}</dl>}</section>}
        </details>
        <div className="op-summary-result"><span>Preço sugerido</span><strong className="op-total">{displayed?.reference_price != null ? <MoneyValue>{money(displayed.reference_price)}</MoneyValue> : '—'}</strong></div>
        {!mobile && <dl className="op-metrics op-summary-gain"><div className="is-total"><dt>Quanto sobra</dt><dd className={financialResultClass(displayed?.estimated_gain)}>{displayed?.estimated_gain != null ? <MoneyValue>{money(displayed.estimated_gain)}</MoneyValue> : '—'}</dd></div></dl>}
        <p className="op-error op-wizard-loss" aria-live="polite" aria-hidden={!previewLoss}>
          {previewLoss ? 'Com esse preço, você terá prejuízo por unidade vendida, considerando os custos e taxas informados.' : '\u00a0'}
        </p>
        <div className="op-wizard-status-slot">
          <Status loading={Boolean(query.loading && !previewStale)} loadingMessage="Calculando..." error={query.error} retry={query.reload}
            stale={previewStale} staleMessage={pending && economy && manualPreview !== activeBody
              ? 'Você alterou alguns valores. Calcule novamente para atualizar o resultado.'
              : 'O resultado anterior não corresponde aos valores atuais.'} />
        </div>
        {economy && step > 0 && previewBody && <Button onClick={() => setManualPreview(previewBody)}>Calcular</Button>}
        {step >= 3 && preview?.reason && <p className="op-notice" role="status">{preview.reason === 'Perfil de taxas do TikTok Shop não configurado.'
          ? 'Configure as taxas da sua loja para calcular o preço deste produto.' : preview.reason}</p>}
        <Button className="op-wizard-save" tone="primary" type="button" disabled={!canSave || (!editing && step < 4)}
          onClick={() => void saveProduct()}>{form.busy ? 'Salvando...' : editing ? 'Salvar alterações' : 'Salvar produto'}</Button>
      </aside>
    </div>
    {drawer === 'material' && units.data && <MaterialDrawer units={units.data} adding onSaved={row => addMaterial(row, true)} onClose={() => setDrawer(undefined)} />}
    {drawer === 'stage' && <StageDrawer adding onSaved={row => addStage(row, true)} onClose={() => setDrawer(undefined)} />}
    {drawer === 'rule' && <RuleDrawer adding onSaved={chooseRule} onClose={() => setDrawer(undefined)} />}
  </>
}
