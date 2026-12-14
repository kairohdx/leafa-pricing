import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Archive } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { useFormAction } from '../api/hooks'
import { Button, Dialog, Drawer, SearchInput, Status, type Page, useDebounced } from './ui'

export type ImpactSnapshot = {
  entity_type?: string
  entity_id?: string
  entity_name?: string
  total: number
  revision: string
  items: { id: string; name: string }[]
}

export type DependencyItem = { id: string; name: string; type_name?: string; state?: string }
type ImpactPage = Page<DependencyItem>

function impactProductsPath(snapshot: ImpactSnapshot, page: number, search: string) {
  const query = new URLSearchParams({ page: String(page), page_size: '20', search })
  if (snapshot.entity_type === 'fees') return `/operational/products?${query}`
  if (snapshot.entity_type && snapshot.entity_id) return `/dependencies/${snapshot.entity_type}/${snapshot.entity_id}?${query}`
  return null
}

export function DependencyDrawer({ title, total, pathFor, onClose, onArchiveItem, contentType = 'products' }: {
  title: string; total: number; pathFor: (page: number, search: string) => string | null; onClose: () => void
  onArchiveItem?: (item: DependencyItem) => Promise<void> | void
  contentType?: 'products' | 'archived-dependencies'
}) {
  const { api } = useAuth()
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebounced(search, 350)
  const [searchValue, setSearchValue] = useState('')
  const [items, setItems] = useState<DependencyItem[]>([])
  const [matchingTotal, setMatchingTotal] = useState(total)
  const [page, setPage] = useState(0)
  const [hasNext, setHasNext] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const list = useRef<HTMLDivElement>(null)
  const sentinel = useRef<HTMLDivElement>(null)
  const request = useRef(0)
  const loadingRef = useRef(false)
  const archivedDependencies = contentType === 'archived-dependencies'
  const countLabel = (count: number) => archivedDependencies
    ? count === 1 ? 'dependência arquivada' : 'dependências arquivadas'
    : count === 1 ? 'produto ativo relacionado' : 'produtos ativos relacionados'

  useEffect(() => { setSearchValue(debouncedSearch.trim()) }, [debouncedSearch])

  async function loadPage(nextPage: number, term: string, append: boolean, requestId = request.current) {
    const path = pathFor(nextPage, term)
    if (!path || loadingRef.current || requestId !== request.current) return
    loadingRef.current = true
    setLoading(true)
    setError('')
    try {
      const result = await api<ImpactPage>(path)
      if (requestId !== request.current) return
      setItems(current => append ? [...current, ...result.items] : result.items)
      setMatchingTotal(result.total)
      setPage(result.page)
      setHasNext(result.has_next)
    } catch {
      if (requestId === request.current) setError(archivedDependencies ? 'Não foi possível carregar as dependências arquivadas.' : 'Não foi possível carregar os produtos relacionados.')
    } finally {
      if (requestId === request.current) {
        loadingRef.current = false
        setLoading(false)
      }
    }
  }

  useEffect(() => {
    const requestId = ++request.current
    loadingRef.current = false
    setItems([])
    setMatchingTotal(total)
    setPage(0)
    setHasNext(false)
    void loadPage(1, searchValue, false, requestId)
    return () => { request.current += 1; loadingRef.current = false }
  }, [searchValue])

  useEffect(() => {
    const root = list.current
    const target = sentinel.current
    if (!root || !target || !hasNext || loading) return
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) void loadPage(page + 1, searchValue, true)
    }, { root, rootMargin: '100px' })
    observer.observe(target)
    return () => observer.disconnect()
  }, [searchValue, hasNext, loading, page])

  function submitSearch(event: FormEvent) {
    event.preventDefault()
    setSearchValue(search.trim())
  }

  return <Drawer title={`${title} (${total})`} onClose={onClose}>
    <div className="op-impact-drawer-content op-stack">
      <p>{matchingTotal} {countLabel(matchingTotal)}.</p>
      <form className="op-search" onSubmit={submitSearch}>
        <SearchInput label={archivedDependencies ? 'Buscar dependências' : 'Buscar produtos'} value={search} onChange={setSearch} placeholder={archivedDependencies ? 'Nome da dependência...' : 'Nome ou SKU...'} />
        <Button type="submit">Buscar</Button>
      </form>
      <div className="op-impact-drawer-list" ref={list} aria-busy={loading}>
        {items.length > 0 && <ul className="op-dependency-list">
          {items.map(item => <li key={item.id}><div><strong>{item.name}</strong>{item.type_name && <small>{item.type_name} · {item.state}</small>}</div>
            {onArchiveItem && <ArchiveDependencyButton item={item} onArchived={async () => {
              await onArchiveItem(item)
              setItems(current => current.filter(row => row.id !== item.id))
              setMatchingTotal(current => Math.max(0, current - 1))
            }} />}
          </li>)}
        </ul>}
        {error && <Status error={error} retry={() => void loadPage(1, searchValue, false)} />}
        {loading && <Status loading loadingMessage={archivedDependencies ? items.length ? 'Carregando mais dependências arquivadas...' : 'Carregando dependências arquivadas...' : items.length ? 'Carregando mais produtos...' : 'Carregando produtos...'} />}
        {!loading && !error && items.length === 0 && <p className="op-muted">{archivedDependencies ? 'Nenhuma dependência arquivada encontrada.' : 'Nenhum produto encontrado.'}</p>}
        <div ref={sentinel} aria-hidden="true" />
      </div>
      <p className="op-muted">Mostrando {items.length} de {matchingTotal} {countLabel(matchingTotal)}.</p>
    </div>
  </Drawer>
}

