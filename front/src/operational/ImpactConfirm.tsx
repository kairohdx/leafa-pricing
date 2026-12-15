import { useCallback, useState } from 'react'
import { Button, Drawer, Status } from './ui'
import { DependencySearchList, type DependencyItem } from './DependencySearchList'

export type ImpactSnapshot = {
  entity_type?: string
  entity_id?: string
  entity_name?: string
  total: number
  revision: string
  items: { id: string; name: string }[]
}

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
  const archivedDependencies = contentType === 'archived-dependencies'
  return <Drawer title={`${title} (${total})`} onClose={onClose}>
    <DependencySearchList
      total={total}
      archivedDependencies={archivedDependencies}
      onArchiveItem={onArchiveItem}
      pathFor={pathFor}
    />
  </Drawer>
}



export function ImpactConfirm({ snapshot, subject, busy, error, onCancel, onConfirm }: {
  snapshot: ImpactSnapshot; subject: string; busy: boolean; error?: string; onCancel: () => void; onConfirm: () => void
}) {
  const [showProducts, setShowProducts] = useState(false)
  const pathFor = useCallback((page: number, search: string) => impactProductsPath(snapshot, page, search), [snapshot])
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
