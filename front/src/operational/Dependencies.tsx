import { useState, type FormEvent } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { Archive, Pencil } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { useFormAction } from '../api/hooks'
import { Button, Dialog, Pager, SearchInput, Status, useQuery } from './ui'
import type { Page } from './ui'

type Dependency = { id: string; name: string; href: string; type_name?: string; state?: string }
type DependencyResult = Page<Dependency> & { entity_name: string; entity_type: string }

export function OperationalDependencies() {
  const { kind = '', id = '' } = useParams()
  const { identity } = useAuth()
  const location = useLocation()
  const [params, setParams] = useSearchParams()
  const page = Math.max(1, Number(params.get('page')) || 1)
  const searchValue = params.get('search') || ''
  const [search, setSearch] = useState(searchValue)
  const query = new URLSearchParams({ page: String(page), page_size: '20', search: searchValue })
  const result = useQuery<DependencyResult>(`/dependencies/${kind}/${id}?${query}`)
  const [message, setMessage] = useState('')
  const entity = result.data?.entity_name || 'este cadastro'
  const returnTo = (location.state as { returnTo?: string } | null)?.returnTo || '/operacao'
  function searchSubmit(event: FormEvent) {
    event.preventDefault()
    const next = new URLSearchParams(params)
    if (search.trim()) next.set('search', search.trim()); else next.delete('search')
    next.delete('page'); setParams(next)
  }
  return <>
    <header className="op-heading"><div><h1>Registros relacionados a {entity}</h1>
      <p>{kind === 'archived_product' ? 'Dependências arquivadas que impedem a restauração deste produto.' : 'Consulta paginada dos produtos ativos relacionados a este cadastro.'}</p></div>
      <Link className="op-button op-secondary" to={returnTo}>Voltar</Link></header>
    <section className="op-panel op-stack" aria-busy={Boolean(result.loading)}>
      <form className="op-search" onSubmit={searchSubmit}><SearchInput label="Buscar registros relacionados" value={search} onChange={setSearch} />
        <Button type="submit">Buscar</Button></form>
      <Status loading={result.loading} loadingMessage="Carregando registros relacionados..." error={result.error} retry={result.reload} />
      {message && <Status message={message} />}
      {result.data && <><p>{result.data.total} {kind === 'archived_product' ? 'dependências arquivadas' : 'produtos ativos relacionados'}.</p>
        {result.data.items.length ? <ul className="op-dependency-list">{result.data.items.map(item => <li key={item.id}>
          <div>{item.href ? <Link className="op-related-product-name" to={item.href} state={{ returnTo: location.pathname + location.search }}><strong>{item.name}</strong><Pencil size={13} aria-hidden="true" /> </Link>
            : <strong>{item.name}</strong>}{item.type_name && <small>{item.type_name} · {item.state}</small>}</div>
          {identity?.user.role === 'admin' && kind !== 'archived_product' && <DependencyProductArchive item={item} onArchived={() => { setMessage('Produto arquivado.'); result.reload() }} />}
        </li>)}</ul> : <p className="op-muted">Nenhum registro relacionado encontrado para esta busca.</p>}
        <Pager page={result.data} onChange={value => { const next = new URLSearchParams(params); next.set('page', String(value)); setParams(next) }} />
      </>}
    </section>
  </>
}

function DependencyProductArchive({ item, onArchived }: { item: Dependency; onArchived: () => void }) {
  const { api } = useAuth()
  const [confirming, setConfirming] = useState(false)
  const form = useFormAction()
  return <>
    <Button className="op-table-action" tone="danger" onClick={() => setConfirming(true)}><Archive size={14} aria-hidden="true" />Arquivar</Button>
    {confirming && <Dialog title="Arquivar produto" onClose={() => setConfirming(false)} busy={form.busy}>
      <p>Deseja arquivar {item.name}?</p>
      <p className="op-muted">O histórico e a composição serão preservados.</p>
      <Status error={form.error} />
      <div className="op-actions op-actions-end">
        <Button disabled={form.busy} onClick={() => setConfirming(false)}>Cancelar</Button>
        <Button tone="danger" disabled={form.busy} onClick={() => void form.run(async () => {
          await api('/products/' + item.id + '/archive', { method: 'POST' })
          setConfirming(false)
          onArchived()
        })}>Arquivar</Button>
      </div>
    </Dialog>}
  </>
}
