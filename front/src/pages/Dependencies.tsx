import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useResource, type Page } from '../api/hooks'
import { Feedback } from '../components/Feedback'
import { Pagination } from '../components/Pagination'
import { Field } from '../components/Forms'

type DependencyPage = Page<{ id: string; name: string; href: string }> & {
  entity_name: string; entity_type: string; entity_id: string
}

export function DependenciesPage() {
  const { kind = '', id = '' } = useParams()
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('')
  const query = new URLSearchParams({ page: String(page), page_size: '20', search: filter })
  const result = useResource<DependencyPage>(`/dependencies/${kind}/${id}?${query}`)
  return <section className="detail-card">
    <p><Link to="/">Visão geral</Link> / Dependências</p>
    <h1>Produtos que usam {result.data?.entity_name || 'este cadastro'}</h1>
    <form className="filter-bar" onSubmit={(event: FormEvent) => { event.preventDefault(); setFilter(search.trim()); setPage(1) }}>
      <Field label="Buscar produtos relacionados" value={search} maxLength={180} onChange={(event) => setSearch(event.target.value)} />
      <button className="button secondary" type="submit">Buscar</button>
    </form>
    {result.loading && <Feedback message="Carregando produtos relacionados…" />}
    {result.error && <Feedback message={result.error} error />}
    {result.data && <>
      <p>{result.data.total} produtos ativos relacionados.</p>
      {result.data.items.length ? <ul className="dependency-list">{result.data.items.map((item) =>
        <li key={item.id}><Link to={item.href}>{item.name}</Link></li>)}</ul> : <p>Nenhum produto ativo relacionado.</p>}
      <Pagination page={result.data} onChange={setPage} />
    </>}
  </section>
}
