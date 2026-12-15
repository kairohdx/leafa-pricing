import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Archive } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { useFormAction } from '../api/hooks'
import { Button, Dialog, SearchInput, Status, type Page, useDebounced } from './ui'

export type DependencyItem = { id: string; name: string; type_name?: string; state?: string }
type ImpactPage = Page<DependencyItem>

type DependencySearchListProps = {
  total: number
  archivedDependencies: boolean
  onArchiveItem?: (item: DependencyItem) => Promise<void> | void
  pathFor: (page: number, search: string) => string | null
}

export function DependencySearchList({ total, archivedDependencies, onArchiveItem, pathFor }: DependencySearchListProps) {
  const { api } = useAuth()
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebounced(search, 350)
  const [items, setItems] = useState<DependencyItem[]>([])
  const [matchingTotal, setMatchingTotal] = useState(total)
  const [page, setPage] = useState(0)
  const [hasNext, setHasNext] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const list = useRef<HTMLUListElement | null>(null)
  const sentinel = useRef<HTMLDivElement | null>(null)
  const request = useRef(0)
  const loadingRef = useRef(false)
  const countLabel = (count: number) => archivedDependencies
    ? count === 1 ? 'dependência arquivada' : 'dependências arquivadas'
    : count === 1 ? 'produto ativo relacionado' : 'produtos ativos relacionados'

  const loadPage = useCallback(async (nextPage: number, term: string, append: boolean, requestId = request.current) => {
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
  }, [pathFor, archivedDependencies, api])

  useEffect(() => {
    const requestId = ++request.current
    loadingRef.current = false
    setTimeout(() => {
      setItems([])
      setMatchingTotal(total)
      setPage(0)
      setHasNext(false)
    }, 0)
    void loadPage(1, debouncedSearch, false, requestId)
    return () => { request.current += 1; loadingRef.current = false }
  }, [debouncedSearch, total, loadPage])

  useEffect(() => {
    const root = list.current
    const target = sentinel.current
    if (!root || !target || !hasNext || loading) return
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) void loadPage(page + 1, debouncedSearch, true)
    }, { root, rootMargin: '100px' })
    observer.observe(target)
    return () => observer.disconnect()
  }, [debouncedSearch, hasNext, loading, page, loadPage])

  function submitSearch(event: FormEvent) {
    event.preventDefault()
  }

  return (
    <div className="op-impact-drawer-content op-stack">
      <form className="op-search" onSubmit={submitSearch}>
        <SearchInput label="Buscar" value={search} onChange={value => setSearch(value)} />
      </form>
      <p>{matchingTotal} {countLabel(matchingTotal)}.</p>
      <Status loading={loading} error={error} loadingMessage="Consultando produtos afetados" />
      {items.length ? (
        <>
          <ul className="op-dependency-list" ref={list}>
            {items.map(item => (
              <li key={item.id}>
                <div>{item.name}{item.type_name && <small>{item.type_name} · {item.state}</small>}</div>
                {onArchiveItem && <ArchiveDependencyButton item={item} onArchived={() => { void onArchiveItem(item); }} />}
              </li>
            ))}
            {hasNext && <div ref={sentinel} />}
          </ul>
        </>
      ) : (
        <p className="op-muted">Nenhum registro relacionado encontrado para esta busca.</p>
      )}
    </div>
  )
}

function ArchiveDependencyButton({ item, onArchived }: { item: DependencyItem; onArchived: () => void }) {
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