function ArchiveDependencyButton({ item, onArchived }: { item: DependencyItem; onArchived: () => Promise<void> }) {
  const { api } = useAuth()
  const form = useFormAction()
  const [confirming, setConfirming] = useState(false)
  return <>
    <Button className="op-table-action" tone="danger" onClick={() => setConfirming(true)}>
      <Archive size={14} aria-hidden="true" />Arquivar
    </Button>
    {confirming && <Dialog title="Arquivar produto" onClose={() => setConfirming(false)} busy={form.busy}>
      <p>Deseja arquivar {item.name}?</p>
      <p className="op-muted">O histórico e a composição serão preservados.</p>
      <Status error={form.error} />
      <div className="op-actions op-actions-end">
        <Button disabled={form.busy} onClick={() => setConfirming(false)}>Cancelar</Button>
        <Button tone="danger" disabled={form.busy} onClick={() => void form.run(async () => {
          await api(`/products/${item.id}/archive`, { method: 'POST' })
          await onArchived()
          setConfirming(false)
        })}>Arquivar</Button>
      </div>
    </Dialog>}
  </>
}

export function ImpactConfirm({ snapshot, subject, busy, error, onCancel, onConfirm }: {
  snapshot: ImpactSnapshot; subject: string; busy: boolean; error?: string; onCancel: () => void; onConfirm: () => void
}) {
  const [showProducts, setShowProducts] = useState(false)
  const pathFor = (page: number, search: string) => impactProductsPath(snapshot, page, search)
  return <section className="op-impact-confirm" aria-label="Conferência do impacto">
    <div className="op-impact-body">
      <p>{subject} afeta <strong>{snapshot.total}</strong> {snapshot.total === 1 ? 'produto ativo' : 'produtos ativos'}.</p>
      {snapshot.total > 0 && <Button className="op-impact-trigger" onClick={() => setShowProducts(true)}>
        Listar produtos afetados ({snapshot.total})
      </Button>}
      <p className="op-muted">Ao salvar, o cálculo dos produtos afetados será atualizado.</p>
    </div>
    <Status error={error} />
    <div className="op-actions op-actions-end"><Button onClick={onCancel} disabled={busy}>Voltar ao formulário</Button>
      <Button tone="primary" onClick={onConfirm} disabled={busy}>{busy ? 'Salvando…' : 'Confirmar e salvar'}</Button></div>
    {showProducts && <DependencyDrawer title="Produtos relacionados" total={snapshot.total} pathFor={pathFor} onClose={() => setShowProducts(false)} />}
  </section>
}
