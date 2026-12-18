import { useEffect, useRef, useState, type CSSProperties, type FormEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useAuth } from '../auth/AuthProvider'
import { useResource } from '../api/hooks'
import type { Material, ProductionStage, Unit } from '../pages/catalog/types'
import type { Rule } from '../pages/trading/types'
import { usePreferences } from './preferences'
import { Button, Pager, SearchInput, SelectInput, Status, useDebounced, useQuery, type Page } from './ui'

export type OperationalMaterial = Material & { unit_cost?: string; product_count?: number }
export type OperationalStage = ProductionStage & { product_count?: number }

export function useUnits() {
  const { api } = useAuth()
  const [load] = useState(() => async (path: string, signal: AbortSignal) => {
    const units: Unit[] = []
    for (let page = 1; ; page += 1) {
      const result = await api<Page<Unit>>(path + '?page_size=100&page=' + page, { signal })
      units.push(...result.items)
      if (!result.has_next) return units
    }
  })
  return useResource<Unit[]>('/units', load)
}

export function UnitField({ label, units, value, onChange, baseCode, error, showSingleAsText = false }: {
  label: string; units: Unit[]; value: string; onChange: (code: string) => void; baseCode?: string; error?: string; showSingleAsText?: boolean
}) {
  const dimension = units.find(unit => unit.code === baseCode)?.dimension_id
  const compatible = baseCode ? units.filter(unit => unit.dimension_id === dimension) : units
  if (showSingleAsText && compatible.length === 1 && compatible[0].code === value) return <div className="op-field op-unit-readonly">
    <span className="op-unit-readonly-label">{label}</span><span aria-label={label + ': ' + compatible[0].symbol}>{compatible[0].symbol}</span>
    {error && <span className="op-field-error op-error">{error}</span>}
  </div>
  return <SelectInput label={label} value={value} onChange={onChange} error={error} required disabled={!compatible.length}>
    <option value="">Selecione uma unidade</option>
    {value && !compatible.some(unit => unit.code === value) && <option value={value} disabled>Unidade indisponível</option>}
    {compatible.map(unit => <option key={unit.code} value={unit.code}>{unit.name} ({unit.symbol})</option>)}
  </SelectInput>
}

export function useList<T>(path: string, initial = '', initialPage = 1) {
  const { economy } = usePreferences()
  const [input, setInput] = useState(initial)
  const [submitted, setSubmitted] = useState(initial)
  const debounced = useDebounced(input)
  const search = (economy ? submitted : debounced).trim()
  const key = JSON.stringify([path, search, economy])
  const [paging, setPaging] = useState({ key, page: initialPage })
  const page = paging.key === key ? paging.page : 1
  const pageSize = economy ? 10 : 20
  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize), search })
  const op = useQuery<Page<T>>(path + (path.includes('?') ? '&' : '?') + query)
  function onSubmit(event: FormEvent) {
    event.preventDefault()
    setSubmitted(input)
    if (search === input.trim()) op.reload()
    setPaging({ key, page: 1 })
  }
  return { ...op, input, setInput, onSubmit, search, page, onChange: (page: number) => setPaging({ key, page }) }
}

