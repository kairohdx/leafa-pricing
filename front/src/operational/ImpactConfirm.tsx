import { useState } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { Button, Pager, Status, TextInput, type Page } from './ui'

export type ImpactSnapshot = {
  entity_type?: string
  entity_id?: string
  entity_name?: string
  total: number
  revision: string
  items: { id: string; name: string }[]
}

type DependencyPage = Page<{ id: string; name: string; href: string }>

export function ImpactConfirm({ snapshot, subject, busy, onCancel, onConfirm }: {
  snapshot: ImpactSnapshot; subject: string; busy: boolean; onCancel: () => void; onConfirm: () => void
}) {
  const { api } = useAuth()
  const items = snapshot.items || []
  const [listing, setListing] = useState(false)
  const [search, setSearch] = useState('')
  const [result, setResult] = useState<DependencyPage>()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  async function load(nextPage = 1, nextSearch = search) {
    setLoading(true); setError('')
    try {
      const query = new URLSearchParams({ page: String(nextPage), page_size: '10', search: nextSearch })
      const path = snapshot.entity_type === 'fees'
        ? `/operational/products?${query}`
        : snapshot.entity_type && snapshot.entity_id
          ? `/dependencies/${snapshot.entity_type}/${snapshot.entity_id}?${query}`
          : null
      if (!path) return
      setResult(await api<DependencyPage>(path))
      setListing(true)
    } catch { setError('Não foi possível carregar os produtos relacionados.') }
    finally { setLoading(false) }
  }
  return <section className="op-impact-confirm" aria-label="Conferência do impacto">
    <div className="op-impact-body">
      {!listing ? <>
        <h3>Confira o impacto antes de salvar</h3>
        <p>{subject} afeta <strong>{snapshot.total}</strong> {snapshot.total === 1 ? 'produto ativo' : 'produtos ativos'}.</p>
        <ul className="op-impact-summary-list">{items.slice(0, 3).map(item => <li key={item.id}>{item.name}</li>)}</ul>
        {snapshot.total > 3 && <Button onClick={() => void load()}>Consultar produtos relacionados</Button>}
        <p className="op-muted">As vendas concluídas mantêm seus dados históricos. A consulta não altera o formulário.</p>
      </> : <>
        <h3>Produtos relacionados</h3>
        <div className="op-search">
          <TextInput label="Buscar produtos" value={search} onChange={setSearch} />
          <Button onClick={() => void load(1, search)}>Buscar</Button>
        </div>
        <Status loading={loading} error={error} />
        {result && <><ul className="op-impact-list">{result.items.map(item => <li key={item.id}>{item.name}</li>)}</ul>
          {!result.items.length && <p>Nenhum produto nesta página.</p>}
          <Pager page={result} onChange={value => void load(value)} /></>}
      </>}
    </div>
    <div className="op-actions op-actions-end"><Button onClick={listing ? () => setListing(false) : onCancel} disabled={busy}>
      {listing ? 'Voltar à conferência' : 'Voltar ao formulário'}</Button>
      <Button tone="primary" onClick={onConfirm} disabled={busy}>{busy ? 'Salvando…' : 'Confirmar e salvar'}</Button></div>
  </section>
}
