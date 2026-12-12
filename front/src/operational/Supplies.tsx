import { useState, type FormEvent } from 'react'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { useFormAction } from '../api/hooks'
import type { Unit } from '../pages/catalog/types'
import { UnitField, useList, useUnits, type OperationalMaterial, type OperationalStage } from './catalog'
import { usePreferences } from './preferences'
import { Button, CurrencyInput, Dialog, Drawer, LayerCancel, Pager, QuantityInput, SearchInput, Status, TextArea, TextInput, canonicalDecimal, decimal, money, useDebounced, useQuery } from './ui'

const quantityOptions = { scale: 6, max: '9223372036854.775807', allowZero: false }
const moneyOptions = { scale: 2, max: '92233720368547758.07' }
type DrawerProps<T> = { item?: T; adding?: boolean; onClose: () => void; onSaved: (value: T) => void }

function SharedCostConfirm({ kind, count, before, after, busy, onCancel, onConfirm }: {
  kind: string; count?: number; before: string; after: string; busy: boolean; onCancel: () => void; onConfirm: () => void
}) {
  return <Dialog title={'Atualizar custo ' + kind} onClose={onCancel} busy={busy}>
    <dl className="op-metrics"><div><dt>Valor anterior</dt><dd>{before}</dd></div><div><dt>Novo valor</dt><dd>{after}</dd></div></dl>
    <p>{count == null ? 'Esta alteração pode afetar produtos vinculados.' : 'Esta alteração afeta ' + count + (count === 1 ? ' produto.' : ' produtos.')}</p>
    <p>Os preços calculados serão atualizados automaticamente no Leafa. Os anúncios nas suas lojas não serão alterados.</p>
    <div className="op-actions op-actions-end"><Button onClick={onCancel} disabled={busy}>Cancelar</Button>
      <Button tone="primary" onClick={onConfirm} disabled={busy}>{busy ? 'Salvando...' : 'Atualizar custo'}</Button></div>
  </Dialog>
}

export function MaterialDrawer({ item, adding, onClose, onSaved, units }: DrawerProps<OperationalMaterial> & { units: Unit[] }) {
  const { api } = useAuth()
  const { economy } = usePreferences()
  const [initial] = useState({
    name: item?.name ?? '', purchase_cost: item?.purchase_cost ?? '', purchase_quantity: item?.purchase_quantity ?? '',
    purchase_unit_code: item?.purchase_unit_code ?? '',
  })
  const [draft, setDraft] = useState(initial)
  const [confirm, setConfirm] = useState(false)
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
  const newCost = !stale && quote.current ? quote.data?.unit_cost : undefined
  async function save() {
    setConfirm(false)
    if (!draft.name.trim() || !previewBody) return
    await form.run(async () => {
      const path = '/materials' + (item ? '/' + item.id : '')
      onSaved(await api<OperationalMaterial>(path, { method: item ? 'PATCH' : 'POST',
        body: JSON.stringify({ name: draft.name.trim(), ...JSON.parse(previewBody) }) }))
    }, { conflict: 'O material foi alterado ou desativado. Confira os dados antes de tentar novamente.' })
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    setInvalidName(!draft.name.trim())
    if (!draft.name.trim() || !previewBody) return
    if (costChange && item.product_count !== 0) {
      setManualPreview(previewBody)
      setConfirm(true)
    } else await save()
  }
  return <Drawer title={item ? 'Editar material' : 'Novo material'} onClose={onClose} busy={form.busy}
    dirty={JSON.stringify(initial) !== JSON.stringify(draft)}>
    <form className="op-form" noValidate onSubmit={submit}>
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
          ? <>Você paga <strong className="op-money-value">{money(validCost)}</strong> por {decimal(validQuantity)} {draft.purchase_unit_code}.</>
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
      <div className="op-actions op-actions-end"><LayerCancel disabled={form.busy} />
        <Button tone="primary" type="submit" disabled={form.busy || !units.length}>
          {form.busy ? 'Salvando...' : adding ? 'Salvar e adicionar' : item ? 'Salvar alterações' : 'Salvar material'}
        </Button>
      </div>
    </form>
    {confirm && item && <SharedCostConfirm kind="do material" count={item.product_count}
      before={newCost != null && item.unit_cost != null ? unitMoney(item.unit_cost) : money(item.purchase_cost) + ' por ' + decimal(item.purchase_quantity) + ' ' + item.purchase_unit_code}
      after={newCost != null && item.unit_cost != null ? unitMoney(newCost) : money(draft.purchase_cost) + ' por ' + decimal(draft.purchase_quantity) + ' ' + draft.purchase_unit_code}
      busy={form.busy} onCancel={() => setConfirm(false)} onConfirm={() => void save()} />}
  </Drawer>
}