type Pickable = OperationalMaterial | OperationalStage | Rule
export function Picker<T extends Pickable>({ path, label, selected = [], onPick, describe, onCancel, onComplete, presentation, anchorId, pickerId, keepOpenOnSelect = false }: {
  path: string; label: string; selected?: string[]; onPick: (row: T) => void; describe?: (row: T) => ReactNode; onCancel?: () => void
  onComplete?: () => void; presentation?: 'popover'; anchorId?: string; pickerId?: string; keepOpenOnSelect?: boolean
}) {
  const list = useList<T>(path)
  const panel = useRef<HTMLElement>(null)
  const closeRef = useRef(onCancel)
  const [position, setPosition] = useState<CSSProperties | null>(presentation === 'popover' ? null : {})
  const [positioned, setPositioned] = useState(presentation !== 'popover')
  useEffect(() => {
    closeRef.current = onCancel
  }, [onCancel])

  useEffect(() => {
    if (presentation !== 'popover' || !anchorId) return
    const anchor = document.getElementById(anchorId)
    if (!anchor) return
    const updatePosition = () => {
      if (!anchor.isConnected) return
      const rect = anchor.getBoundingClientRect()
      if (rect.width <= 0 || rect.height <= 0 || window.innerWidth <= 0 || window.innerHeight <= 0) return
      const width = Math.min(Math.max(rect.width, 320), window.innerWidth - 24)
      const maxHeight = Math.min(420, window.innerHeight - 24)
      const resultsHeight = Math.max(70, Math.min(230, maxHeight - 250))
      const below = window.innerHeight - rect.bottom - 12
      const above = rect.top - 12
      const maxTop = Math.max(12, window.innerHeight - maxHeight - 12)
      const placeBelow = below >= maxHeight || (above < maxHeight && below >= above)
      const top = placeBelow ? Math.min(rect.bottom + 6, maxTop) : Math.max(12, Math.min(rect.top - maxHeight - 6, maxTop))
      setPosition({ position: 'fixed', zIndex: 1000, top: Math.max(12, top), left: Math.max(12, Math.min(rect.left, window.innerWidth - width - 12)), width, maxHeight,
        '--op-picker-list-height': resultsHeight + 'px' } as CSSProperties)
      setPositioned(true)
    }
    updatePosition()
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node
      if (!panel.current?.contains(target) && !anchor.contains(target)) closeRef.current?.()
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      closeRef.current?.()
      requestAnimationFrame(() => anchor.focus({ preventScroll: true }))
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    window.addEventListener('resize', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
    }
  }, [presentation, anchorId])

  useEffect(() => {
    if (presentation === 'popover' && positioned) panel.current?.querySelector<HTMLInputElement>('input')?.focus({ preventScroll: true })
  }, [presentation, positioned])

  const content = <section ref={panel} id={pickerId} className="op-panel op-stack op-picker-panel" aria-label={label}
    data-picker-popover={presentation === 'popover' || undefined} data-positioned={presentation === 'popover' ? positioned : undefined}
    style={presentation === 'popover' ? position ?? undefined : undefined}>
    <div className="op-list-heading"><h3>{label}</h3>{onCancel && presentation !== 'popover' && <Button onClick={onCancel}>Cancelar seleção</Button>}</div>
    <form className="op-search op-picker-search" onSubmit={list.onSubmit}>
      <SearchInput label="Buscar pelo nome" value={list.input} onChange={list.setInput} />
      <Button type="submit">Buscar</Button>
    </form>
    <Status loading={Boolean(list.loading && !list.stale)} error={list.error} retry={list.reload} stale={list.stale}
      staleMessage="As opções anteriores permanecem visíveis enquanto a lista é atualizada." message={list.loading ? 'Carregando opções...' : undefined} />
    {list.data && <><ul className="op-pick-list">{list.data.items.map(row => <li key={row.id}>
      <Button disabled={selected.includes(row.id)} aria-pressed={selected.includes(row.id)} onClick={() => {
        if (selected.includes(row.id)) return
        onPick(row)
        requestAnimationFrame(() => {
          if (keepOpenOnSelect) panel.current?.querySelector<HTMLButtonElement>('.op-pick-list button:not(:disabled)')?.focus({ preventScroll: true })
          else if (presentation === 'popover' && anchorId) document.getElementById(anchorId)?.focus({ preventScroll: true })
        })
      }}><span className="op-pick-name">{row.name}</span>
        {describe && <small>{describe(row)}</small>}
        {selected.includes(row.id) && <small className="op-pick-selected">Selecionado</small>}</Button>
    </li>)}</ul>
      {!list.loading && !list.error && !list.data.items.length && <p>Nenhuma opção encontrada.</p>}
      <Pager page={list.data} onChange={list.onChange} /></>}
    {onComplete && <div className="op-picker-complete"><Button tone="primary" onClick={() => {
      onComplete()
      if (anchorId) requestAnimationFrame(() => document.getElementById(anchorId)?.focus({ preventScroll: true }))
    }}>Concluir sele&#231;&#227;o</Button></div>}
  </section>
  const portalRoot = presentation === 'popover' && anchorId
    ? document.getElementById(anchorId)?.closest('.op') ?? document.body
    : document.body
  return presentation === 'popover' ? createPortal(content, portalRoot) : content
}
