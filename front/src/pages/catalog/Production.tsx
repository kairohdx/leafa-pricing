import { useState, type FormEvent } from 'react'
import { Plus } from 'lucide-react'
import { useAuth } from '../../auth/AuthProvider'
import { changes, useFormAction, useResource, type Page } from '../../api/hooks'
import { Field, FormFeedback } from '../../components/Forms'
import { MoneyField } from '../../components/ValueFields'
import { ConfirmButton } from '../../components/ConfirmButton'
import { UnsavedChanges } from '../../components/UnsavedChanges'
import { Feedback } from '../../components/Feedback'
import { Pagination } from '../../components/Pagination'
import { decimalInput, moneyText } from './decimals'
import { TextArea, LoadError } from './Shared'
import type { Product, ProductProductionStage, ProductionStage } from './types'

type Draft = { name: string; cost_per_unit: string; description: string | null }
function toDraft(stage?: ProductionStage): Draft {
  return { name: stage?.name || '', cost_per_unit: stage?.cost_per_unit || '', description: stage?.description || null }
}

function StageForm({ item, onSaved, onCancel }: {
  item?: ProductionStage; onSaved: (stage: ProductionStage) => void; onCancel: () => void
}) {
  const { api, identity } = useAuth()
  const [initial] = useState(() => toDraft(item))
  const [draft, setDraft] = useState(initial)
  const form = useFormAction()
  async function submit(event: FormEvent) {
    event.preventDefault()
    await form.run(async () => {
      const next = { ...draft, name: draft.name.trim(), cost_per_unit: decimalInput(draft.cost_per_unit, 'money', 'cost_per_unit'), description: draft.description?.trim() || null }
      const path = `/production-stages${item ? `/${item.id}` : ''}`
      onSaved(await api<ProductionStage>(path, { method: item ? 'PATCH' : 'POST', body: JSON.stringify(item ? changes(initial, next) : next) }))
    }, { conflict: 'Não foi possível salvar a etapa. Confira os dados e tente novamente.' })
  }
  return <form className="component-form" onSubmit={submit} aria-label="Etapa de produção">
    <h3>{item ? 'Editar etapa do catálogo' : 'Nova etapa de produção'}</h3>
    <UnsavedChanges dirty={!form.busy && JSON.stringify(draft) !== JSON.stringify(initial)} />
    <FormFeedback state={form} />
    <fieldset disabled={form.busy}><div className="form-grid">
      <Field label="Etapa" required maxLength={180} placeholder="Ex.: Estamparia" value={draft.name} error={form.fields.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
      <MoneyField label="Custo por peça" required maxLength={32} currency={identity!.company.currency} value={draft.cost_per_unit} error={form.fields.cost_per_unit} onChange={(cost_per_unit) => setDraft({ ...draft, cost_per_unit })} />
    </div><TextArea label="Observação (opcional)" value={draft.description || ''} error={form.fields.description} onChange={(description) => setDraft({ ...draft, description: description || null })} /></fieldset>
    <div className="form-actions"><button className="button secondary" type="button" disabled={form.busy} onClick={() => { if (JSON.stringify(draft) === JSON.stringify(initial) || window.confirm('Descartar alterações não salvas?')) onCancel() }}>Cancelar</button>
      <button className="button primary" disabled={form.busy || !draft.name.trim() || !draft.cost_per_unit}>{form.busy ? 'Salvando…' : item ? 'Salvar etapa' : 'Cadastrar etapa'}</button></div>
  </form>
}

export function ProductionCostsPanel({ product, costs, onChange }: {
  product: Product; costs: ProductProductionStage[]; onChange: (costs: ProductProductionStage[]) => void
}) {
  const { api, identity } = useAuth()
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const [search, setSearch] = useState('')
  const [stageFilter, setStageFilter] = useState({ search: '', page: 1 })
  const writable = identity!.user.role === 'admin' && !product.archived_at
  const stageQuery = new URLSearchParams({ search: stageFilter.search, page: String(stageFilter.page), page_size: '10' })
  const available = useResource<Page<ProductionStage>>(`/production-stages?${stageQuery}`)
  const linkedIds = costs.map((item) => item.production_stage_id)
  function updateStage(stage: ProductionStage) {
    onChange(costs.map((link) => link.production_stage_id === stage.id ? { ...link, stage } : link))
    setSearch('')
    setStageFilter({ search: '', page: 1 })
    void available.reload()
    setAdding(false)
    setEditing(null)
    setMessage('Etapa do catálogo salva; os próximos cálculos usarão o custo atualizado.')
  }
  async function attach(stage: ProductionStage) {
    const link = await api<ProductProductionStage>(`/products/${product.id}/production-stages`, {
      method: 'POST', body: JSON.stringify({ production_stage_id: stage.id }),
    })
    onChange([...costs, link])
    setMessage('Etapa vinculada ao produto.')
  }
  return <section className="catalog-section production-costs-section">
    <div className="section-heading"><div><h2>Etapas de produção</h2><p className="muted">Cadastre uma etapa no catálogo e reutilize-a em vários produtos.</p></div>
      {writable && !adding && !editing && <button className="button secondary" onClick={() => { setAdding(true); setMessage('') }}><Plus size={17} />Cadastrar etapa</button>}
    </div>
    {product.archived_at && <p className="info-note">Restaure o produto para alterar suas etapas de produção.</p>}
    {message && <p className="feedback success-message" role="status">{message}</p>}
    {adding && writable && <section className="detail-card composition-add"><StageForm onCancel={() => setAdding(false)} onSaved={updateStage} /></section>}
    <div className="record-list">{costs.map((link) => <article className="record-card" key={link.id}>
      {editing === link.production_stage_id && writable ? <StageForm item={link.stage} onCancel={() => setEditing(null)} onSaved={updateStage} /> : <>
        <div className="record-main"><h3>{link.stage.name}</h3><strong>{moneyText(link.stage.cost_per_unit, identity!.company.currency)} / peça</strong></div>
        {link.stage.description && <p className="preserve-lines">{link.stage.description}</p>}
        {writable && <div className="form-actions"><button className="button secondary" onClick={() => { setEditing(link.production_stage_id); setMessage('') }}>Editar cadastro compartilhado</button>
          <ConfirmButton label="Desvincular etapa" title={`Desvincular ${link.stage.name} deste produto?`} description="O cadastro da etapa permanecerá no catálogo e poderá continuar ligado a outros produtos. Vendas existentes mantêm seus valores históricos." onConfirm={async () => {
            await api(`/products/${product.id}/production-stages/${link.id}`, { method: 'DELETE' })
            onChange(costs.filter((item) => item.id !== link.id))
            setMessage('Etapa desvinculada; o cadastro continua disponível no catálogo.')
          }} />
        </div>}
      </>}
    </article>)}</div>
    {!costs.length && <p className="empty-state">Nenhuma etapa vinculada a este produto.</p>}
    <section className="detail-card composition-add"><h3>Vincular etapa cadastrada</h3>
      {available.loading && <Feedback message="Carregando etapas…" />}{available.error && <LoadError error={available.error} retry={available.reload} />}
      <div className="filter-bar"><Field label="Buscar etapa cadastrada" value={search} maxLength={180} onChange={(event) => setSearch(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); setStageFilter({ search: search.trim(), page: 1 }) } }} /><button className="button secondary" type="button" onClick={() => setStageFilter({ search: search.trim(), page: 1 })}>Buscar</button></div>
      {available.data && <><div className="material-options">{available.data.items.filter((stage) => !linkedIds.includes(stage.id)).map((stage) => <article className="material-option" key={stage.id}>
        <strong>{stage.name}</strong><span>{moneyText(stage.cost_per_unit, identity!.company.currency)} / peça{stage.description ? ` · ${stage.description}` : ''}</span>
        {writable && <button className="button secondary" disabled={!writable} onClick={() => void attach(stage).catch(() => setMessage('Não foi possível vincular. Atualize a tela e confira se a etapa ainda não está vinculada.'))}>Vincular</button>}
      </article>)}{!available.data.items.length && <p className="empty-state">Nenhuma etapa encontrada. Use “Cadastrar etapa” para criar uma etapa.</p>}</div><Pagination page={available.data} onChange={(page) => setStageFilter({ ...stageFilter, page })} /></>}
    </section>
  </section>
}