export function StageDrawer({ item, adding, onClose, onSaved }: DrawerProps<OperationalStage>) {
  const { api } = useAuth()
  const [initial] = useState({ name: item?.name ?? '', cost_per_unit: item?.cost_per_unit ?? '', description: item?.description ?? '' })
  const [draft, setDraft] = useState(initial)
  const [confirm, setConfirm] = useState(false)
  const [invalidName, setInvalidName] = useState(false)
  const form = useFormAction()
  const cost = canonicalDecimal(draft.cost_per_unit, moneyOptions)
  async function save() {
    setConfirm(false)
    if (!draft.name.trim() || cost == null) return
    await form.run(async () => {
      onSaved(await api<OperationalStage>('/production-stages' + (item ? '/' + item.id : ''), { method: item ? 'PATCH' : 'POST',
        body: JSON.stringify({ name: draft.name.trim(), cost_per_unit: cost, description: draft.description.trim() || null }) }))
    }, { conflict: 'Já existe uma etapa com esse nome.' })
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    setInvalidName(!draft.name.trim())
    if (!draft.name.trim() || cost == null) return
    if (item && item.product_count !== 0 && !sameDecimal(item.cost_per_unit, cost)) setConfirm(true)
    else await save()
  }
  return <Drawer title={item ? 'Editar etapa de produção' : 'Nova etapa de produção'} onClose={onClose} busy={form.busy}
    dirty={JSON.stringify(initial) !== JSON.stringify(draft)}>
    <form className="op-form" noValidate onSubmit={submit}>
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
      <div className="op-actions op-actions-end"><LayerCancel disabled={form.busy} />
        <Button tone="primary" type="submit" disabled={form.busy}>
          {form.busy ? 'Salvando...' : adding ? 'Salvar e adicionar' : item ? 'Salvar alterações' : 'Salvar etapa'}
        </Button>
      </div>
    </form>
    {confirm && item && <SharedCostConfirm kind="de produção" count={item.product_count} before={money(item.cost_per_unit)} after={money(draft.cost_per_unit)}
      onCancel={() => setConfirm(false)} onConfirm={() => void save()} busy={form.busy} />}
  </Drawer>
}

function sameDecimal(a: string, b: string) {
  const trim = (value: string) => value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
  return trim(a) === trim(b)
}

function unitMoney(value: string | undefined) {
  if (value == null) return money(null)
  const amount = decimal(value)
  if (/^0,00\d*[1-9]\d*$/.test(amount)) return 'R$ ' + amount
  return money(value)
}

export function Supplies() {
  const [tab, setTab] = useState<'material' | 'production'>('material')
  return <>
    <header className="op-heading"><div><h1>Insumos</h1><p>Acompanhe e atualize os custos dos materiais e da produção.</p></div></header>
    <div className="op-tabs" aria-label="Tipo de insumo">
      <button type="button" aria-pressed={tab === 'material'} onClick={() => setTab('material')}>Materiais</button>
      <button type="button" aria-pressed={tab === 'production'} onClick={() => setTab('production')}>Produção</button>
    </div>
    {tab === 'material' ? <Materials /> : <Stages />}
  </>
}

function Materials() {
  const { identity } = useAuth()
  const admin = identity?.user.role === 'admin'
  const list = useList<OperationalMaterial>('/operational/materials')
  const units = useUnits()
  const [drawer, setDrawer] = useState<OperationalMaterial | 'new' | null>(null)
  const [message, setMessage] = useState('')
  return <div className="op-stack">
    <div className="op-list-heading"><h2>Materiais</h2>{admin && <Button tone="primary" onClick={() => setDrawer('new')}><Plus size={16} />Cadastrar material</Button>}</div>
    <form className="op-search" onSubmit={list.onSubmit}><SearchInput label="Buscar materiais" value={list.input} onChange={list.setInput} /><Button type="submit">Buscar</Button></form>
    <Status loading={Boolean(list.loading && !list.stale)} error={list.error} retry={list.reload} stale={list.stale}
      staleMessage="A lista anterior permanece visível enquanto os materiais são atualizados." message={list.loading ? 'Carregando materiais...' : undefined} />
    {message && <Status message={message} />}
    {list.data && <>{list.data.items.length ? <div className="op-table-wrap"><table className="op-table"><thead><tr>
      <th scope="col">Material</th><th scope="col">Valor da compra</th><th scope="col">Quantidade comprada</th>
      <th scope="col">Custo por unidade</th><th scope="col">Produtos</th>{admin && <th scope="col">Ação</th>}
    </tr></thead><tbody>{list.data.items.map(item => <tr key={item.id}>
      <th scope="row">{item.name}</th><td className="op-amount">{money(item.purchase_cost)}</td>
      <td>{decimal(item.purchase_quantity)} {item.purchase_unit_code}</td><td className="op-amount">{unitMoney(item.unit_cost)}</td>
      <td>{item.product_count ?? 'Indisponível'}</td>{admin && <td><Button className="op-table-action" onClick={() => setDrawer(item)} aria-label={'Editar ' + item.name}><Pencil size={14} aria-hidden="true" />Editar</Button></td>}
    </tr>)}</tbody></table></div> : <p className="op-panel">{list.stale ? 'Atualizando a lista de materiais...'
      : list.search ? 'Não encontramos materiais com esse nome.' : 'Cadastre seu primeiro material para começar.'}</p>}
      <Pager page={list.data} onChange={list.onChange} /></>}
    {drawer && <><Status loading={units.loading} error={units.error} retry={units.reload} message={units.loading ? 'Carregando unidades...' : undefined} />
      {units.data && <MaterialDrawer item={drawer === 'new' ? undefined : drawer} units={units.data}
        onClose={() => setDrawer(null)} onSaved={() => { setMessage(drawer === 'new' ? 'Material cadastrado.' : 'Alterações salvas.'); setDrawer(null); list.reload() }} />}</>}
  </div>
}

