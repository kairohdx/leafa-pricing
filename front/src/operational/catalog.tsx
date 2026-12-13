import { useState, type FormEvent, type ReactNode } from 'react'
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

export function UnitField({ label, units, value, onChange, baseCode, error }: {
  label: string; units: Unit[]; value: string; onChange: (code: string) => void; baseCode?: string; error?: string
}) {
  const dimension = units.find(unit => unit.code === baseCode)?.dimension_id
  const compatible = baseCode ? units.filter(unit => unit.dimension_id === dimension) : units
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
export function Picker<T extends Pickable>({ path, label, selected = [], onPick, describe, onCancel }: {
  path: string; label: string; selected?: string[]; onPick: (row: T) => void; describe?: (row: T) => ReactNode; onCancel?: () => void
}) {
  const list = useList<T>(path)
  return <section className="op-panel op-stack op-picker-panel" aria-label={label}>
    <div className="op-list-heading"><h3>{label}</h3>{onCancel && <Button onClick={onCancel}>Cancelar seleção</Button>}</div>
    <form className="op-search op-picker-search" onSubmit={list.onSubmit}>
      <SearchInput label="Buscar pelo nome" value={list.input} onChange={list.setInput} />
      <Button type="submit">Buscar</Button>
    </form>
    <Status loading={Boolean(list.loading && !list.stale)} error={list.error} retry={list.reload} stale={list.stale}
      staleMessage="As opções anteriores permanecem visíveis enquanto a lista é atualizada." message={list.loading ? 'Carregando opções...' : undefined} />
    {list.data && <><ul className="op-pick-list">{list.data.items.map(row => <li key={row.id}>
      <Button disabled={selected.includes(row.id)} onClick={() => onPick(row)}><span className="op-pick-name">{row.name}</span>
        {describe && <small>{describe(row)}</small>}</Button>
    </li>)}</ul>
      {!list.loading && !list.error && !list.data.items.length && <p>Nenhuma opção encontrada.</p>}
      <Pager page={list.data} onChange={list.onChange} /></>}
  </section>
}
