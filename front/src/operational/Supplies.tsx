import { useState, type FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { Archive, Pencil, Plus } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { MoneyValue } from '../components/MoneyValue'
import { useFormAction } from '../api/hooks'
import type { Unit } from '../pages/catalog/types'
import { UnitField, useList, useUnits, type OperationalMaterial, type OperationalStage } from './catalog'
import { usePreferences } from './preferences'
import { Button, CurrencyInput, Dialog, Drawer, LayerCancel, Pager, QuantityInput, SearchInput, Status, TextArea, TextInput, canonicalDecimal, decimal, money, useDebounced, useQuery } from './ui'
import { DependencyDrawer, ImpactConfirm, type ImpactSnapshot } from './ImpactConfirm'
import { QueryTabs } from './ui'

const quantityOptions = { scale: 6, max: '9223372036854.775807', allowZero: false }
const moneyOptions = { scale: 2, max: '92233720368547758.07' }
type DrawerProps<T> = { item?: T; adding?: boolean; onClose: () => void; onSaved: (value: T) => void }

export function MaterialDrawer({ item, adding, onClose, onSaved, units }: DrawerProps<OperationalMaterial> & { units: Unit[] }) {
  const { api } = useAuth()
  const { economy } = usePreferences()
  const [initial] = useState({
    name: item?.name ?? '', purchase_cost: item?.purchase_cost ?? '', purchase_quantity: item?.purchase_quantity ?? '',
    purchase_unit_code: item?.purchase_unit_code ?? '',
  })
  const [draft, setDraft] = useState(initial)
  const [confirm, setConfirm] = useState(false)
  const [impact, setImpact] = useState<ImpactSnapshot>()
  const [impactError, setImpactError] = useState('')
  const [impactLoading, setImpactLoading] = useState(false)
  const [manualPreview, setManualPreview] = useState<string>()
  const [invalidName, setInvalidName] = useState(false)
  const form = useFormAction()
  const validCost = canonicalDecimal(draft.purchase_cost, moneyOptions)
  const validQuantity = canonicalDecimal(draft.purchase_quantity, quantityOptions)
  const previewBody = validCost != null && validQuantity != null && draft.purchase_unit_code
    ? JSON.stringify({ purchase_cost: validCost, purchase_quantity: validQuantity, purchase_unit_code: draft.purchase_unit_code }) : undefined
  const debouncedBody = useDebounced(previewBody)
  const activeBody = economy || confirm ? manualPreview : debouncedBody
  const quote = useQuery<{ unit_cost: string }>('/operational/materials/preview', activeBody, Boolean(activeBody && previewBody))
  const stale = activeBody !== previewBody
  const costChange = item && (validCost == null || !sameDecimal(item.purchase_cost, validCost)
    || validQuantity == null || !sameDecimal(item.purchase_quantity, validQuantity)
    || item.purchase_unit_code !== draft.purchase_unit_code)
  async function save(revision?: string) {
    if (!draft.name.trim() || !previewBody) return
    return form.run(async () => {
      const path = '/materials' + (item ? '/' + item.id : '')
      onSaved(await api<OperationalMaterial>(path, { method: item ? 'PATCH' : 'POST',
        body: JSON.stringify({ name: draft.name.trim(), ...JSON.parse(previewBody), ...(revision ? { expected_impact_revision: revision } : {}) }) }))
    }, { conflict: 'O material foi alterado ou desativado. Confira os dados antes de tentar novamente.' })
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    setInvalidName(!draft.name.trim())
    if (!draft.name.trim() || !previewBody) return
    if (costChange) {
      setImpactLoading(true)
      try {
        const snapshot = await api<ImpactSnapshot>(`/dependencies/impact/material/${item.id}`)
        setManualPreview(previewBody)
        if (snapshot.total > 0) { setImpact(snapshot); setConfirm(true) }
        else await save(snapshot.revision)
      } catch { setImpactError('Não foi possível consultar os produtos afetados. Tente novamente.') }
      finally { setImpactLoading(false) }
    } else await save()
  }
  const dirty = JSON.stringify(initial) !== JSON.stringify(draft)
  if (confirm && impact) return <Dialog title="Confirmar alteração do material" onClose={onClose} busy={form.busy} dirty={dirty}>
    <ImpactConfirm snapshot={impact} subject="A alteração do custo do material" busy={form.busy}
      onCancel={() => { setConfirm(false); setImpact(undefined) }}
      onConfirm={() => { void save(impact.revision).then(saved => { if (saved) { setConfirm(false); setImpact(undefined) } }) }} />
  </Dialog>
  return <Drawer title={item ? 'Editar material' : 'Novo material'} onClose={onClose} busy={form.busy} dirty={dirty}>
    <form className="op-form" noValidate onSubmit={submit}>
      <fieldset disabled={form.busy || impactLoading}>
      {adding && <p>O material ficará disponível para outros produtos também.</p>}
      <TextInput label="Nome do material" required maxLength={180} value={draft.name}
        onChange={name => { setInvalidName(false); setDraft({ ...draft, name }) }}
        error={invalidName ? 'Informe o nome do material.' : form.fields.name} />
      <h3>Como você compra esse material?</h3>
      <CurrencyInput label="Valor pago" required value={draft.purchase_cost}
        onChange={purchase_cost => setDraft({ ...draft, purchase_cost })} error={form.fields.purchase_cost} />
      <QuantityInput label="Quantidade inclusa nesse valor" required value={draft.purchase_quantity}
        onChange={purchase_quantity => setDraft({ ...draft, purchase_quantity })} error={form.fields.purchase_quantity}
        help="Informe a quantidade que você recebe pelo valor indicado, mesmo que compre em pacotes." />
      <UnitField label="Unidade de medida" units={units} value={draft.purchase_unit_code}
        baseCode={item?.purchase_unit_code} onChange={purchase_unit_code => setDraft({ ...draft, purchase_unit_code,
          purchase_quantity: draft.purchase_unit_code ? '' : draft.purchase_quantity })}
        error={form.fields.purchase_unit_code} />
      <p className="op-purchase-summary" role="status" aria-live="polite">
        {validCost != null && validQuantity != null && draft.purchase_unit_code
          ? <span>Você paga <strong className="op-money-value"><MoneyValue>{money(validCost)}</MoneyValue></strong> por {decimal(validQuantity)} {draft.purchase_unit_code}.</span>
          : <span className="op-muted">Informe valor, quantidade e unidade para visualizar a relação.</span>}
      </p>
      <div className="op-notice" aria-busy={Boolean(quote.loading || quote.stale || stale)}><strong>Custo por unidade</strong>
        <span>{unitMoney(quote.data?.unit_cost ?? (!costChange ? item?.unit_cost : undefined))}</span>
        {economy && stale && previewBody && <Button onClick={() => setManualPreview(previewBody)}>Calcular</Button>}
        <div className="op-price-status-slot">
          <Status loading={Boolean(quote.loading && !quote.stale)} error={quote.error} retry={quote.reload}
            stale={Boolean(quote.stale || (quote.data && stale))} staleMessage="O custo exibido não corresponde aos valores atuais."
            message={quote.loading ? 'Atualizando custo...' : undefined} />
        </div>
      </div>
      <Status error={form.error} />
      <Status error={impactError} />
      <Status loading={impactLoading} loadingMessage="Consultando produtos afetados..." />
      <div className="op-actions op-actions-end"><LayerCancel disabled={form.busy} />
        <Button tone="primary" type="submit" disabled={form.busy || impactLoading || !units.length}>
          {form.busy ? 'Salvando...' : adding ? 'Salvar e adicionar' : item ? 'Salvar alterações' : 'Salvar material'}
        </Button>
      </div>
      </fieldset>
    </form>
  </Drawer>
}

export function StageDrawer({ item, adding, onClose, onSaved }: DrawerProps<OperationalStage>) {
  const { api } = useAuth()
  const [initial] = useState({ name: item?.name ?? '', cost_per_unit: item?.cost_per_unit ?? '', description: item?.description ?? '' })
  const [draft, setDraft] = useState(initial)
  const [confirm, setConfirm] = useState(false)
  const [impact, setImpact] = useState<ImpactSnapshot>()
  const [impactError, setImpactError] = useState('')
  const [impactLoading, setImpactLoading] = useState(false)
  const [invalidName, setInvalidName] = useState(false)
  const form = useFormAction()
  const cost = canonicalDecimal(draft.cost_per_unit, moneyOptions)
  async function save(revision?: string) {
    if (!draft.name.trim() || cost == null) return
    return form.run(async () => {
      onSaved(await api<OperationalStage>('/production-stages' + (item ? '/' + item.id : ''), { method: item ? 'PATCH' : 'POST',
        body: JSON.stringify({ name: draft.name.trim(), cost_per_unit: cost, description: draft.description.trim() || null,
          ...(revision ? { expected_impact_revision: revision } : {}) }) }))
    }, { conflict: 'Já existe uma etapa com esse nome.' })
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    setInvalidName(!draft.name.trim())
    if (!draft.name.trim() || cost == null) return
    if (item && !sameDecimal(item.cost_per_unit, cost)) {
      setImpactLoading(true)
      try {
        const snapshot = await api<ImpactSnapshot>(`/dependencies/impact/production_stage/${item.id}`)
        if (snapshot.total > 0) { setImpact(snapshot); setConfirm(true) }
        else await save(snapshot.revision)
      } catch { setImpactError('Não foi possível consultar os produtos afetados. Tente novamente.') }
      finally { setImpactLoading(false) }
    } else await save()
  }
  const dirty = JSON.stringify(initial) !== JSON.stringify(draft)
  if (confirm && impact) return <Dialog title="Confirmar alteração da etapa" onClose={onClose} busy={form.busy} dirty={dirty}>
    <ImpactConfirm snapshot={impact} subject="A alteração do custo da etapa" busy={form.busy}
      onCancel={() => { setConfirm(false); setImpact(undefined) }}
      onConfirm={() => { void save(impact.revision).then(saved => { if (saved) { setConfirm(false); setImpact(undefined) } }) }} />
  </Dialog>
  return <Drawer title={item ? 'Editar etapa de produção' : 'Nova etapa de produção'} onClose={onClose} busy={form.busy}
    dirty={dirty}>
    <form className="op-form" noValidate onSubmit={submit}>
      <fieldset disabled={form.busy || impactLoading}>
      {adding && <p>A etapa ficará disponível para outros produtos também.</p>}
      <TextInput label="Nome da etapa" value={draft.name} required maxLength={180} onChange={name => {
        setInvalidName(false)
        setDraft({ ...draft, name })
      }} error={invalidName ? 'Informe o nome da etapa.' : form.fields.name} />
      <CurrencyInput label="Custo por unidade (R$)" required value={draft.cost_per_unit}
        onChange={cost_per_unit => setDraft({ ...draft, cost_per_unit })} error={form.fields.cost_per_unit} />
      <TextArea label="Descrição (opcional)" value={draft.description}
        onChange={description => setDraft({ ...draft, description })} error={form.fields.description} />
      <Status error={form.error} />
      <Status error={impactError} />
      <Status loading={impactLoading} loadingMessage="Consultando produtos afetados..." />
      <div className="op-actions op-actions-end"><LayerCancel disabled={form.busy} />
        <Button tone="primary" type="submit" disabled={form.busy || impactLoading}>
          {form.busy ? 'Salvando...' : adding ? 'Salvar e adicionar' : item ? 'Salvar alterações' : 'Salvar etapa'}
        </Button>
      </div>
      </fieldset>
    </form>
  </Drawer>
}

function sameDecimal(a: string, b: string) {
  const trim = (value: string) => value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
  return trim(a) === trim(b)
}

function unitMoney(value: string | undefined) {
  if (value == null) return money(null)
  const amount = decimal(value)
  if (/^0,00\d*[1-9]\d*$/.test(amount)) return 'R$\u00a0' + amount
  return money(value)
}

export function Supplies() {
  const [params] = useSearchParams()
  const tab = params.get('tab') === 'production' ? 'production' : 'material'
  return <>
    <header className="op-heading"><div><h1>Insumos</h1><p>Acompanhe e atualize os custos dos materiais e da produção.</p></div></header>
    <QueryTabs
      label="Tipo de insumo"
      param="tab"
      defaultValue="material"
      tabs={[
        { value: 'material', label: 'Materiais' },
        { value: 'production', label: 'Produção' },
      ]}
    />
    {tab === 'material' ? <Materials /> : <Stages />}
  </>
}

function Materials() {
  const { identity, api } = useAuth()
  const location = useLocation()
  const [params, setParams] = useSearchParams()
  const admin = identity?.user.role === 'admin'
  const archived = params.get('archived') === 'true'
  const list = useList<OperationalMaterial>('/operational/materials?archived=' + archived, params.get('search') || '', Math.max(1, Number(params.get('page')) || 1))
  const units = useUnits()
  const [drawer, setDrawer] = useState<OperationalMaterial | 'new' | null>(null)
  const [action, setAction] = useState<{ item: OperationalMaterial; archive: boolean; impact?: ImpactSnapshot; loading?: boolean; error?: string }>()
  const [message, setMessage] = useState('')
  const form = useFormAction()
  async function requestArchive(item: OperationalMaterial, archive: boolean) {
    setAction({ item, archive, loading: archive })
    if (!archive) return
    try {
      const impact = await api<ImpactSnapshot>(`/dependencies/impact/material/${item.id}`)
      setAction({ item, archive, impact })
    } catch {
      setAction({ item, archive, loading: false, error: 'Não foi possível consultar os produtos afetados. Tente novamente.' })
    }
  }
  function showList(value: boolean) { const next = new URLSearchParams(params); next.set('archived', String(value)); next.delete('page'); setParams(next) }
  function searchList(event: FormEvent) {
    list.onSubmit(event)
    const next = new URLSearchParams(params); if (list.input.trim()) next.set('search', list.input.trim()); else next.delete('search'); next.delete('page'); setParams(next)
  }
  return <div className="op-stack">
    <div className="op-list-heading"><h2>Materiais</h2>{admin && <Button tone="primary" onClick={() => setDrawer('new')}><Plus size={16} />Cadastrar material</Button>}</div>
    <form className="op-search" onSubmit={searchList}><SearchInput label="Buscar materiais" value={list.input} onChange={list.setInput} /><Button type="submit">Buscar</Button></form>
    <QueryTabs
      label="Visualização dos materiais"
      param="archived"
      defaultValue="false"
      design="secondary"
      clearParams={['page']}
      tabs={[
        { value: 'false', label: 'Ativos' },
        { value: 'true', label: 'Arquivados' },
      ]}
    />
    <Status loading={Boolean(list.loading && !list.stale)} error={list.error} retry={list.reload} stale={list.stale}
      staleMessage="A lista anterior permanece visível enquanto os materiais são atualizados." message={list.loading ? 'Carregando materiais...' : undefined} />
    {message && <Status message={message} />}
    {list.data && <>{list.data.items.length ? <div className="op-table-wrap"><table className="op-table"><thead><tr>
      <th scope="col">Material</th><th scope="col">Valor da compra</th><th scope="col">Quantidade comprada</th>
      <th scope="col">Custo por unidade</th><th scope="col">Produtos ativos</th>{admin && <th scope="col">Ações</th>}
    </tr></thead><tbody>{list.data.items.map(item => <tr key={item.id}>
      <th scope="row">{item.name}</th><td className="op-amount"><MoneyValue>{money(item.purchase_cost)}</MoneyValue></td>
      <td>{decimal(item.purchase_quantity)} {item.purchase_unit_code}</td><td className="op-amount"><MoneyValue>{unitMoney(item.unit_cost)}</MoneyValue></td>
      <td>{item.product_count ? <Link to={'/operacao/dependencias/material/' + item.id + location.search} state={{ returnTo: location.pathname + location.search }}>{item.product_count}</Link> : item.product_count ?? 'Indisponível'}</td>{admin && <td><div className="op-actions"><Button className="op-table-action" onClick={() => setDrawer(item)} aria-label={'Editar ' + item.name}><Pencil size={14} aria-hidden="true" />Editar</Button><Button className="op-table-action" tone={archived ? 'primary' : 'danger'} onClick={() => void requestArchive(item, !archived)} aria-label={(archived ? 'Restaurar ' : 'Arquivar ') + item.name}><Archive size={14} aria-hidden="true" />{archived ? 'Restaurar' : 'Arquivar'}</Button></div></td>}
    </tr>)}</tbody></table></div> : <p className="op-panel">{list.stale ? 'Atualizando a lista de materiais...'
      : list.search ? 'Nenhum material encontrado para esta busca.' : archived ? 'Nenhum material arquivado.' : 'Cadastre seu primeiro material para começar.'}</p>}
      <Pager page={list.data} onChange={page => { list.onChange(page); const next = new URLSearchParams(params); next.set('page', String(page)); setParams(next) }} /></>}
    {drawer && <><Status loading={units.loading} error={units.error} retry={units.reload} message={units.loading ? 'Carregando unidades...' : undefined} />
      {units.data && <MaterialDrawer item={drawer === 'new' ? undefined : drawer} units={units.data}
        onClose={() => setDrawer(null)} onSaved={() => { setMessage(drawer === 'new' ? 'Material cadastrado.' : 'Alterações salvas.'); setDrawer(null); list.reload() }} />}</>}
    {action && <Dialog title={action.archive ? 'Arquivar material' : 'Restaurar material'} onClose={() => setAction(undefined)} busy={form.busy || Boolean(action.loading)}>
      {action.loading ? <Status loading loadingMessage="Consultando produtos ativos relacionados..." /> : action.impact?.total ? <DependencyNotice snapshot={action.impact} subject={`Não é possível arquivar ${action.item.name}`} onArchiveItem={async () => {
        const impact = await api<ImpactSnapshot>(`/dependencies/impact/material/${action.item.id}`)
        setAction(current => current?.item.id === action.item.id ? { ...current, impact } : current)
      }} /> : <><p>Deseja {action.archive ? 'arquivar' : 'restaurar'} {action.item.name}?</p><p className="op-muted">O histórico será preservado.</p></>}
      <Status error={action.error || form.error} />
      <div className="op-actions op-actions-end"><Button disabled={form.busy || Boolean(action.loading)} onClick={() => setAction(undefined)}>Cancelar</Button>
        {(!action.loading && !action.error && !action.impact?.total) && <Button tone={action.archive ? 'danger' : 'primary'} disabled={form.busy} onClick={() => void form.run(async () => {
          await api(`/materials/${action.item.id}/${action.archive ? 'archive' : 'restore'}`, { method: 'POST' })
          setAction(undefined); setMessage(action.archive ? 'Material arquivado.' : 'Material restaurado.')
          showList(action.archive); list.reload()
        })}>{action.archive ? 'Arquivar' : 'Restaurar'}</Button>}
      </div>
    </Dialog>}
  </div>
}

function DependencyNotice({ snapshot, subject, onArchiveItem }: { snapshot: ImpactSnapshot; subject: string; onArchiveItem?: (item: { id: string; name: string }) => Promise<void> | void }) {
  const [showProducts, setShowProducts] = useState(false)
  const pathFor = (page: number, search: string) => {
    if (!snapshot.entity_type || !snapshot.entity_id) return null
    const query = new URLSearchParams({ page: String(page), page_size: '20', search })
    return `/dependencies/${snapshot.entity_type}/${snapshot.entity_id}?${query}`
  }
  return <section className="op-dependency-notice" aria-live="polite">
    <p>{subject}. {snapshot.total} {snapshot.total === 1 ? 'produto ativo está vinculado' : 'produtos ativos estão vinculados'}.</p>
    {snapshot.total > 0 && <Button className="op-impact-trigger" onClick={() => setShowProducts(true)}>Listar produtos relacionados ({snapshot.total})</Button>}
    <p className="op-muted">Edite ou arquive os produtos relacionados antes de arquivar este cadastro.</p>
    {showProducts && <DependencyDrawer title="Produtos relacionados" total={snapshot.total} pathFor={pathFor} onClose={() => setShowProducts(false)} onArchiveItem={onArchiveItem} />}
  </section>
}

function Stages() {
  const { identity, api } = useAuth()
  const location = useLocation()
  const [params, setParams] = useSearchParams()
  const admin = identity?.user.role === 'admin'
  const archived = params.get('archived') === 'true'
  const list = useList<OperationalStage>('/operational/production-stages?archived=' + archived, params.get('search') || '', Math.max(1, Number(params.get('page')) || 1))
  const [drawer, setDrawer] = useState<OperationalStage | 'new' | null>(null)
  const [action, setAction] = useState<{ item: OperationalStage; archive: boolean; impact?: ImpactSnapshot; loading?: boolean; error?: string }>()
  const [message, setMessage] = useState('')
  const form = useFormAction()
  function showList(value: boolean) { const next = new URLSearchParams(params); next.set('archived', String(value)); next.delete('page'); setParams(next) }
  function searchList(event: FormEvent) {
    list.onSubmit(event)
    const next = new URLSearchParams(params); if (list.input.trim()) next.set('search', list.input.trim()); else next.delete('search'); next.delete('page'); setParams(next)
  }
  async function requestAction(item: OperationalStage, archive: boolean) {
    setAction({ item, archive, loading: archive })
    if (!archive) return
    try { setAction({ item, archive, impact: await api<ImpactSnapshot>(`/dependencies/impact/production_stage/${item.id}`) }) }
    catch { setAction({ item, archive, error: 'Não foi possível consultar os produtos afetados.' }) }
  }
  return <div className="op-stack">
    <div className="op-list-heading"><h2>Etapas de produção</h2>{admin && <Button tone="primary" onClick={() => setDrawer('new')}><Plus size={16} />Cadastrar etapa de produção</Button>}</div>
    <form className="op-search" onSubmit={searchList}><SearchInput label="Buscar etapas" value={list.input} onChange={list.setInput} /><Button type="submit">Buscar</Button></form>
    <QueryTabs
      label="Visualização das etapas"
      param="archived"
      defaultValue="false"
      design="secondary"
      clearParams={['page']}
      tabs={[
        { value: 'false', label: 'Ativas' },
        { value: 'true', label: 'Arquivadas' },
      ]}
    />
    <Status loading={Boolean(list.loading && !list.stale)} error={list.error} retry={list.reload} stale={list.stale}
      staleMessage="A lista anterior permanece visível enquanto as etapas são atualizadas." message={list.loading ? 'Carregando etapas...' : undefined} />
    {message && <Status message={message} />}
    {list.data && <>{list.data.items.length ? <div className="op-table-wrap"><table className="op-table"><thead><tr>
      <th scope="col">Etapa</th><th scope="col">Custo por unidade</th><th scope="col">Produtos</th>{admin && <th scope="col">Ações</th>}
    </tr></thead><tbody>{list.data.items.map(item => <tr key={item.id}>
      <th scope="row">{item.name}</th><td className="op-amount"><MoneyValue>{money(item.cost_per_unit)}</MoneyValue></td>
      <td>{item.product_count ? <Link to={'/operacao/dependencias/production_stage/' + item.id + location.search} state={{ returnTo: location.pathname + location.search }}>{item.product_count}</Link> : item.product_count ?? 'Indisponível'}</td>{admin && <td><div className="op-actions">
        <Button className="op-table-action" onClick={() => setDrawer(item)} aria-label={'Editar ' + item.name}><Pencil size={14} aria-hidden="true" />Editar</Button>
        <Button className="op-table-action" tone={item.archived_at ? 'primary' : 'danger'} onClick={() => void requestAction(item, !item.archived_at)} aria-label={(item.archived_at ? 'Restaurar ' : 'Arquivar ') + item.name}>{item.archived_at ? 'Restaurar' : 'Arquivar'}</Button>
      </div></td>}
    </tr>)}</tbody></table></div> : <p className="op-panel">{list.stale ? 'Atualizando a lista de etapas...'
      : archived ? list.search ? 'Nenhuma etapa arquivada encontrada para esta busca.' : 'Nenhuma etapa de produção arquivada.'
        : list.search ? 'Nenhuma etapa encontrada para esta busca.' : 'Cadastre sua primeira etapa de produção.'}</p>}
      <Pager page={list.data} onChange={page => { list.onChange(page); const next = new URLSearchParams(params); next.set('page', String(page)); setParams(next) }} /></>}
    {drawer && <StageDrawer item={drawer === 'new' ? undefined : drawer}
      onClose={() => setDrawer(null)} onSaved={() => { setMessage(drawer === 'new' ? 'Etapa cadastrada.' : 'Alterações salvas.'); setDrawer(null); list.reload() }} />}
    {action && <Dialog title={action.archive ? 'Arquivar etapa de produção' : 'Restaurar etapa de produção'} onClose={() => setAction(undefined)} busy={form.busy || Boolean(action.loading)}>
      {action.loading ? <Status loading loadingMessage="Consultando produtos ativos relacionados..." />
        : action.error ? <Status error={action.error} />
          : action.impact?.total ? <DependencyNotice snapshot={action.impact} subject={`Não é possível arquivar ${action.item.name}`} onArchiveItem={async () => {
        const impact = await api<ImpactSnapshot>(`/dependencies/impact/production_stage/${action.item.id}`)
        setAction(current => current?.item.id === action.item.id ? { ...current, impact } : current)
      }} />
            : <><p>Deseja {action.archive ? 'arquivar' : 'restaurar'} a etapa {action.item.name}?</p><p className="op-muted">O histórico será preservado.</p></>}
      <Status error={form.error} />
      <div className="op-actions op-actions-end"><Button onClick={() => setAction(undefined)} disabled={form.busy || Boolean(action.loading)}>Cancelar</Button>
        {!action.loading && !action.error && !action.impact?.total && <Button tone={action.archive ? 'danger' : 'primary'} disabled={form.busy} onClick={() => void form.run(async () => {
          await api('/production-stages/' + action.item.id + (action.archive ? '/archive' : '/restore'), { method: 'POST' })
          setAction(undefined); setMessage(action.archive ? 'Etapa arquivada.' : 'Etapa restaurada.'); showList(action.archive); list.reload()
        })}>{action.archive ? 'Arquivar' : 'Restaurar'}</Button>}
      </div>
    </Dialog>}
  </div>
}