function Stages() {
  const { identity, api } = useAuth()
  const admin = identity?.user.role === 'admin'
  const list = useList<OperationalStage>('/operational/production-stages')
  const [drawer, setDrawer] = useState<OperationalStage | 'new' | null>(null)
  const [remove, setRemove] = useState<OperationalStage | null>(null)
  const [message, setMessage] = useState('')
  const form = useFormAction()
  return <div className="op-stack">
    <div className="op-list-heading"><h2>Etapas de produção</h2>{admin && <Button tone="primary" onClick={() => setDrawer('new')}><Plus size={16} />Cadastrar etapa de produção</Button>}</div>
    <form className="op-search" onSubmit={list.onSubmit}><SearchInput label="Buscar etapas" value={list.input} onChange={list.setInput} /><Button type="submit">Buscar</Button></form>
    <Status loading={Boolean(list.loading && !list.stale)} error={list.error} retry={list.reload} stale={list.stale}
      staleMessage="A lista anterior permanece visível enquanto as etapas são atualizadas." message={list.loading ? 'Carregando etapas...' : undefined} />
    {message && <Status message={message} />}
    {list.data && <>{list.data.items.length ? <div className="op-table-wrap"><table className="op-table"><thead><tr>
      <th scope="col">Etapa</th><th scope="col">Custo por unidade</th><th scope="col">Produtos</th>{admin && <th scope="col">Ações</th>}
    </tr></thead><tbody>{list.data.items.map(item => <tr key={item.id}>
      <th scope="row">{item.name}</th><td className="op-amount">{money(item.cost_per_unit)}</td>
      <td>{item.product_count ?? 'Indisponível'}</td>{admin && <td><div className="op-actions">
        <Button className="op-table-action" onClick={() => setDrawer(item)} aria-label={'Editar ' + item.name}><Pencil size={14} aria-hidden="true" />Editar</Button>
        <Button className="op-table-action" tone="danger" onClick={() => setRemove(item)} aria-label={'Excluir ' + item.name}><Trash2 size={14} aria-hidden="true" />Excluir</Button>
      </div></td>}
    </tr>)}</tbody></table></div> : <p className="op-panel">{list.stale ? 'Atualizando a lista de etapas...'
      : list.search ? 'Não encontramos etapas com esse nome.' : 'Cadastre sua primeira etapa de produção.'}</p>}
      <Pager page={list.data} onChange={list.onChange} /></>}
    {drawer && <StageDrawer item={drawer === 'new' ? undefined : drawer}
      onClose={() => setDrawer(null)} onSaved={() => { setMessage(drawer === 'new' ? 'Etapa cadastrada.' : 'Alterações salvas.'); setDrawer(null); list.reload() }} />}
    {remove && <Dialog title="Excluir etapa de produção" onClose={() => setRemove(null)} busy={form.busy}>
      {remove.product_count ? <p>Este item está sendo utilizado por outros produtos e não pode ser excluído.</p>
        : <p>Deseja excluir a etapa {remove.name}?</p>}
      <Status error={form.error} />
      <div className="op-actions op-actions-end"><Button onClick={() => setRemove(null)} disabled={form.busy}>Cancelar</Button>
        {!remove.product_count && <Button tone="danger" disabled={form.busy} onClick={() => void form.run(async () => {
          await api('/production-stages/' + remove.id, { method: 'DELETE' })
          setRemove(null); setMessage('Etapa excluída.'); list.reload()
        }, { conflict: 'Este item está sendo utilizado por outros produtos e não pode ser excluído.' })}>Excluir</Button>}
      </div>
    </Dialog>}
  </div>
}
